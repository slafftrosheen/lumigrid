"""Configuration behavior that protects the display and operator edits."""

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import stat
import tempfile
import threading
import unittest
from unittest.mock import patch

from pydantic import ValidationError

from lumigrid_matrix.config import (
    AppConfig,
    ConfigConflict,
    ConfigStore,
    DisplayConfig,
    NightConfig,
    PanelConfig,
    SceneConfig,
    SensorConfig,
    panel_geometry,
)


class ModelTests(unittest.TestCase):
    def test_defaults_are_safe_and_independent(self):
        first, second = AppConfig(), AppConfig()
        self.assertEqual(first.panels.backend, "simulator")
        self.assertEqual(first.sensor.backend, "disabled")
        self.assertEqual(first.display.timezone, "Europe/Riga")
        self.assertEqual(panel_geometry(first.panels), (448, 128))
        self.assertEqual((first.panels.cols, first.panels.rows), (64, 64))
        self.assertEqual((first.panels.gpio_slowdown, first.panels.pwm_bits), (2, 7))
        self.assertFalse(first.panels.confirmed)
        self.assertFalse(first.panels.show_refresh_rate)
        self.assertEqual((first.display.brightness, first.display.night.brightness), (25, 8))
        self.assertEqual([scene.kind for scene in first.scenes if scene.enabled], ["clock", "temperature"])
        self.assertEqual([(scene.duration, scene.color) for scene in first.scenes if scene.enabled],
                         [(8, "#00d4ff"), (5, "#ff9500")])
        reference_path = Path(__file__).resolve().parents[1] / "config" / "defaults.json"
        reference = AppConfig.model_validate_json(reference_path.read_bytes())
        self.assertEqual(reference, first)
        first.scenes[0].color = "#ffffff"
        self.assertNotEqual(first.scenes[0].color, second.scenes[0].color)

    def test_geometry_models_both_supported_wiring_arrangements(self):
        parallel = PanelConfig(cols=32, rows=16)
        folded = PanelConfig(cols=32, rows=16, chain_length=14, parallel=1, pixel_mapper="U-mapper")
        self.assertEqual(panel_geometry(parallel), (224, 32))
        self.assertEqual(panel_geometry(folded), panel_geometry(parallel))

    def test_hardware_requires_confirmation_and_valid_topology(self):
        invalid = [
            {"backend": "hub75"},
            {"pixel_mapper": "U-mapper"},
            {"pixel_mapper": "U-mapper", "parallel": 1, "chain_length": 7},
            {"mapping": "adafruit-hat", "parallel": 2},
            {"cols": 128, "chain_length": 32, "rows": 64, "parallel": 3},
            {"rgb_sequence": "RRG"},
            {"rows": 24},
            {"cols": 23},
        ]
        for values in invalid:
            with self.subTest(values=values), self.assertRaises(ValidationError):
                PanelConfig(**values)
        self.assertEqual(PanelConfig(backend="hub75", confirmed=True).backend, "hub75")
        self.assertEqual(PanelConfig(mapping="adafruit-hat", parallel=1).parallel, 1)
        self.assertTrue(PanelConfig(show_refresh_rate=True).show_refresh_rate)

    def test_hardware_i2c_pin_conflict_is_rejected(self):
        data = AppConfig().model_dump()
        data["panels"].update(backend="hub75", confirmed=True, parallel=3)
        data["sensor"]["backend"] = "sht2x"
        with self.assertRaisesRegex(ValidationError, "GPIO2/3"):
            AppConfig.model_validate(data)
        data["panels"]["backend"] = "simulator"
        self.assertEqual(AppConfig.model_validate(data).sensor.backend, "sht2x")

    def test_schedule_and_timezone_validation(self):
        for values in [{"start": "24:00"}, {"end": "07:60"}, {"start": "7:00"}, {"enabled": True, "start": "07:00", "end": "07:00"}]:
            with self.subTest(values=values), self.assertRaises(ValidationError):
                NightConfig(**values)
        for zone in ["Invalid/Timezone", "../../etc/passwd", "/etc/localtime"]:
            with self.subTest(zone=zone), self.assertRaises(ValidationError):
                DisplayConfig(timezone=zone)
        self.assertEqual(DisplayConfig(timezone="UTC").timezone, "UTC")

    def test_sensor_stale_window_and_finite_numbers(self):
        with self.assertRaises(ValidationError):
            SensorConfig(poll_seconds=20, stale_seconds=30)
        for value in [float("nan"), float("inf"), float("-inf")]:
            for field in ["temperature_offset", "humidity_offset", "poll_seconds", "stale_seconds"]:
                with self.subTest(value=value, field=field), self.assertRaises(ValidationError):
                    SensorConfig(**{field: value})
            with self.assertRaises(ValidationError):
                SceneConfig(id="clock", kind="clock", duration=value)

    def test_strict_types_and_unknown_fields(self):
        constructors = [
            (PanelConfig, {"parallel": "2"}),
            (PanelConfig, {"chain_length": True}),
            (PanelConfig, {"rows": 32.0}),
            (PanelConfig, {"show_refresh_rate": "true"}),
            (PanelConfig, {"show_refresh_rate": 1}),
            (DisplayConfig, {"brightness": "50"}),
            (DisplayConfig, {"power": 1}),
            (DisplayConfig, {"brightnes": 20}),
            (SensorConfig, {"i2c_bus": "1"}),
            (NightConfig, {"enabled": "false"}),
            (AppConfig, {"schema_version": True}),
            (AppConfig, {"schema_version": 1.0}),
            (AppConfig, {"unexpected": 1}),
        ]
        for constructor, values in constructors:
            with self.subTest(model=constructor.__name__, values=values), self.assertRaises(ValidationError):
                constructor(**values)

    def test_playlist_constraints(self):
        invalid_playlists = [
            [],
            [SceneConfig(id="clock", kind="clock", enabled=False)],
            [SceneConfig(id="same", kind="clock"), SceneConfig(id="same", kind="temperature")],
            [SceneConfig(id=f"scene_{i}", kind="clock") for i in range(33)],
        ]
        for playlist in invalid_playlists:
            with self.subTest(length=len(playlist)), self.assertRaises(ValidationError):
                AppConfig(scenes=playlist)
        for values in [{"id": "bad id"}, {"color": "red"}, {"duration": 0}, {"text": "x" * 161}]:
            fields = {"id": "scene", "kind": "text", **values}
            with self.subTest(values=values), self.assertRaises(ValidationError):
                SceneConfig(**fields)


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / "device" / "config.json"
        self.store = ConfigStore(self.path)

    def test_creation_and_round_trip(self):
        config, revision = self.store.snapshot()
        self.assertEqual(len(revision), 64)
        self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o640)
        config.display.brightness = 47
        config.scenes.append(SceneConfig(id="message", kind="text", text="Sveiki! Привет!"))
        saved, next_revision = self.store.save(config, revision)
        self.assertNotEqual(revision, next_revision)
        self.assertEqual(self.store.load(), saved)
        self.assertEqual(self.store.snapshot()[1], next_revision)
        self.assertEqual(self.store.save(saved, next_revision)[1], next_revision)

    def test_loaded_models_do_not_mutate_disk(self):
        config, revision = self.store.snapshot()
        config.display.brightness = 94
        other, other_revision = self.store.snapshot()
        self.assertEqual(other.display.brightness, 25)
        self.assertEqual(other_revision, revision)

    def test_stale_revision_cannot_overwrite_newer_save(self):
        first, old_revision = self.store.snapshot()
        second_store = ConfigStore(self.path)
        second, _ = second_store.snapshot()
        second.display.brightness = 50
        _, current_revision = second_store.save(second, old_revision)
        first.display.brightness = 60
        with self.assertRaises(ConfigConflict) as caught:
            self.store.save(first, old_revision)
        self.assertEqual(caught.exception.actual_revision, current_revision)
        self.assertEqual(self.store.load().display.brightness, 50)

    def test_external_file_edits_change_revision(self):
        config, revision = self.store.snapshot()
        edited = config.model_dump()
        edited["display"]["brightness"] = 61
        self.path.write_text(json.dumps(edited), encoding="utf-8")
        external, external_revision = self.store.snapshot()
        self.assertEqual(external.display.brightness, 61)
        self.assertNotEqual(external_revision, revision)
        with self.assertRaises(ConfigConflict):
            self.store.save(config, revision)

    def test_corrupt_or_unknown_existing_config_is_not_overwritten(self):
        self.store.load()
        for raw in [b"{partial", b'{"schema_version":2}', b'{"unknown":true}']:
            self.path.write_bytes(raw)
            with self.subTest(raw=raw), self.assertRaises(ValidationError):
                self.store.load()
            self.assertEqual(self.path.read_bytes(), raw)

    def test_oversized_config_is_rejected_without_replacement(self):
        self.store.load()
        raw = b" " * (ConfigStore.MAX_CONFIG_BYTES + 1)
        self.path.write_bytes(raw)
        with self.assertRaisesRegex(ValueError, "exceeds"):
            self.store.load()
        self.assertEqual(self.path.read_bytes(), raw)

    def test_invalid_mutated_model_is_revalidated_before_save(self):
        config, revision = self.store.snapshot()
        config.display.brightness = 101
        with self.assertRaises(ValidationError):
            self.store.save(config, revision)
        self.assertEqual(self.store.snapshot()[1], revision)

    def test_failed_replace_keeps_previous_file_and_removes_temp(self):
        config, revision = self.store.snapshot()
        original = self.path.read_bytes()
        config.display.brightness = 56
        with patch("lumigrid_matrix.config.os.replace", side_effect=PermissionError("read only")):
            with self.assertRaises(PermissionError):
                self.store.save(config, revision)
        self.assertEqual(self.path.read_bytes(), original)
        self.assertEqual(list(self.path.parent.glob("*.tmp")), [])

    def test_two_stores_racing_same_revision_only_commit_once(self):
        config, revision = self.store.snapshot()
        barrier = threading.Barrier(2)

        def attempt(value):
            candidate = config.model_copy(deep=True)
            candidate.display.brightness = value
            other_store = ConfigStore(self.path)
            barrier.wait(timeout=5)
            try:
                other_store.save(candidate, revision)
                return "saved"
            except ConfigConflict:
                return "conflict"

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(attempt, [40, 70]))
        self.assertCountEqual(results, ["saved", "conflict"])
        self.assertIn(self.store.load().display.brightness, [40, 70])


if __name__ == "__main__":
    unittest.main()
