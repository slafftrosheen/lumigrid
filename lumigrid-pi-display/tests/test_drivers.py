"""Protocol and native-boundary tests with injected hardware, never real GPIO."""
from types import SimpleNamespace
import unittest

from PIL import Image

from lumigrid_matrix.config import PanelConfig, SensorConfig
from lumigrid_matrix.drivers import (
    HardwareError,
    Hub75Output,
    SensorReadError,
    SHT2xSensor,
    SimulationOutput,
    sht2x_crc8,
)


class FakeIdentity:
    def __init__(self, uid=0, gid=0):
        self.uid, self.gid = uid, gid
        self.groups = None

    def geteuid(self):
        return self.uid

    def getegid(self):
        return self.gid

    def initgroups(self, user, gid):
        self.groups = user, gid


class FakeOptions:
    rows = cols = chain_length = parallel = 0
    hardware_mapping = pixel_mapper_config = ""
    gpio_slowdown = multiplexing = row_address_type = pwm_bits = pwm_lsb_nanoseconds = 0
    led_rgb_sequence = panel_type = ""
    disable_hardware_pulsing = False
    show_refresh_rate = False
    brightness = 1
    drop_privileges = False
    drop_priv_user = drop_priv_group = ""


class FakeCanvas:
    def __init__(self):
        self.cleared = False
        self.image = None
        self.unsafe = None

    def Clear(self):
        self.cleared = True

    def SetImage(self, image, unsafe=True):
        self.image = image
        self.unsafe = unsafe


class MatrixDriverTests(unittest.TestCase):
    def setUp(self):
        self.identity = FakeIdentity()
        self.account = SimpleNamespace(pw_name="lumigrid", pw_uid=777, pw_gid=778)
        self.panel = PanelConfig(backend="hub75", confirmed=True)
        self.created = []

    def native(self, *, dropped=True, dimensions=(448, 128)):
        test = self

        class Matrix:
            def __init__(self, options):
                test.assertEqual(test.identity.groups, ("lumigrid", 778))
                test.assertTrue(options.drop_privileges)
                test.assertEqual(options.drop_priv_user, "lumigrid")
                test.assertEqual(options.drop_priv_group, "778")
                self.width, self.height = dimensions
                self.brightness = options.brightness
                self.active = None
                self.clear_count = 0
                self.swap_count = 0
                self.options = options
                test.created.append(self)
                if dropped:
                    test.identity.uid, test.identity.gid = 777, 778

            def Clear(self):
                self.clear_count += 1

            def CreateFrameCanvas(self):
                return FakeCanvas()

            def SwapOnVSync(self, canvas):
                self.swap_count += 1
                self.active = canvas
                return FakeCanvas()

        return SimpleNamespace(RGBMatrixOptions=FakeOptions, RGBMatrix=Matrix)

    def output(self, **kwargs):
        return Hub75Output(
            self.panel, 35, "lumigrid", matrix_module=self.native(**kwargs),
            identity=self.identity, account_lookup=lambda user: self.account,
        )

    def test_blackout_at_zero_brightness_and_vsync_frame_transfer(self):
        output = self.output()
        matrix = self.created[-1]
        frame = Image.new("RGBA", (448, 128), "red")
        output.show(frame, 0)
        self.assertTrue(matrix.active.cleared)
        self.assertIsNone(matrix.active.image)
        self.assertEqual(matrix.brightness, 1)
        output.show(frame, 25)
        self.assertEqual(matrix.brightness, 25)
        self.assertEqual(matrix.active.image.mode, "RGB")
        self.assertEqual(matrix.active.image.getpixel((0, 0)), (255, 0, 0))
        self.assertFalse(matrix.active.unsafe)
        output.close()
        output.close()
        self.assertGreaterEqual(matrix.clear_count, 2)
        with self.assertRaises(HardwareError):
            output.show(frame, 25)

    def test_failed_privilege_drop_blanks_output_and_refuses_start(self):
        with self.assertRaisesRegex(HardwareError, "drop process privileges"):
            self.output(dropped=False)
        self.assertEqual(self.identity.geteuid(), 0)
        self.assertGreaterEqual(self.created[-1].clear_count, 1)

    def test_identical_frames_skip_transfer_but_brightness_and_content_redraw(self):
        output = self.output()
        matrix = self.created[-1]
        red = Image.new("RGB", (448, 128), "red")
        blue = Image.new("RGB", (448, 128), "blue")
        output.show(red, 35)
        submitted = matrix.active
        output.show(red.copy(), 35)
        self.assertEqual(matrix.swap_count, 1)
        self.assertIs(matrix.active, submitted)
        self.assertIsNone(output._canvas.image)
        output.show(red, 25)
        self.assertEqual(matrix.swap_count, 2)
        self.assertEqual(matrix.brightness, 25)
        output.show(blue, 25)
        self.assertEqual(matrix.swap_count, 3)
        self.assertEqual(matrix.active.image.getpixel((0, 0)), (0, 0, 255))
        output.show(blue, 0)
        output.show(red, 0)
        self.assertEqual(matrix.swap_count, 4)
        self.assertTrue(matrix.active.cleared)
        output.show(red, 25)
        self.assertEqual(matrix.swap_count, 5)
        output.close()
        self.assertIsNone(output._last_submission)

    def test_failed_swap_does_not_suppress_retry_of_the_same_frame(self):
        output = self.output()
        matrix = self.created[-1]
        frame = Image.new("RGB", (448, 128), "red")
        swap = matrix.SwapOnVSync

        def failed_swap(canvas):
            raise HardwareError("injected transfer failure")

        matrix.SwapOnVSync = failed_swap
        with self.assertRaisesRegex(HardwareError, "transfer failure"):
            output.show(frame, 25)
        self.assertIsNone(output._last_submission)
        matrix.SwapOnVSync = swap
        output.show(frame, 25)
        self.assertEqual(matrix.swap_count, 1)
        self.assertEqual(matrix.brightness, 25)
        output.close()

    def test_native_dimension_mismatch_is_not_silently_cropped(self):
        with self.assertRaisesRegex(HardwareError, "dimensions differ"):
            self.output(dimensions=(224, 32))
        self.assertGreaterEqual(self.created[-1].clear_count, 1)

    def test_refresh_diagnostics_are_forwarded_to_native_options(self):
        self.panel.show_refresh_rate = True
        output = self.output()
        self.assertTrue(self.created[-1].options.show_refresh_rate)
        output.close()

    def test_frame_dimension_mismatch_is_rejected(self):
        output = self.output()
        with self.assertRaisesRegex(ValueError, "dimensions"):
            output.show(Image.new("RGB", (1, 1)), 25)
        output.close()

    def test_hardware_requires_initial_root_and_nonroot_target(self):
        self.identity.uid = 1000
        with self.assertRaisesRegex(HardwareError, "start as root"):
            self.output()
        self.identity.uid = 0
        self.account.pw_uid = 0
        with self.assertRaisesRegex(HardwareError, "non-root"):
            self.output()
        self.assertEqual(self.created, [])

    def test_unconfirmed_settings_never_open_native_driver(self):
        self.panel.confirmed = False
        with self.assertRaisesRegex(HardwareError, "Confirm"):
            self.output()
        self.assertEqual(self.created, [])

    def test_folded_simulation_uses_two_row_dimensions_without_hardware(self):
        output = SimulationOutput(PanelConfig(chain_length=14, parallel=1, pixel_mapper="U-mapper"))
        self.assertEqual((output.width, output.height), (448, 128))
        output.show(Image.new("RGB", (448, 128)), 0)
        with self.assertRaises(ValueError):
            output.show(Image.new("RGB", (448, 128)), -1)


class FakeMessages:
    @staticmethod
    def read(address, count):
        if address != 0x40 or count != 3:
            raise AssertionError("Expected an exact three-byte raw sensor read")
        return bytearray(count)


class FakeBus:
    def __init__(self, *, corrupt=False, wrong_type=False, read_error=False):
        self.corrupt = corrupt
        self.wrong_type = wrong_type
        self.read_error = read_error
        self.commands = []
        self.closed = False

    def write_byte(self, address, command):
        if address != 0x40:
            raise AssertionError("Wrong sensor address")
        self.commands.append(command)

    def i2c_rdwr(self, message):
        if self.read_error:
            raise OSError("sensor disconnected")
        raw = 0x6838 if self.commands[-1] == 0xF3 else 0x6352
        if self.wrong_type:
            raw ^= 2
        data = raw.to_bytes(2, "big")
        message[:] = data + bytes([sht2x_crc8(data) ^ self.corrupt])

    def close(self):
        self.closed = True


class SensorDriverTests(unittest.TestCase):
    def sensor(self, *buses):
        pending = iter(buses)
        self.waits = []
        return SHT2xSensor(
            SensorConfig(backend="sht2x"),
            bus_factory=lambda bus_number: next(pending),
            message_factory=FakeMessages,
            sleep=self.waits.append,
        )

    def test_datasheet_crc_vector(self):
        # SHT21 datasheet figure 15/16: data 0x6352, checksum 0x64.
        self.assertEqual(sht2x_crc8(bytes([0x63, 0x52])), 0x64)

    def test_raw_no_hold_protocol_and_status_masking(self):
        bus = FakeBus()
        sensor = self.sensor(bus)
        temperature, humidity = sensor.read()
        self.assertAlmostEqual(temperature, 24.686401367187493)
        self.assertAlmostEqual(humidity, 42.492431640625)
        self.assertEqual(bus.commands, [0xFE, 0xF3, 0xF5])
        self.assertGreaterEqual(self.waits[0], 0.015)
        self.assertGreaterEqual(self.waits[1], 0.085)
        self.assertGreaterEqual(self.waits[2], 0.029)
        sensor.close()
        self.assertTrue(bus.closed)

    def test_corrupt_sample_closes_and_reconnects_next_poll(self):
        bad, good = FakeBus(corrupt=True), FakeBus()
        sensor = self.sensor(bad, good)
        with self.assertRaisesRegex(SensorReadError, "checksum"):
            sensor.read()
        self.assertTrue(bad.closed)
        self.assertAlmostEqual(sensor.read()[0], 24.686401367187493)
        self.assertEqual(good.commands[0], 0xFE)
        sensor.close()

    def test_correct_crc_cannot_hide_wrong_measurement_type(self):
        bus = FakeBus(wrong_type=True)
        sensor = self.sensor(bus)
        with self.assertRaisesRegex(SensorReadError, "measurement type"):
            sensor.read()
        self.assertTrue(bus.closed)

    def test_disconnect_has_no_demo_fallback(self):
        bus = FakeBus(read_error=True)
        sensor = self.sensor(bus)
        with self.assertRaisesRegex(SensorReadError, "sensor disconnected"):
            sensor.read()
        self.assertTrue(bus.closed)


if __name__ == "__main__":
    unittest.main()
