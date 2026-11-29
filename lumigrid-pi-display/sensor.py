"""SHT2x no-hold temperature reading. The probe is polled outside rendering."""

from dataclasses import dataclass
from threading import Event, Thread
from time import monotonic, sleep


ADDRESS = 0x40
MEASURE_TEMPERATURE = 0xF3
POLL_SECONDS = 2
STALE_SECONDS = 10


def decode_temperature(reply):
    if len(reply) != 3:
        raise ValueError("Incomplete SHT2x response.")
    crc = 0
    for byte in reply[:2]:
        crc ^= byte
        for _ in range(8):
            crc = ((crc << 1) ^ (0x131 if crc & 0x80 else 0)) & 0xFF
    if crc != reply[2] or reply[1] & 0x02:
        raise ValueError("Invalid SHT2x temperature response.")
    raw = ((reply[0] << 8) | reply[1]) & 0xFFFC
    return -46.85 + 175.72 * raw / 65536


def read_temperature(bus_number):
    from smbus2 import SMBus, i2c_msg

    with SMBus(bus_number) as bus:
        bus.i2c_rdwr(i2c_msg.write(ADDRESS, [MEASURE_TEMPERATURE]))
        sleep(0.09)
        reply = i2c_msg.read(ADDRESS, 3)
        bus.i2c_rdwr(reply)
        return decode_temperature(list(reply))


@dataclass(frozen=True)
class Reading:
    temperature: float | None = None
    sampled_at: float = 0
    error: str | None = None


class Sensor:
    def __init__(self, bus_number, stop: Event, simulated_temperature):
        self.sample = Reading()
        self.thread = Thread(
            target=self._poll, args=(bus_number, stop, simulated_temperature), daemon=True
        )

    def _poll(self, bus_number, stop, simulated_temperature):
        while not stop.is_set():
            try:
                value = simulated_temperature
                if value is None:
                    value = read_temperature(bus_number)
                self.sample = Reading(value, monotonic())
            except (ImportError, OSError, ValueError) as error:
                self.sample = Reading(error=str(error))
            stop.wait(POLL_SECONDS)

    def current(self, now):
        sample = self.sample
        if sample.temperature is not None and now - sample.sampled_at <= STALE_SECONDS:
            return sample
        return Reading(error=sample.error or "Waiting for a fresh temperature reading.")
