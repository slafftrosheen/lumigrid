"""Reusable wiring presets cannot authorize output or overwrite unseen edits."""

from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import stat
import tempfile
import unittest
from unittest.mock import patch

from pydantic import ValidationError

from lumigrid_matrix.config import PanelConfig
from lumigrid_matrix.panel_profiles import (
    MAX_PROFILES, MAX_PROFILE_BYTES, PanelProfileStore, ProfileCollection,
    ProfileConflict, ProfileDelete, ProfileError, ProfileNotFound, ProfileStorageError,
    ProfileWrite,
)


class ProfileStoreTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "config.panel-profiles.json"
        self.store = PanelProfileStore(self.path)

    def change(self, name="Bench panel", **values):
        return ProfileWrite(name=name, revision=self.store.snapshot()[1],
                            panels=PanelConfig(chain_length=1, parallel=1), **values)

    def test_creation_and_configuration_scoping(self):
        collection, revision = self.store.snapshot()
        self.assertEqual(collection.profiles, [])
        self.assertEqual(len(revision), 64)
        self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o640)
        self.assertEqual(PanelProfileStore.for_config(self.path.with_name("other.json")).path.name,
                         "other.panel-profiles.json")

    def test_create_update_and_delete_preserve_id_and_all_driver_fields(self):
        request = self.change(notes="One module, before wall assembly")
        request.panels.scan_mode = 1
        request.panels.pwm_dither_bits = 2
        request.panels.limit_refresh_rate_hz = 180
        request.panels.disable_busy_waiting = True
        request.panels.inverse_colors = True
        created, revision = self.store.save(request)
        profile = created.profiles[0]
        self.assertEqual(len(profile.id), 32)
        self.assertEqual(profile.panels, request.panels)
        updated, new_revision = self.store.save(ProfileWrite(
            id=profile.id, name="  Рабочая панель  ", notes=" Проверено ",
            panels=profile.panels, revision=revision,
        ))
        self.assertEqual(updated.profiles[0].id, profile.id)
        self.assertEqual(updated.profiles[0].name, "Рабочая панель")
        self.assertEqual(updated.profiles[0].notes, "Проверено")
        self.assertNotEqual(new_revision, revision)
        self.assertIn("Рабочая", self.path.read_text())
        deleted, _ = self.store.delete(ProfileDelete(id=profile.id, revision=new_revision))
        self.assertEqual(deleted.profiles, [])

    def test_profile_normalizes_hardware_authorization_without_mutating_source(self):
        source = PanelConfig(backend="hub75", confirmed=True, chain_length=1, parallel=1)
        request = ProfileWrite(name="Physical bench", panels=source, revision=self.store.snapshot()[1])
        self.assertTrue(source.confirmed)
        self.assertEqual(source.backend, "hub75")
        self.assertFalse(request.panels.confirmed)
        self.assertEqual(request.panels.backend, "simulator")
        saved, _ = self.store.save(request)
        self.assertEqual(saved.profiles[0].panels.backend, "simulator")
        self.assertFalse(saved.profiles[0].panels.confirmed)

    def test_names_are_unique_after_whitespace_and_case_normalization(self):
        self.store.save(self.change("Bench panel"))
        before = self.path.read_bytes()
        with self.assertRaisesRegex(ProfileError, "already exists"):
            self.store.save(self.change("  BENCH PANEL  "))
        self.assertEqual(self.path.read_bytes(), before)

    def test_capacity_limits_new_entries_but_allows_editing_existing(self):
        for index in range(MAX_PROFILES):
            self.store.save(self.change(f"Panel {index}"))
        with self.assertRaisesRegex(ProfileError, "at most"):
            self.store.save(self.change("Too many"))
        collection, revision = self.store.snapshot()
        profile = collection.profiles[0]
        result, _ = self.store.save(ProfileWrite(id=profile.id, name="Updated", panels=profile.panels, revision=revision))
        self.assertEqual(len(result.profiles), MAX_PROFILES)
        self.assertEqual(result.profiles[0].name, "Updated")

    def test_missing_update_and_delete_do_not_create_or_change_profiles(self):
        request = self.change(id="a" * 32)
        before = self.path.read_bytes()
        with self.assertRaises(ProfileNotFound):
            self.store.save(request)
        with self.assertRaises(ProfileNotFound):
            self.store.delete(ProfileDelete(id="a" * 32, revision=request.revision))
        self.assertEqual(self.path.read_bytes(), before)

    def test_stale_revision_and_external_edits_are_preserved(self):
        old = self.change()
        self.store.save(self.change("Newer profile"))
        before = self.path.read_bytes()
        with self.assertRaises(ProfileConflict):
            self.store.save(old)
        self.assertEqual(self.path.read_bytes(), before)
        current = self.change("External edit")
        self.path.write_bytes(before + b"\n")
        with self.assertRaises(ProfileConflict):
            self.store.save(current)
        self.assertEqual(self.path.read_bytes(), before + b"\n")

    def test_independent_stores_racing_one_revision_only_commit_once(self):
        revision = self.store.snapshot()[1]
        requests = [ProfileWrite(name=name, panels=PanelConfig(), revision=revision) for name in ("A", "B")]
        def save(request):
            try:
                return PanelProfileStore(self.path).save(request)
            except ProfileConflict:
                return None
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(save, requests))
        self.assertEqual(sum(result is not None for result in results), 1)
        self.assertEqual(len(self.store.snapshot()[0].profiles), 1)

    def test_mutated_models_are_revalidated_and_loaded_models_are_detached(self):
        request = self.change()
        request.panels.rows = 63
        with self.assertRaises(ValidationError):
            self.store.save(request)
        created, _ = self.store.save(self.change())
        created.profiles[0].panels.rows = 8
        self.assertEqual(self.store.snapshot()[0].profiles[0].panels.rows, 64)

    def test_corrupt_existing_file_is_preserved_for_read_and_write(self):
        request = self.change()
        for data in (b"{broken", b'{"schema_version":true,"profiles":[]}', b"x" * (MAX_PROFILE_BYTES + 1)):
            self.path.write_bytes(data)
            with self.assertRaises(ProfileStorageError):
                self.store.snapshot()
            with self.assertRaises(ProfileStorageError):
                self.store.save(request)
            self.assertEqual(self.path.read_bytes(), data)

    def test_failed_atomic_replace_keeps_previous_file_and_cleans_temp(self):
        request = self.change()
        before = self.path.read_bytes()
        with patch("lumigrid_matrix.config.os.replace", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                self.store.save(request)
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(list(self.path.parent.glob("*.tmp")), [])

    def test_linked_and_special_profile_files_are_not_followed_or_replaced(self):
        self.store.snapshot()
        target = self.path.with_name("preserved.json")
        self.path.rename(target)
        original = target.read_bytes()
        self.path.symlink_to(target)
        with self.assertRaises(OSError):
            self.store.snapshot()
        self.path.unlink()
        os.link(target, self.path)
        with self.assertRaises(ProfileStorageError):
            self.store.snapshot()
        self.path.unlink()
        os.mkfifo(self.path)
        with self.assertRaises(ProfileStorageError):
            self.store.snapshot()
        self.path.unlink()
        self.assertEqual(target.read_bytes(), original)

    def test_unconfirmed_imports_are_safe_but_geometry_is_still_validated(self):
        source = PanelConfig().model_dump(mode="json")
        source.update(backend="hub75", confirmed=False)
        request = ProfileWrite(name="Imported", panels=source, revision=self.store.snapshot()[1])
        self.assertFalse(request.panels.confirmed)
        source.update(chain_length=1, parallel=1, pixel_mapper="Remap:64,64|64,0n")
        with self.assertRaises(ValidationError):
            ProfileWrite(name="Invalid", panels=source, revision=request.revision)

    def test_profile_metadata_and_schema_are_strict(self):
        for changes in ({"name": "   "}, {"name": "Two\nlines"}, {"name": "x" * 65},
                        {"notes": "x" * 241}, {"id": "../../file"}, {"revision": True}):
            values = {"name": "Profile", "panels": PanelConfig(), "revision": "a" * 64, **changes}
            with self.subTest(changes=changes), self.assertRaises(ValidationError):
                ProfileWrite(**values)
        with self.assertRaises(ValidationError):
            ProfileCollection.model_validate({"schema_version": 1, "profiles": [], "secret": "no"})


if __name__ == "__main__":
    unittest.main()
