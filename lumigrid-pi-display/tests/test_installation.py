"""Service privilege boundaries and real installer rollback functions."""

import configparser
from pathlib import Path
import re
import shlex
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


def unit(name):
    parsed = configparser.ConfigParser(interpolation=None)
    parsed.optionxform = str
    parsed.read(ROOT / "systemd" / name)
    return parsed


class ServiceContractTests(unittest.TestCase):
    def test_main_can_initialize_either_backend_and_has_fixed_recovery(self):
        service = unit("lumigrid-matrix.service")["Service"]
        self.assertEqual(service["User"], "root")
        self.assertEqual(service["Group"], "lumigrid")
        self.assertEqual(shlex.split(service["ExecStartPre"])[1:], ["-m", "lumigrid_matrix.panel_apply", "recover"])
        self.assertIn("/var/lib/lumigrid-matrix-control", service["ReadWritePaths"].split())
        self.assertEqual(service["NoNewPrivileges"], "true")
        self.assertNotIn("StateDirectory", service)
        self.assertNotEqual(service.get("PrivateDevices"), "true")

    def test_apply_worker_survives_main_restart_and_only_runs_fixed_process(self):
        definition = unit("lumigrid-matrix-apply.service")
        service = definition["Service"]
        self.assertEqual(service["Type"], "oneshot")
        self.assertEqual(service["User"], "root")
        self.assertEqual(shlex.split(service["ExecStart"]),
                         ["/opt/lumigrid-matrix/venv/bin/python", "-m", "lumigrid_matrix.panel_apply", "process"])
        self.assertGreaterEqual(int(service["TimeoutStartSec"]), 180)
        self.assertLessEqual(int(service["TimeoutStartSec"]), 300)
        self.assertEqual(service["NoNewPrivileges"], "true")
        self.assertEqual(service["PrivateDevices"], "true")
        self.assertEqual(service["ProtectSystem"], "strict")
        for dependency in ("Requires", "BindsTo", "PartOf", "Conflicts", "Before", "After"):
            self.assertNotIn("lumigrid-matrix.service", definition["Unit"].get(dependency, ""))
        watcher = unit("lumigrid-matrix-apply.path")
        self.assertEqual(watcher["Path"]["PathExists"], "/var/lib/lumigrid-matrix/panel-apply-request.json")
        self.assertEqual(watcher["Path"]["Unit"], "lumigrid-matrix-apply.service")

    def test_scripts_parse_and_native_flag_conflicts_exit_before_deployment(self):
        subprocess.run(["bash", "-n", str(ROOT / "install.sh"), str(ROOT / "uninstall.sh")], check=True)
        result = subprocess.run(["bash", str(ROOT / "install.sh"), "--with-hub75", "--without-hub75"],
                                capture_output=True, text=True, timeout=5)
        self.assertEqual(result.returncode, 2)
        self.assertIn("Choose one native driver option", result.stderr)


class InstallerRollbackTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.base = Path(self.directory.name)
        for relative in ("root", "release/rollback", "units/dropins", "control"):
            (self.base / relative).mkdir(parents=True, exist_ok=True)
        self.values = {
            "TASK_ROOT": self.base / "root", "TASK_RELEASE": self.base / "release",
            "TASK_UNIT": self.base / "units/main.service", "TASK_DROPIN": self.base / "units/dropins/hardware.conf",
            "TASK_APPLY_UNIT": self.base / "units/apply.service", "TASK_APPLY_PATH_UNIT": self.base / "units/apply.path",
            "TASK_APPLY_REQUEST": self.base / "panel-apply-request.json",
            "TASK_CONTROL_DIR": self.base / "control", "TASK_PREVIOUS_APP": "old-app", "TASK_PREVIOUS_VENV": "old-venv",
            "TASK_WAS_ACTIVE": 1, "TASK_WAS_ENABLED": 1,
            "TASK_APPLY_WAS_ACTIVE": 1, "TASK_APPLY_WAS_ENABLED": 1,
            "TASK_COMPLETED": 0, "TASK_APPLY_PAUSED": 1, "TASK_CONTROL_CHANGED": 1,
            "TASK_APPLY_UNITS_CHANGED": 1, "TASK_ACTIVATED": 1,
        }
        self.source = (ROOT / "install.sh").read_text()
        self.log = self.base / "systemctl.log"

    def _function(self, name):
        match = re.search(r"(?ms)^" + name + r"\(\) \{\n.*?^\}\n", self.source)
        self.assertIsNotNone(match, name)
        return match[0]

    def _prepare_files(self):
        for key, backup in (("TASK_UNIT", "unit"), ("TASK_DROPIN", "dropin"),
                            ("TASK_APPLY_UNIT", "apply-unit"), ("TASK_APPLY_PATH_UNIT", "apply-path-unit")):
            Path(self.values[key]).write_text("new " + backup)
            (self.base / "release/rollback" / backup).write_text("old " + backup)
        for name in ("capabilities.json", "status.json", "last-good-hardware.json"):
            (self.base / "control" / name).write_text("new " + name)
            (self.base / "release/rollback" / name).write_text("old " + name)
        for name in ("app", "venv"):
            (self.base / "root" / name).symlink_to("new-" + name)

    def _finish(self, worker="inactive"):
        assignments = "\n".join(f"{key}={shlex.quote(str(value))}" for key, value in self.values.items())
        fake_systemctl = f"""
systemctl() {{
  echo "$*" >>{shlex.quote(str(self.log))}
  if [[ "$1" == show ]]; then echo {shlex.quote(worker)}; fi
  return 0
}}
"""
        functions = "\n".join(self._function(name) for name in ("apply_worker_running", "restore_link", "restore_file", "finish"))
        return subprocess.run(["bash", "-c", assignments + "\n" + fake_systemctl + functions + "\n(exit 7)\nfinish\n"],
                              capture_output=True, text=True, timeout=5)

    def test_failed_activation_restores_release_helpers_control_files_and_watcher(self):
        self._prepare_files()
        result = self._finish()
        self.assertEqual(result.returncode, 7, result.stderr)
        self.assertEqual((self.base / "root/app").readlink(), Path("old-app"))
        self.assertEqual((self.base / "root/venv").readlink(), Path("old-venv"))
        self.assertEqual(Path(self.values["TASK_UNIT"]).read_text(), "old unit")
        self.assertEqual(Path(self.values["TASK_APPLY_UNIT"]).read_text(), "old apply-unit")
        self.assertEqual(Path(self.values["TASK_APPLY_PATH_UNIT"]).read_text(), "old apply-path-unit")
        for name in ("capabilities.json", "status.json", "last-good-hardware.json"):
            self.assertEqual((self.base / "control" / name).read_text(), "old " + name)
        calls = self.log.read_text().splitlines()
        self.assertIn("start lumigrid-matrix.service", calls)
        self.assertIn("enable lumigrid-matrix-apply.path", calls)
        self.assertIn("start lumigrid-matrix-apply.path", calls)
        self.assertNotIn("stop lumigrid-matrix-apply.service", calls)

    def test_build_failure_restores_availability_without_restarting_running_main(self):
        self._prepare_files()
        self.values.update(TASK_ACTIVATED=0, TASK_APPLY_UNITS_CHANGED=0)
        result = self._finish()
        self.assertEqual(result.returncode, 7, result.stderr)
        self.assertEqual((self.base / "root/app").readlink(), Path("new-app"))
        self.assertEqual((self.base / "control/capabilities.json").read_text(), "old capabilities.json")
        calls = self.log.read_text().splitlines()
        self.assertNotIn("stop lumigrid-matrix.service", calls)
        self.assertNotIn("start lumigrid-matrix.service", calls)
        self.assertIn("start lumigrid-matrix-apply.path", calls)

    def test_final_publication_race_does_not_interrupt_an_active_worker(self):
        self._prepare_files()
        result = self._finish(worker="activating")
        self.assertEqual(result.returncode, 7, result.stderr)
        self.assertIn("current release was retained", result.stderr)
        self.assertEqual((self.base / "root/app").readlink(), Path("new-app"))
        self.assertFalse((self.base / "control/capabilities.json").exists())
        calls = self.log.read_text().splitlines()
        self.assertNotIn("stop lumigrid-matrix.service", calls)
        self.assertNotIn("stop lumigrid-matrix-apply.service", calls)
        self.assertIn("start lumigrid-matrix-apply.path", calls)

    def test_final_publication_race_preserves_a_queued_job_and_resumes_watcher(self):
        self._prepare_files()
        Path(self.values["TASK_APPLY_REQUEST"]).write_text("accepted request")
        result = self._finish()
        self.assertEqual(result.returncode, 7, result.stderr)
        self.assertEqual((self.base / "root/app").readlink(), Path("new-app"))
        self.assertTrue(Path(self.values["TASK_APPLY_REQUEST"]).exists())
        self.assertFalse((self.base / "control/capabilities.json").exists())
        calls = self.log.read_text().splitlines()
        self.assertNotIn("stop lumigrid-matrix.service", calls)
        self.assertNotIn("stop lumigrid-matrix-apply.path", calls)
        self.assertIn("start lumigrid-matrix-apply.path", calls)


if __name__ == "__main__":
    unittest.main()
