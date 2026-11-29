"""Render clock, temperature and a panel test to HUB75 and to the web preview."""

import argparse
import base64
import io
import math
import os
import signal
from threading import Event
from time import monotonic

from PIL import Image, ImageColor, ImageDraw, ImageFont

from common import CONTROL_DIR, RENDER_DIR, Settings, load_settings, read_json, write_json
from sensor import Sensor


PANEL_SIZE = 64
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


class Rotation:
    def __init__(self):
        self.started_at = 0
        self.durations = None

    def scene(self, now, settings, has_temperature, testing):
        durations = (settings.clock_seconds, settings.temperature_seconds)
        if testing or not has_temperature or self.durations != durations:
            self.started_at = now
            self.durations = durations if has_temperature and not testing else None
        if testing:
            return "test"
        position = (now - self.started_at) % sum(durations)
        return "temperature" if has_temperature and position >= durations[0] else "clock"


def make_frame(size, text, color, test=False):
    frame = Image.new("RGB", size)
    draw = ImageDraw.Draw(frame)
    width, height = size
    if test:
        for row in range(height // PANEL_SIZE):
            for column in range(width // PANEL_SIZE):
                x, y = column * PANEL_SIZE, row * PANEL_SIZE
                draw.rectangle((x, y, x + 63, y + 63), outline="#666666")
                draw.rectangle((x + 1, y + 1, x + 8, y + 8), fill="white")
                for offset, primary in enumerate(("red", "lime", "blue")):
                    left = x + 7 + 18 * offset
                    draw.rectangle((left, y + 43, left + 12, y + 52), fill=primary)
                draw.text((x + 32, y + 25), f"{row + 1}:{column + 1}",
                          anchor="mm", fill="white", font=ImageFont.load_default())
        return frame
    font_size = int(height * 0.82)
    while True:
        font = ImageFont.truetype(FONT, font_size)
        left, top, right, bottom = draw.textbbox((0, 0), text, font=font)
        if right - left <= width * 0.94 and bottom - top <= height * 0.86:
            break
        font_size -= 1
    origin = ((width - right + left) // 2 - left, (height - bottom + top) // 2 - top)
    draw.text(origin, text, font=font, fill=ImageColor.getrgb(color))
    return frame


class Matrix:
    def __init__(self, args):
        from rgbmatrix import RGBMatrix, RGBMatrixOptions

        options = RGBMatrixOptions()
        options.rows = options.cols = PANEL_SIZE
        options.chain_length = args.chain
        options.parallel = args.parallel
        options.hardware_mapping = "regular"
        options.gpio_slowdown = args.slowdown
        options.pwm_bits = args.pwm_bits
        options.show_refresh_rate = args.show_refresh
        options.brightness = 1
        options.drop_priv_user = args.drop_user
        options.drop_priv_group = args.drop_group
        self.matrix = RGBMatrix(options=options)
        if os.geteuid() == 0:
            raise RuntimeError("RGB matrix did not drop root privileges.")
        self.canvas = self.matrix.CreateFrameCanvas()

    def show(self, frame, brightness):
        self.canvas.brightness = brightness
        self.canvas.SetImage(frame, unsafe=False)
        self.canvas = self.matrix.SwapOnVSync(self.canvas)

    def clear(self):
        self.canvas.Clear()
        self.canvas = self.matrix.SwapOnVSync(self.canvas)


def test_active(now):
    try:
        deadline = read_json(CONTROL_DIR / "test.json", 0)
        return type(deadline) in (int, float) and 0 < deadline - now <= 30
    except (OSError, ValueError):
        return False


def get_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--simulate", action="store_true")
    parser.add_argument("--demo-temperature", type=float, default=18.4)
    parser.add_argument("--chain", type=int, choices=range(1, 8), default=7)
    parser.add_argument("--parallel", type=int, choices=(1, 2), default=2)
    parser.add_argument("--slowdown", type=int, choices=range(0, 6), default=2)
    parser.add_argument("--pwm-bits", type=int, choices=range(1, 12), default=7)
    parser.add_argument("--show-refresh", action="store_true")
    parser.add_argument("--i2c-bus", type=int, default=1)
    parser.add_argument("--drop-user", default="lumigrid-render")
    parser.add_argument("--drop-group", default="lumigrid-display")
    args = parser.parse_args()
    if not math.isfinite(args.demo_temperature) or not -46.85 <= args.demo_temperature <= 128.87:
        parser.error("Demo temperature is outside the SHT2x conversion range.")
    return args


def run(args):
    stop = Event()
    for signum in (signal.SIGINT, signal.SIGTERM):
        signal.signal(signum, lambda *_: stop.set())
    size = (PANEL_SIZE * args.chain, PANEL_SIZE * args.parallel)
    matrix = None if args.simulate else Matrix(args)
    sensor = Sensor(args.i2c_bus, stop, args.demo_temperature if args.simulate else None)
    sensor.thread.start()
    rotation = Rotation()
    settings = Settings()
    settings_error = None
    last_frame = None
    png = ""
    out = RENDER_DIR / "display.json"
    try:
        while not stop.is_set():
            tick = monotonic()
            try:
                settings = load_settings()
                settings_error = None
            except (OSError, ValueError) as error:
                settings_error = str(error)
            local_time = settings.local_time()
            reading = sensor.current(tick)
            mode = rotation.scene(tick, settings, reading.temperature is not None, test_active(tick))
            brightness = settings.effective_brightness(local_time)
            color = settings.clock_color
            value = local_time.strftime("%H:%M")
            if mode == "temperature":
                value = f"{reading.temperature:.1f}°C"
                color = settings.temperature_color
            if mode == "test":
                value = "Panel test"
                brightness = min(brightness, 20)
            frame_key = (mode, value, color, brightness)
            if frame_key != last_frame:
                frame = make_frame(size, value, color, mode == "test")
                if matrix:
                    matrix.show(frame, brightness)
                preview = io.BytesIO()
                frame.save(preview, format="PNG")
                png = base64.b64encode(preview.getvalue()).decode("ascii")
                last_frame = frame_key
            write_json(out, {
                "updated": monotonic(),
                "mode": mode,
                "text": value,
                "brightness": brightness,
                "size": size,
                "temperature_c": reading.temperature,
                "sensor_error": reading.error,
                "settings_error": settings_error,
                "simulated": args.simulate,
                "preview": png,
            })
            stop.wait(0.5)
    finally:
        out.unlink(missing_ok=True)
        if matrix:
            matrix.clear()


if __name__ == "__main__":
    run(get_args())
