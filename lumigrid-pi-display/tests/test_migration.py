"""Legacy import preserves operator settings and never executes input files."""
from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import stat
import tempfile
import unittest

from lumigrid_matrix.config import AppConfig, panel_geometry
from lumigrid_matrix.migrate import MAX_SOURCE_BYTES, convert_legacy, main, write_new_config


class MigrationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.folder = Path(self.temporary.name)
        self.settings = self.folder / "settings.json"
        self.hardware = self.folder / "hardware.env"
        self.output = self.folder / "import.json"
        self.settings.write_text("{}\n", encoding="utf-8")

    def test_complete_conversion_preserves_settings_and_bench_profile(self):
        original = {
            "timezone": "Europe/Helsinki",
            "clock_seconds": 11,
            "temperature_seconds": 7,
            "brightness": 42,
            "clock_color": "#00ff44",
            "temperature_color": "#aabbcc",
            "night_enabled": True,
            "night_start": "23:30",
            "night_end": "06:15",
            "night_brightness": 9,
        }
        self.settings.write_text(json.dumps(original), encoding="utf-8")
        self.hardware.write_text(
            '# Existing bench setup\nDISPLAY_ARGS="--chain 1 --parallel 1 --slowdown 3 --pwm-bits 6 --i2c-bus 2 --show-refresh"\n',
            encoding="utf-8",
        )
        before = (self.settings.read_bytes(), self.hardware.read_bytes())
        config = convert_legacy(self.settings, self.hardware)
        self.assertEqual(panel_geometry(config.panels), (64, 64))
        self.assertEqual(config.panels.gpio_slowdown, 3)
        self.assertEqual(config.panels.pwm_bits, 6)
        self.assertTrue(config.panels.show_refresh_rate)
        self.assertEqual(config.sensor.i2c_bus, 2)
        self.assertEqual(config.display.timezone, original["timezone"])
        self.assertEqual(config.display.brightness, 42)
        self.assertEqual(config.display.night.model_dump(), {
            "enabled": True, "start": "23:30", "end": "06:15", "brightness": 9,
        })
        clock = next(scene for scene in config.scenes if scene.kind == "clock")
        temperature = next(scene for scene in config.scenes if scene.kind == "temperature")
        self.assertEqual((clock.duration, clock.color), (11, "#00ff44"))
        self.assertEqual((temperature.duration, temperature.color), (7, "#aabbcc"))
        self.assertEqual(config.panels.backend, "simulator")
        self.assertFalse(config.panels.confirmed)
        self.assertEqual(config.sensor.backend, "disabled")
        write_new_config(self.output, config)
        self.assertEqual(AppConfig.model_validate_json(self.output.read_bytes()), config)
        self.assertEqual(stat.S_IMODE(self.output.stat().st_mode), 0o640)
        self.assertEqual((self.settings.read_bytes(), self.hardware.read_bytes()), before)

    def test_optional_hardware_file_uses_recorded_wall_defaults(self):
        config = convert_legacy(self.settings)
        self.assertEqual(panel_geometry(config.panels), (448, 128))
        self.assertEqual(config.panels.gpio_slowdown, 2)
        self.assertEqual(config.panels.pwm_bits, 7)
        self.assertFalse(config.panels.show_refresh_rate)
        self.assertEqual(config.sensor.backend, "disabled")
        self.assertEqual(config.display.brightness, 25)

    def test_unquoted_environment_and_equals_arguments_are_supported(self):
        self.hardware.write_text('DISPLAY_ARGS=--chain=7 --parallel=1 --show-refresh # bench\n')
        config = convert_legacy(self.settings, self.hardware)
        self.assertEqual(panel_geometry(config.panels), (448, 64))
        self.assertTrue(config.panels.show_refresh_rate)

    def test_invalid_unknown_duplicate_and_oversized_settings_are_rejected(self):
        cases = [
            '{"unknown": true}',
            '{"brightness": true}',
            '{"brightness": 0}',
            '{"clock_seconds": 121}',
            '{"temperature_color": "red"}',
            '{"timezone": "Bad/Timezone"}',
            '{"night_enabled": true, "night_start": "22:00", "night_end": "22:00"}',
            '{"brightness": 30, "brightness": 31}',
            '[]',
            ' ' * (MAX_SOURCE_BYTES + 1),
        ]
        for raw in cases:
            with self.subTest(raw=raw[:80]):
                self.settings.write_text(raw, encoding="utf-8")
                with self.assertRaises(ValueError):
                    convert_legacy(self.settings)
                self.assertFalse(self.output.exists())

    def test_unknown_hardware_and_identity_overrides_fail_explicitly(self):
        cases = [
            'DISPLAY_ARGS="--unknown 1"',
            'DISPLAY_ARGS="--chain 8"',
            'DISPLAY_ARGS="--parallel 3"',
            'DISPLAY_ARGS="--i2c-bus -1"',
            'DISPLAY_ARGS="--drop-user custom"',
            'DISPLAY_ARGS="--drop-group custom"',
            'DISPLAY_ARGS="--chain 1"\nDISPLAY_ARGS="--chain 7"',
            'LUMIGRID_WEB_PASSWORD=not-read',
            'DISPLAY_ARGS="unterminated',
        ]
        for raw in cases:
            with self.subTest(raw=raw):
                self.hardware.write_text(raw, encoding="utf-8")
                with self.assertRaises(ValueError):
                    convert_legacy(self.settings, self.hardware)
        self.hardware.write_text('DISPLAY_ARGS="--drop-user lumigrid-render"')
        with self.assertRaisesRegex(ValueError, "service uses lumigrid"):
            convert_legacy(self.settings, self.hardware)

    def test_shell_substitutions_are_data_and_never_execute(self):
        marker = self.folder / "must-not-exist"
        self.hardware.write_text(f'DISPLAY_ARGS="--chain 7 $(touch {marker})"\n')
        with self.assertRaises(ValueError):
            convert_legacy(self.settings, self.hardware)
        self.assertFalse(marker.exists())

    def test_existing_file_symlink_and_source_output_are_preserved(self):
        config = convert_legacy(self.settings)
        self.output.write_bytes(b"existing operator data")
        with self.assertRaises(FileExistsError):
            write_new_config(self.output, config)
        self.assertEqual(self.output.read_bytes(), b"existing operator data")
        with self.assertRaises(FileExistsError):
            write_new_config(self.settings, config)
        self.assertEqual(self.settings.read_text(), "{}\n")
        linked = self.folder / "linked.json"
        linked.symlink_to(self.settings)
        with self.assertRaises(FileExistsError):
            write_new_config(linked, config)
        self.assertTrue(linked.is_symlink())
        self.assertEqual(self.settings.read_text(), "{}\n")

    def test_cli_invalid_input_does_not_create_output_and_valid_input_does(self):
        self.settings.write_text('{"brightness": -1}')
        args = ["--settings", str(self.settings), "--output", str(self.output)]
        with redirect_stderr(io.StringIO()), redirect_stdout(io.StringIO()):
            self.assertEqual(main(args), 2)
        self.assertFalse(self.output.exists())
        self.settings.write_text("{}")
        with redirect_stdout(io.StringIO()):
            self.assertEqual(main(args), 0)
        first = self.output.read_bytes()
        with redirect_stderr(io.StringIO()), redirect_stdout(io.StringIO()):
            self.assertEqual(main(args), 2)
        self.assertEqual(self.output.read_bytes(), first)


if __name__ == "__main__":
    unittest.main()
