#!/usr/bin/env python3
"""Expose busy-wait control and build without Pillow's private C headers.

The pinned binding uses Pillow's internal image layout for its optional fast
path. LumiGrid uses the public pixel API, so the build only needs that path.
Every source file must match the audited original or patched SHA256.
"""
from __future__ import annotations

import argparse
import hashlib
import os
from pathlib import Path
import sys
import tempfile


UPSTREAM_REVISION = "a8dd6854580b7e2b18d0f697cec94415dd8824cd"
PATCH_ID = "lumigrid-disable-busy-waiting-v1"


def patch_core(raw: bytes) -> bytes:
    start = raw.index(b"cdef extern from \"Python.h\":")
    end = raw.index(b"cdef class Canvas:", start)
    raw = raw[:start] + raw[end:]
    start = raw.index(b"        if unsafe:")
    end = raw.index(b"cdef class FrameCanvas", start)
    pixels = b"""        img_width, img_height = image.size
        pixels = image.load()
        for x in range(max(0, -offset_x), min(img_width, self.width - offset_x)):
            for y in range(max(0, -offset_y), min(img_height, self.height - offset_y)):
                (r, g, b) = pixels[x, y]
                self.SetPixel(x + offset_x, y + offset_y, r, g, b)

"""
    return raw[:start] + pixels + raw[end:]


PATCHES = (
    {
        "path": "bindings/python/rgbmatrix/core.pyx",
        "before_sha256": "0d915c089eb1ce75cc589a7c1635cf054f55d23aa82f45ef2b2593ce53c0f00a",
        "after_sha256": "beb34c83742b7fa24ea0f4116a12b2b5ede9ec72823321f962d1277e561f43de",
        "transform": patch_core,
        "before": b"    property inverse_colors:\n",
        "after": (
            b"    property disable_busy_waiting:\n"
            b"        def __get__(self): return self.__options.disable_busy_waiting\n"
            b"        def __set__(self, value): self.__options.disable_busy_waiting = value\n\n"
            b"    property inverse_colors:\n"
        ),
    },
    {
        "path": "CMakeLists.txt",
        "before_sha256": "f2c7e47273f1192c027c46e43af95b517eaf0a0507488be9996b29157d19aeda",
        "after_sha256": "34080ceb8fcd98addde7997ff290c8d4f8c93c75a43f7149ef7888e0dd7ac8d2",
        "before": b"        ${PYBINDING_SOURCE_DIR}/shims/pillow.c\n",
        "after": b"",
    },
    {
        "path": "bindings/python/rgbmatrix/cppinc.pxd",
        "before_sha256": "f866aa442d36bb350c0f6c5947f5537783b979f82b1cda0170627f97c031e22b",
        "after_sha256": "d7b4b9f9c13e57f76b18091a26307d639cedce1cb4f85066066176ea4fde6ae5",
        "before": b"        bool inverse_colors\n",
        "after": b"        bool inverse_colors\n        bool disable_busy_waiting\n",
    },
)


def patch_tree(source: Path) -> int:
    source = Path(source).absolute()
    pending: list[tuple[Path, bytes]] = []
    for change in PATCHES:
        path = source / change["path"]
        if any(item.is_symlink() for item in (path, *path.parents)):
            raise ValueError("Refusing a symlink in native source paths")
        raw = path.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        if digest == change["after_sha256"]:
            continue
        if digest != change["before_sha256"] or raw.count(change["before"]) != 1:
            raise ValueError(f"Native source differs from the pinned revision: {change['path']}")
        patched = raw.replace(change["before"], change["after"], 1)
        if transform := change.get("transform"):
            patched = transform(patched)
        if hashlib.sha256(patched).hexdigest() != change["after_sha256"]:
            raise ValueError("Internal native patch verification failed")
        pending.append((path, patched))
    for path, patched in pending:
        descriptor, temporary = tempfile.mkstemp(prefix=".lumigrid-native-", dir=path.parent)
        try:
            with os.fdopen(descriptor, "wb") as stream:
                os.fchmod(stream.fileno(), 0o644)
                stream.write(patched)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        finally:
            try:
                os.unlink(temporary)
            except FileNotFoundError:
                pass
    return len(pending)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="exact pinned rpi-rgb-led-matrix checkout")
    args = parser.parse_args(argv)
    try:
        changed = patch_tree(args.source)
    except (OSError, ValueError) as exc:
        print(f"Native binding patch failed: {exc}", file=sys.stderr)
        return 2
    print(f"Verified {PATCH_ID}; updated {changed} source file(s).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
