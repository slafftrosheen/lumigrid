"""Managed panel changes with fake service/HTTP boundaries; no real GPIO or units."""
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from contextlib import contextmanager
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import stat
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import uuid

from lumigrid_matrix.config import AppConfig, ConfigStore
from lumigrid_matrix.panel_apply import (
    ApplyError, ApplyPaths, PanelApplyCoordinator, PanelApplyWorker,
    _NoRedirect, _hardware, _request, _write,
)


class PanelApplyTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        state, control = self.root / "state", self.root / "control"
        state.mkdir(mode=0o750)
        control.mkdir(mode=0o750)
        self.paths = ApplyPaths(state / "config.json", state / "request.json", control, self.root / "environment")
        self.paths.environment.write_text("LUMIGRID_HOST=0.0.0.0\nLUMIGRID_PORT=8080\nLUMIGRID_TOKEN=" + "a" * 40 + "\n")
        self.paths.environment.chmod(0o640)
        self.store = ConfigStore(self.paths.config)
        initial, _ = self.store.snapshot()
        self.initial = initial
        self.active = _hardware(initial)
        self.elapsed = 0.0
        self.healthy = True
        self.operations = []
        self.restart_outcomes = []
        self.native = self.board = False
        self.account = SimpleNamespace(
            pw_uid=os.geteuid() or 65534, pw_gid=os.getegid() or 65534, pw_name="lumigrid",
        )
        self.worker = PanelApplyWorker(
            self.paths, account=self.account, runner=self.run_service, fetcher=self.fetch,
            sleep=self.sleep, monotonic=lambda: self.elapsed, owner_uid=os.geteuid(),
        )
        self.worker.native_capabilities = lambda: (self.native, self.board)
        self.worker.install()
        self.coordinator = PanelApplyCoordinator(self.store, self.paths, owner_uid=os.geteuid())

    def sleep(self, seconds):
        self.elapsed += seconds

    def run_service(self, operation):
        self.assertIn(operation, {"restart", "reset-failed"})
        self.operations.append(operation)
        if operation == "restart":
            self.healthy = self.restart_outcomes.pop(0) if self.restart_outcomes else True
            if self.healthy:
                self.active = _hardware(self.store.snapshot()[0])

    def fetch(self, endpoint):
        self.assertIn(endpoint, {"/healthz", "/api/panels/state"})
        if not self.healthy:
            raise OSError("Service is restarting")
        return {"ok": True} if endpoint == "/healthz" else {"active": deepcopy(self.active)}

    def save_target(self, *, hardware=True, display=False):
        current, revision = self.store.snapshot()
        data = current.model_dump(mode="json")
        if hardware:
            data["panels"].update(chain_length=1, parallel=1)
            data["sensor"].update(backend="demo", i2c_bus=2, address=0x41)
        if display:
            data["display"].update(brightness=73, timezone="UTC")
            data["scenes"][0].update(duration=19, color="#12abcd")
            data["sensor"].update(temperature_offset=1.25, humidity_offset=-2.5)
        return self.store.save(AppConfig.model_validate(data), expected_revision=revision)

    def own_request(self):
        # When tests run as root, model the request written by the non-root web
        # account; ordinary non-root test runners already create that ownership.
        if os.geteuid() == 0 and self.paths.request.exists():
            os.chown(self.paths.request, self.account.pw_uid, self.account.pw_gid)

    def queue(self, revision=None):
        if revision is None:
            revision = self.store.snapshot()[1]
        job = self.coordinator.queue(revision)
        self.own_request()
        return job

    def publish(self, *, revision=None, **overrides):
        document = {
            "operation": "apply_hardware", "job_id": str(uuid.uuid4()),
            "revision": revision or hashlib.sha256(self.paths.config.read_bytes()).hexdigest(),
            "created_at": "2026-01-01T00:00:00+00:00",
        }
        document.update(overrides)
        self.paths.request.write_text(json.dumps(document))
        self.paths.request.chmod(0o640)
        self.own_request()
        return document

    def state(self):
        return json.loads(self.paths.status.read_text())

    def interrupted(self, job):
        _write(self.paths.status, {
            **job, "state": "applying", "worker_pid": 2147483647,
            "worker_identity": "a-worker-from-an-earlier-boot", "message": "Applying",
        }, os.geteuid(), self.account.pw_gid)

    def test_install_seeds_checkpoint_from_verified_active_state_before_advertising_apply(self):
        self.assertEqual(json.loads(self.paths.checkpoint.read_text()), self.active)
        caps = self.coordinator.capabilities()
        self.assertTrue(caps["apply_available"])
        self.assertFalse(caps["native_available"])
        self.assertEqual(self.coordinator.status()["state"], "idle")
        self.assertEqual(stat.S_IMODE(self.paths.checkpoint.stat().st_mode), 0o640)

    def test_enabled_install_requires_health_and_disabled_install_preserves_checkpoint(self):
        before = self.paths.checkpoint.read_bytes()
        self.healthy = False
        with self.assertRaises((OSError, ApplyError)):
            self.worker.install(enabled=True)
        self.assertEqual(self.paths.checkpoint.read_bytes(), before)
        self.worker.install(enabled=False)
        self.assertEqual(self.paths.checkpoint.read_bytes(), before)
        self.assertFalse(self.coordinator.capabilities()["apply_available"])

    def test_two_coordinators_cannot_replace_each_others_queued_job(self):
        _, revision = self.save_target()
        other = PanelApplyCoordinator(self.store, self.paths, owner_uid=os.geteuid())
        original_snapshot = self.store.snapshot
        barrier = threading.Barrier(2)
        def snapshot_together():
            result = original_snapshot()
            barrier.wait(timeout=2)
            return result
        def enqueue(coordinator):
            try:
                return coordinator.queue(revision)
            except ApplyError as exc:
                return exc
        with patch.object(self.store, "snapshot", side_effect=snapshot_together):
            with ThreadPoolExecutor(max_workers=2) as pool:
                results = list(pool.map(enqueue, (self.coordinator, other)))
        self.assertEqual(sum(isinstance(value, dict) for value in results), 1)
        winner = next(value for value in results if isinstance(value, dict))
        queued = _request(json.loads(self.paths.request.read_text()))
        self.assertEqual(queued["job_id"], winner["job_id"])
        self.assertEqual(self.paths.request.stat().st_nlink, 1)
        self.assertEqual(stat.S_IMODE(self.paths.request.stat().st_mode), 0o640)

    def test_success_restarts_only_the_fixed_service_and_records_active_checkpoint(self):
        target, revision = self.save_target()
        job = self.queue(revision)
        self.assertTrue(self.coordinator.busy())
        self.worker.process()
        self.assertEqual(self.operations, ["reset-failed", "restart"])
        self.assertEqual(self.state()["state"], "applied")
        self.assertEqual(self.state()["job_id"], job["job_id"])
        self.assertEqual(self.state()["resulting_revision"], revision)
        self.assertEqual(self.active, _hardware(target))
        self.assertEqual(json.loads(self.paths.checkpoint.read_text()), _hardware(target))
        self.assertFalse(self.paths.request.exists())
        self.assertFalse(self.coordinator.busy())

    def test_already_active_settings_need_no_restart(self):
        self.queue()
        self.worker.process()
        self.assertEqual(self.operations, [])
        self.assertEqual(self.state()["state"], "applied")

    def test_unreachable_service_restarts_even_when_saved_hardware_matches_checkpoint(self):
        self.queue()
        self.healthy = False
        self.worker.process()
        self.assertEqual(self.operations, ["reset-failed", "restart"])
        self.assertEqual(self.state()["state"], "applied")
        self.assertTrue(self.healthy)

    def test_checkpoint_match_requires_active_hardware_match_before_skipping_restart(self):
        different = self.initial.model_dump(mode="json")
        different["panels"].update(chain_length=2, parallel=1)
        self.active = _hardware(AppConfig.model_validate(different))
        first_snapshot = True
        def transient_state_failure(endpoint):
            nonlocal first_snapshot
            if endpoint == "/api/panels/state" and first_snapshot:
                first_snapshot = False
                raise OSError("Transient state request failure")
            return self.fetch(endpoint)
        self.worker.fetcher = transient_state_failure
        self.queue()
        self.worker.process()
        self.assertEqual(self.operations, ["reset-failed", "restart"])
        self.assertEqual(self.active, _hardware(self.initial))
        self.assertEqual(self.state()["state"], "applied")

    def test_unhealthy_but_reachable_state_cannot_replace_last_good_hardware(self):
        bad = self.initial.model_dump(mode="json")
        bad["panels"].update(chain_length=2, parallel=1)
        self.active = _hardware(AppConfig.model_validate(bad))
        self.healthy = False
        # Real hardware state remains readable when the renderer is in error.
        self.worker.fetcher = lambda endpoint: {"ok": self.healthy} if endpoint == "/healthz" else {"active": deepcopy(self.active)}
        _, revision = self.save_target()
        self.queue(revision)
        self.restart_outcomes = [False, True]
        self.worker.process()
        self.assertEqual(self.state()["state"], "rolled_back")
        self.assertEqual(self.store.load().panels, self.initial.panels)
        self.assertEqual(json.loads(self.paths.checkpoint.read_text()), _hardware(self.initial))
        self.assertEqual(self.state()["rollback_hardware"], _hardware(self.initial))

    def test_health_failure_during_active_snapshot_preserves_the_verified_checkpoint(self):
        bad = self.initial.model_dump(mode="json")
        bad["panels"].update(chain_length=2, parallel=1)
        self.active = _hardware(AppConfig.model_validate(bad))
        first_snapshot = True
        def reachable_fetch(endpoint):
            nonlocal first_snapshot
            if endpoint == "/healthz":
                return {"ok": self.healthy}
            if first_snapshot:
                first_snapshot = False
                self.healthy = False
            return {"active": deepcopy(self.active)}
        self.worker.fetcher = reachable_fetch
        _, revision = self.save_target()
        self.queue(revision)
        self.restart_outcomes = [False, True]
        self.worker.process()
        self.assertEqual(self.state()["state"], "rolled_back")
        self.assertEqual(self.store.load().panels, self.initial.panels)
        self.assertEqual(self.state()["rollback_hardware"], _hardware(self.initial))

    def test_wait_does_not_report_success_when_health_fails_during_state_read(self):
        def failing_snapshot(endpoint):
            if endpoint == "/healthz":
                return {"ok": self.healthy}
            self.healthy = False
            return {"active": deepcopy(self.active)}
        self.worker.fetcher = failing_snapshot
        self.assertFalse(self.worker._wait_healthy(self.active))

    def test_failed_new_hardware_rolls_back_without_losing_display_scenes_or_calibration(self):
        target, revision = self.save_target(display=True)
        self.restart_outcomes = [False, True]
        self.queue(revision)
        self.worker.process()
        restored, actual_revision = self.store.snapshot()
        self.assertEqual(self.state()["state"], "rolled_back")
        self.assertEqual(self.state()["resulting_revision"], actual_revision)
        self.assertNotEqual(actual_revision, revision)
        self.assertEqual(restored.panels, self.initial.panels)
        self.assertEqual(restored.sensor.backend, self.initial.sensor.backend)
        self.assertEqual(restored.sensor.i2c_bus, self.initial.sensor.i2c_bus)
        self.assertEqual(restored.sensor.address, self.initial.sensor.address)
        self.assertEqual(restored.display, target.display)
        self.assertEqual(restored.scenes, target.scenes)
        self.assertEqual(restored.sensor.temperature_offset, 1.25)
        self.assertEqual(restored.sensor.humidity_offset, -2.5)
        self.assertEqual(self.operations, ["reset-failed", "restart", "reset-failed", "restart"])
        self.assertEqual(self.paths.config.stat().st_uid, self.account.pw_uid)

    def test_stale_api_revision_never_publishes_a_request(self):
        old = self.store.snapshot()[1]
        self.save_target()
        with self.assertRaisesRegex(ApplyError, "changed"):
            self.queue(old)
        self.assertFalse(self.paths.request.exists())

    def test_config_changed_after_queue_is_preserved_without_restart(self):
        _, revision = self.save_target()
        self.queue(revision)
        newest, newest_revision = self.save_target(display=True)
        self.worker.process()
        self.assertEqual(self.state()["state"], "failed")
        self.assertEqual(self.store.snapshot(), (newest, newest_revision))
        self.assertEqual(self.operations, [])
        self.assertFalse(self.paths.request.exists())

    def test_native_capabilities_are_enforced_by_coordinator_and_worker(self):
        current, revision = self.store.snapshot()
        document = current.model_dump(mode="json")
        document["panels"].update(backend="hub75", confirmed=True)
        _, revision = self.store.save(AppConfig.model_validate(document), revision)
        with self.assertRaisesRegex(ApplyError, "HUB75 support"):
            self.queue(revision)
        self.publish(revision=revision)
        self.worker.process()
        self.assertEqual(self.state()["state"], "failed")
        self.assertIn("Compatible native", self.state()["message"])
        self.assertEqual(self.operations, [])

    def test_request_schema_rejects_commands_paths_extra_fields_and_wrong_types(self):
        self.publish(command="touch /tmp/never-executed", unit="unrelated.service")
        self.worker.process()
        self.assertEqual(self.state()["state"], "failed")
        self.assertEqual(self.operations, [])
        for overrides in ({"operation": "restart_anything"}, {"revision": True}, {"job_id": 123}, {"created_at": None}):
            with self.subTest(overrides=overrides):
                document = {"operation": "apply_hardware", "job_id": str(uuid.uuid4()), "revision": "a" * 64, "created_at": "today"}
                document.update(overrides)
                with self.assertRaises(ApplyError):
                    _request(document)

    def test_symlink_request_is_removed_without_reading_or_changing_its_target(self):
        external = self.root / "external.json"
        external.write_text('{"private": "untouched"}')
        self.paths.request.symlink_to(external)
        self.worker.process()
        self.assertEqual(self.operations, [])
        self.assertEqual(external.read_text(), '{"private": "untouched"}')
        self.assertFalse(self.paths.request.is_symlink())
        self.assertEqual(self.state()["state"], "failed")
        self.assertNotIn("untouched", self.state()["message"])

    def test_symlink_and_hardlink_config_files_never_reach_a_service_restart(self):
        original = self.paths.config.read_bytes()
        for kind in ("symlink", "hardlink"):
            with self.subTest(kind=kind):
                external = self.root / f"{kind}.json"
                external.write_bytes(original)
                self.paths.config.unlink()
                if kind == "symlink":
                    self.paths.config.symlink_to(external)
                else:
                    os.link(external, self.paths.config)
                self.publish(revision=hashlib.sha256(original).hexdigest())
                self.worker.process()
                self.assertEqual(self.operations, [])
                self.assertEqual(self.state()["state"], "failed")
                self.assertEqual(external.read_bytes(), original)
                self.paths.config.unlink()
                self.paths.config.write_bytes(original)
                self.paths.config.chmod(0o640)

    def test_dead_worker_recovery_restores_hardware_and_consumes_its_pending_request(self):
        target, revision = self.save_target(display=True)
        job = self.queue(revision)
        self.interrupted(job)
        with patch("lumigrid_matrix.panel_apply._worker_alive", return_value=False):
            self.assertEqual(self.coordinator.status()["state"], "queued")
            self.worker.recover()
        restored, _ = self.store.snapshot()
        self.assertEqual(restored.panels, self.initial.panels)
        self.assertEqual(restored.display, target.display)
        self.assertFalse(self.paths.request.exists())
        self.assertEqual(self.state()["state"], "rolled_back")
        self.assertEqual(self.operations, [])

    def test_crash_after_successful_checkpoint_advance_still_recovers_actual_previous_hardware(self):
        target, revision = self.save_target(display=True)
        self.queue(revision)
        expected = _hardware(target)
        def crash_after_write(path, document, *args, **kwargs):
            _write(path, document, *args, **kwargs)
            if path == self.paths.checkpoint and document == expected:
                raise KeyboardInterrupt("Simulated power loss after checkpoint advancement")
        with patch("lumigrid_matrix.panel_apply._write", side_effect=crash_after_write):
            with self.assertRaises(KeyboardInterrupt):
                self.worker.process()
        self.assertEqual(self.state()["state"], "applying")
        self.assertEqual(json.loads(self.paths.checkpoint.read_text()), expected)
        self.assertEqual(self.state()["rollback_hardware"], _hardware(self.initial))
        with patch("lumigrid_matrix.panel_apply._worker_alive", return_value=False):
            self.worker.recover()
        restored = self.store.load()
        self.assertEqual(self.state()["state"], "rolled_back")
        self.assertEqual(restored.panels, self.initial.panels)
        self.assertEqual(restored.display, target.display)
        self.assertEqual(json.loads(self.paths.checkpoint.read_text()), _hardware(self.initial))

    def test_invalid_per_job_rollback_never_uses_an_advanced_shared_checkpoint(self):
        target, revision = self.save_target()
        job = self.queue(revision)
        self.interrupted(job)
        state = self.state()
        state["rollback_hardware"] = {"panels": "corrupt"}
        _write(self.paths.status, state, os.geteuid(), self.account.pw_gid)
        _write(self.paths.checkpoint, _hardware(target), os.geteuid(), self.account.pw_gid)
        with patch("lumigrid_matrix.panel_apply._worker_alive", return_value=False):
            self.worker.recover()
        self.assertEqual(self.state()["state"], "failed")
        self.assertIn("no valid previous hardware snapshot", self.state()["message"])
        self.assertEqual(self.store.snapshot(), (target, revision))
        self.assertFalse(self.paths.request.exists())

    def test_recovery_interrupted_after_config_restore_can_finish_without_losing_new_preferences(self):
        target, revision = self.save_target()
        job = self.queue(revision)
        self.interrupted(job)
        state = self.state()
        state["rollback_hardware"] = _hardware(self.initial)
        _write(self.paths.status, state, os.geteuid(), self.account.pw_gid)
        _write(self.paths.checkpoint, _hardware(target), os.geteuid(), self.account.pw_gid)
        def crash_after_config_restore(path, document, *args, **kwargs):
            _write(path, document, *args, **kwargs)
            if path == self.paths.config:
                raise KeyboardInterrupt("Simulated power loss after restoring config")
        with patch("lumigrid_matrix.panel_apply._worker_alive", return_value=False):
            with patch("lumigrid_matrix.panel_apply._write", side_effect=crash_after_config_restore):
                with self.assertRaises(KeyboardInterrupt):
                    self.worker.recover()
        self.assertEqual(self.state()["state"], "applying")
        self.assertEqual(self.store.load().panels, self.initial.panels)
        self.assertEqual(json.loads(self.paths.checkpoint.read_text()), _hardware(target))
        newest, newest_revision = self.save_target(hardware=False, display=True)
        with patch("lumigrid_matrix.panel_apply._worker_alive", return_value=False):
            self.worker.recover()
        self.assertEqual(self.store.snapshot(), (newest, newest_revision))
        self.assertEqual(self.state()["state"], "rolled_back")
        self.assertEqual(self.state()["resulting_revision"], newest_revision)
        self.assertEqual(json.loads(self.paths.checkpoint.read_text()), _hardware(self.initial))
        self.assertFalse(self.paths.request.exists())

    def test_legacy_interrupted_job_without_checkpoint_reports_preserved_settings(self):
        target, revision = self.save_target()
        job = self.queue(revision)
        self.interrupted(job)
        self.paths.checkpoint.unlink()
        with patch("lumigrid_matrix.panel_apply._worker_alive", return_value=False):
            self.worker.recover()
        self.assertEqual(self.state()["state"], "failed")
        self.assertIn("Saved settings were preserved", self.state()["message"])
        self.assertEqual(self.store.snapshot(), (target, revision))
        self.assertFalse(self.paths.request.exists())

    def test_private_rollback_snapshot_remains_within_status_bound_and_is_not_exposed(self):
        _, revision = self.save_target()
        self.queue(revision)
        self.worker.process()
        state = self.state()
        # The mapper grammar permits ASCII text only. Use the full schema text
        # limit to check serialized size independently of a particular layout.
        state["rollback_hardware"]["panels"]["pixel_mapper"] = "R" * 8192
        self.worker._state(state)
        self.assertLessEqual(self.paths.status.stat().st_size, 16384)
        status = self.coordinator.status()
        self.assertEqual(status["state"], "applied")
        self.assertNotIn("rollback_hardware", status)

    def test_recovery_leaves_a_live_worker_and_its_config_alone(self):
        _, revision = self.save_target()
        job = self.queue(revision)
        self.interrupted(job)
        before = self.paths.config.read_bytes(), self.paths.status.read_bytes()
        with patch("lumigrid_matrix.panel_apply._worker_alive", return_value=True):
            self.worker.recover()
        self.assertEqual((self.paths.config.read_bytes(), self.paths.status.read_bytes()), before)
        self.assertTrue(self.paths.request.exists())

    def test_recovery_preserves_newer_manual_edit_and_an_unrelated_queued_request(self):
        _, revision = self.save_target()
        old = self.queue(revision)
        self.interrupted(old)
        newest, newest_revision = self.save_target(display=True)
        self.paths.request.unlink()
        new_job = self.publish(revision=newest_revision)
        with patch("lumigrid_matrix.panel_apply._worker_alive", return_value=False):
            self.worker.recover()
        self.assertEqual(self.store.snapshot(), (newest, newest_revision))
        self.assertEqual(self.state()["state"], "failed")
        self.assertEqual(json.loads(self.paths.request.read_text())["job_id"], new_job["job_id"])

    def test_failure_publication_cannot_delete_a_later_legitimate_queue(self):
        _, revision = self.save_target()
        self.queue(revision)
        self.save_target(display=True)  # Make the first queued job stale.
        publish_state = self.worker._state
        later = []
        def on_state(document):
            publish_state(document)
            if document["state"] == "failed":
                later.append(self.queue())
        with patch.object(self.worker, "_state", side_effect=on_state):
            self.worker.process()
        self.assertEqual(len(later), 1)
        self.assertEqual(json.loads(self.paths.request.read_text())["job_id"], later[0]["job_id"])
        self.assertEqual(self.coordinator.status()["state"], "queued")

    def test_rollback_uses_configstores_lock_and_preserves_a_racing_newer_save(self):
        _, revision = self.save_target()
        current, _ = self.store.snapshot()
        document = current.model_dump(mode="json")
        document["display"]["brightness"] = 61
        newest = AppConfig.model_validate(document)
        entered = threading.Event()
        original_lock = self.worker._config_locked
        @contextmanager
        def observed_lock():
            entered.set()
            with original_lock():
                yield
        with patch.object(self.worker, "_config_locked", observed_lock):
            with ThreadPoolExecutor(max_workers=1) as pool:
                with self.store._locked():
                    future = pool.submit(self.worker._restore, _hardware(self.initial), revision)
                    self.assertTrue(entered.wait(2))
                    with self.assertRaises(FutureTimeout):
                        future.result(timeout=0.05)
                    self.store._write_locked(self.store._serialize(newest))
                with self.assertRaisesRegex(ApplyError, "newer settings were preserved"):
                    future.result(timeout=2)
        self.assertEqual(self.store.snapshot()[0], newest)

    def test_status_reports_interrupted_worker_without_leaking_internal_identity(self):
        _, revision = self.save_target()
        job = self.queue(revision)
        self.interrupted(job)
        self.paths.request.unlink()
        with patch("lumigrid_matrix.panel_apply._worker_alive", return_value=False):
            status = self.coordinator.status()
        self.assertEqual(status["state"], "failed")
        self.assertIn("interrupted", status["message"])
        self.assertNotIn("worker_identity", status)
        self.assertNotIn("worker_pid", status)

    def test_local_fetcher_disables_proxies_and_redirects_before_sending_token(self):
        class Response:
            def __enter__(self):
                return self
            def __exit__(self, *arguments):
                return False
            def read(self, count):
                return b'{"ok": true}'
        opener = SimpleNamespace(open=lambda request, timeout: Response())
        with patch("lumigrid_matrix.panel_apply.build_opener", return_value=opener) as build:
            self.assertEqual(self.worker._fetch("/healthz"), {"ok": True})
        handlers = build.call_args.args
        self.assertTrue(any(isinstance(handler, _NoRedirect) for handler in handlers))
        self.assertTrue(any(getattr(handler, "proxies", None) == {} for handler in handlers))
        self.assertIsNone(_NoRedirect().redirect_request(None, None, 302, "Found", {}, "https://example.invalid/"))


if __name__ == "__main__":
    unittest.main()
