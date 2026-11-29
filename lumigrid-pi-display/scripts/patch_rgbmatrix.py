#!/usr/bin/env python3
"""Expose the existing C++ busy-wait option in the exact pinned Python binding.

Run against a checkout of a8dd6854580b7e2b18d0f697cec94415dd8824cd before
building rgbmatrix. This adds one declared bool and one Python property. Every
input file must match its audited original or exact patched SHA256; unrelated
changes are refused before writing either file. Re-running is idempotent.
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
PATCHES = (
    {
        "path": "bindings/python/rgbmatrix/core.pyx",
        "before_sha256": "0d915c089eb1ce75cc589a7c1635cf054f55d23aa82f45ef2b2593ce53c0f00a",
        "after_sha256": "f8bd869ffb9fd84e5e54ace92ae5b6267a521b452e6a2412d9512263ff071bf6",
        "before": b"    property inverse_colors:\n",
        "after": (
            b"    property disable_busy_waiting:\n"
            b"        def __get__(self): return self.__options.disable_busy_waiting\n"
            b"        def __set__(self, value): self.__options.disable_busy_waiting = value\n\n"
            b"    property inverse_colors:\n"
        ),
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
