"""Panel choices audited against the exact installed native driver revision.

This is a catalog, not hardware detection. Selecting a named scan mapper still
requires the physical panel's wiring and scan pattern to match that mapper.
The module deliberately has no top-level config import, so config validators
can share its static hardware facts without an import cycle.
"""
from __future__ import annotations

from copy import deepcopy


DRIVER_REVISION = "a8dd6854580b7e2b18d0f697cec94415dd8824cd"
DRIVER_SOURCE = f"https://github.com/hzeller/rpi-rgb-led-matrix/tree/{DRIVER_REVISION}"
BINDING_PATCH = "lumigrid-disable-busy-waiting-v1"


HARDWARE_MAPPINGS = (
    {
        "value": "regular", "label": "Regular / compatible RGB matrix adapter",
        "max_parallel": 3, "available": True, "address_lines": "ABCDE",
        "i2c_bus1_conflict_at_parallel": 3,
        "description": "Standard upstream 40-pin wiring. The third chain uses GPIO2/3 (I²C1) and GPIO14 (UART TX); address E uses GPIO15 when needed.",
    },
    {
        "value": "adafruit-hat", "label": "Adafruit RGB Matrix HAT",
        "max_parallel": 1, "available": True, "address_lines": "ABCDE",
        "i2c_bus1_conflict_at_parallel": None,
        "description": "Unmodified HAT wiring, one chain. Panels needing E require the documented GPIO24/E connection.",
    },
    {
        "value": "adafruit-hat-pwm", "label": "Adafruit HAT with PWM modification",
        "max_parallel": 1, "available": True, "address_lines": "ABCDE",
        "i2c_bus1_conflict_at_parallel": None,
        "description": "Requires the physical PWM modification: output-enable on GPIO18 instead of GPIO4. One chain; E is GPIO24.",
    },
    {
        "value": "regular-pi1", "label": "Regular Pi 1 compatibility wiring",
        "max_parallel": 1, "available": True, "address_lines": "ABCDE",
        "i2c_bus1_conflict_at_parallel": None,
        "description": "Legacy single-chain wiring; drives both GPIO21 and GPIO27 for G1. Select only when the actual wiring matches.",
    },
    {
        "value": "classic", "label": "Classic legacy wiring",
        "max_parallel": 3, "available": True, "address_lines": "ABCD",
        "i2c_bus1_conflict_at_parallel": 3,
        "description": "Old wiring, no E address pin. Third chain uses GPIO2/3 and UART GPIO14/15. Not interchangeable with regular wiring.",
    },
    {
        "value": "classic-pi1", "label": "Classic Pi 1 compatibility wiring",
        "max_parallel": 1, "available": True, "address_lines": "ABCD",
        "i2c_bus1_conflict_at_parallel": 1,
        "i2c_bus0_conflict_at_parallel": 1,
        "description": "Legacy single-chain wiring using GPIO0/2 for OE and GPIO1/3 for clock. Conflicts with I²C0/1; no E address pin.",
    },
    {
        "value": "compute-module", "label": "Compute Module wide GPIO build",
        "max_parallel": 6, "available": False, "address_lines": "ABCDE",
        "i2c_bus1_conflict_at_parallel": 1,
        "description": "Requires ENABLE_WIDE_GPIO_COMPUTE_MODULE and a suitable Compute Module carrier. It is not compiled into LumiGrid's Pi 4 driver build.",
    },
)

MAPPING_PARALLEL_LIMITS = {
    item["value"]: item["max_parallel"] for item in HARDWARE_MAPPINGS if item["available"]
}


# Registration order in lib/multiplex-mappers.cc is the numeric API. Index 19
# has a nonstandard EditColsRows override; its logical height is doubled by the
# inherited GetSizeMapping implementation in this exact revision.
_MULTIPLEX_NAMES = (
    "Direct / normal", "Stripe", "Checkered", "Spiral", "ZStripe",
    "ZnMirrorZStripe", "coreman", "Kaler2Scan", "ZStripeUneven",
    "P10-128x4-Z", "QiangLiQ8", "InversedZStripe", "P10Outdoor1R1G1-1",
    "P10Outdoor1R1G1-2", "P10Outdoor1R1G1-3", "P10CoremanMapper",
    "P8Outdoor1R1G1", "FlippedStripe", "P10Outdoor32x16HalfScan",
    "P10Outdoor32x16QuarterScanMapper", "P3Outdoor64x64MultiplexMapper",
    "DoubleZ", "P4Outdoor80x40Mapper", "ZnMirrorZStripe40x20",
    "P10Outdoor1R1G1-2-40x20",
)
_MULTIPLEX_NOTES = {
    0: "Normal panel addressing; no internal multiplex remapping.",
    6: "The pinned implementation requires 32 physical rows; other heights leave an output coordinate unset.",
    7: "Panel-specific Kaler two-scan wiring; upstream maps a typical 32×16 panel to 128×4 internally.",
    9: "Panel-specific 32×16 P10 wiring; 16 physical rows are required. Upstream recommends direct row select (type 2).",
    10: "Panel-specific QiangLi wiring with five-row tiles; match the physical scan pattern.",
    12: "P10 outdoor 1R1G1B wiring, variant 1, four-row tiles.",
    13: "P10 outdoor 1R1G1B wiring, variant 2, four-row tiles.",
    14: "P10 outdoor 1R1G1B wiring, variant 3, four-row tiles.",
    16: "P8 outdoor 40×20 wiring with five-row tiles.",
    18: "P10 outdoor 32×16 half-scan wiring.",
    19: "Pinned quarter-scan implementation uses twice the usual logical height. Review the validated dimensions before applying.",
    20: "P3 outdoor 64×64 multiplex wiring.",
    22: "P4 outdoor 80×40 wiring with ten-row tiles.",
    23: "40×20 P10 outdoor ZnMirrorZStripe wiring with five-row tiles.",
    24: "40×20 P10 outdoor variant-2 wiring with five-row tiles.",
}
MULTIPLEXERS = tuple({
    "value": index,
    "label": f"{index} · {name}",
    "name": name,
    "stretch_factor": 1 if index == 0 else 4 if index in (7, 9, 15, 18, 19) else 2,
    "row_divisor": 1 if index == 0 else 4 if index in (7, 9, 15, 18) else 2,
    "logical_height_factor": 2 if index == 19 else 1,
    "description": _MULTIPLEX_NOTES.get(index, "Use only when this mapping matches the panel's internal scan wiring."),
} for index, name in enumerate(_MULTIPLEX_NAMES))


ROW_ADDRESS_TYPES = (
    {"value": 0, "label": "0 · Direct binary ABCDE", "description": "Normal binary row addressing; uses only the address pins required by the effective scan height."},
    {"value": 1, "label": "1 · AB shift register", "description": "A is clock, B is data; for supported panels with AB-only row addressing."},
    {"value": 2, "label": "2 · Direct ABCD row select", "description": "One active-low line selects each of four rows; panel-specific 1:4 addressing."},
    {"value": 3, "label": "3 · ABC shift register", "description": "Shift-register addressing using A for clock and C for data."},
    {"value": 4, "label": "4 · SM5266 ABC shift + DE direct", "description": "ABC shifts eight-row groups; D and E select the group when needed."},
    {"value": 5, "label": "5 · B707 ABC shift register", "description": "Alternate ABC shift-register method; can reduce the required GPIO slowdown on compatible panels."},
)

PIXEL_MAPPERS = (
    {
        "name": "Rotate", "label": "Rotate the display", "parameters": "0, 90, 180 or 270",
        "example": "Rotate:90", "description": "Rotates the logical image; 90° and 270° exchange width and height.",
    },
    {
        "name": "Mirror", "label": "Mirror the display", "parameters": "H or V; default H",
        "example": "Mirror:H", "description": "Mirrors horizontally or vertically without changing dimensions.",
    },
    {
        "name": "U-mapper", "label": "Fold each chain into two rows", "parameters": "None",
        "example": "U-mapper", "description": "Requires an even chain length of at least two. Each parallel chain folds separately; compatible widths halve and height doubles.",
    },
    {
        "name": "V-mapper", "label": "Arrange chains vertically", "parameters": "Empty or Z",
        "example": "V-mapper:Z", "description": "Turns panel chains into columns. Z flips alternating panels for serpentine cabling; input divides into the original chain/parallel panel grid.",
    },
    {
        "name": "StackToRow", "label": "Arrange parallel bands horizontally", "parameters": "Empty, Z, F or ZF",
        "example": "StackToRow:Z", "description": "Places parallel bands side by side. Z flips alternating bands; F flips bands in the right half.",
    },
    {
        "name": "Remap", "label": "Place individual physical panels", "parameters": "WIDTH,HEIGHT|X,Yorientation|…; orientation n/e/s/w/x",
        "example": "Remap:64,128|0,0n|0,64n",
        "description": "One entry per physical panel, by parallel chain then outward from the Pi. n/e/s/w set orientation; x discards a panel. A pipeline may contain Remap only once in the pinned driver.",
    },
)


NATIVE_OPTION_PROPERTIES = (
    "hardware_mapping", "rows", "cols", "chain_length", "parallel", "pwm_bits",
    "pwm_lsb_nanoseconds", "brightness", "scan_mode", "multiplexing",
    "row_address_type", "disable_hardware_pulsing", "show_refresh_rate",
    "inverse_colors", "led_rgb_sequence", "pixel_mapper_config", "panel_type",
    "pwm_dither_bits", "limit_refresh_rate_hz", "gpio_slowdown", "rp1_pio",
    "daemon", "drop_privileges", "drop_priv_user", "drop_priv_group",
)


def panel_options() -> dict:
    """Return a fresh JSON-serializable catalog, including authoritative limits."""
    from .config import PanelConfig

    schema = PanelConfig.model_json_schema()
    bounds = {}
    for name, definition in schema.get("properties", {}).items():
        limits = {}
        for source, target in (
            ("minimum", "min"), ("maximum", "max"), ("multipleOf", "step"),
            ("minLength", "min_length"), ("maxLength", "max_length"),
        ):
            if source in definition:
                limits[target] = definition[source]
        if limits:
            if definition.get("type") == "integer":
                limits.setdefault("step", 1)
            bounds[name] = limits
    result = {
        "schema_version": 1,
        "driver": {
            "name": "hzeller/rpi-rgb-led-matrix",
            "revision": DRIVER_REVISION,
            "source_url": DRIVER_SOURCE,
            "target": "Raspberry Pi 4 / 40-pin GPIO",
            "binding_patch": BINDING_PATCH,
            "native_option_properties": list(NATIVE_OPTION_PROPERTIES),
            "added_option_properties": ["disable_busy_waiting"],
            "matrix_properties": ["luminanceCorrect"],
        },
        "choices": {
            "mapping": HARDWARE_MAPPINGS,
            "multiplexing": MULTIPLEXERS,
            "row_address_type": ROW_ADDRESS_TYPES,
            "scan_mode": (
                {"value": 0, "label": "Progressive"},
                {"value": 1, "label": "Interlaced"},
            ),
            "panel_type": (
                {"value": "", "label": "Standard / no special initialization"},
                {"value": "FM6126A", "label": "FM6126A initialization"},
                {"value": "FM6127", "label": "FM6127 initialization"},
            ),
            "rgb_sequence": tuple({"value": value, "label": value} for value in ("RGB", "RBG", "GRB", "GBR", "BRG", "BGR")),
        },
        "pixel_mappers": PIXEL_MAPPERS,
        "bounds": bounds,
        "defaults": PanelConfig().model_dump(mode="json"),
        "field_notes": {
            "cols": "Physical pixels across one panel, before any arrangement mapper.",
            "rows": "Physical pixels down one panel; even values from 8 through 64 include 20- and 40-row modules.",
            "chain_length": "Number of physical panels wired in series on each output.",
            "parallel": "Number of parallel outputs used; limited by the selected GPIO mapping.",
            "multiplexing": "Internal panel scan wiring, independent of the wall arrangement.",
            "pixel_mapper": "Semicolon-separated mapper pipeline, applied in order. Validate the complete pipeline to obtain its dimensions.",
            "gpio_slowdown": "GPIO timing delay. Increasing it may improve signal integrity and reduce refresh rate.",
            "pwm_bits": "Colour depth; lower values can raise panel refresh rate.",
            "pwm_lsb_nanoseconds": "Base PWM timing; longer values can improve ghosting at the cost of refresh rate.",
            "pwm_dither_bits": "Time-dither the lowest zero, one or two colour bits.",
            "limit_refresh_rate_hz": "Native panel refresh cap in Hz; zero is unlimited. This is separate from the application's animation FPS.",
            "disable_busy_waiting": "Sleep instead of busy waiting when a refresh cap is set; reduces CPU use with less precise timing.",
            "luminance_correction": "Apply the native CIE1931 perceptual brightness correction to pixel colours.",
            "disable_hardware_pulsing": "Use software output-enable pulsing for diagnostics or hardware compatibility.",
            "show_refresh_rate": "Write the native refresh measurement to the service journal.",
            "confirmed": "Confirm that the actual adapter, wiring, panel dimensions and scan settings have been checked before enabling GPIO output.",
        },
        "locked_options": [
            {"name": "daemon", "value": 0, "reason": "systemd owns the process lifecycle; the driver must not fork."},
            {"name": "drop_privileges", "value": True, "reason": "GPIO initialization must drop to the unprivileged service account before HTTP starts."},
            {"name": "drop_priv_user", "value": "LUMIGRID_DROP_USER", "reason": "Deployment selects the non-root service identity."},
            {"name": "drop_priv_group", "value": "service account primary group", "reason": "Derived from the same account; supplementary groups are initialized explicitly."},
            {"name": "do_gpio_init", "value": True, "reason": "Native HUB75 output initializes GPIO; simulator output uses a separate driver."},
            {"name": "brightness", "value": "display.brightness", "reason": "Controlled by the display settings and night schedule. Zero is implemented by submitting a black frame."},
        ],
        "unavailable_options": [
            {"name": "rp1_pio", "value": 0, "reason": "Pi 5 RP1 backend selection is not an option for this Pi 4 deployment target."},
            {"name": "compute-module", "reason": "Wide-GPIO Compute Module mapping is not compiled into this build."},
            {"name": "gpio_slowdown=-1", "reason": "The pinned Python binding uses an unsigned byte; the C++ barrier-delay special value cannot be passed through this binding."},
        ],
        "sources": [
            f"{DRIVER_SOURCE.replace('/tree/', '/blob/')}/{path}" for path in (
                "bindings/python/rgbmatrix/core.pyx", "bindings/python/rgbmatrix/cppinc.pxd",
                "lib/hardware-mapping.c", "lib/multiplex-mappers.cc", "lib/pixel-mapper.cc",
                "lib/options-initialize.cc", "lib/framebuffer.cc", "include/led-matrix.h",
            )
        ],
    }
    # Tuple choices are converted to ordinary lists for a predictable API shape.
    result["choices"] = {name: list(values) for name, values in result["choices"].items()}
    result["pixel_mappers"] = list(result["pixel_mappers"])
    return deepcopy(result)
