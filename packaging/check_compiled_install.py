#!/usr/bin/env python3
"""Is the polartx this interpreter imports the COMPILED one, all of it?

Run after installing a wheel from ``android_wheel.py``.  The suite passing
against such a wheel proves the compile set only if the suite really ran on
it, and two things can quietly make that false: the source tree being on the
path (pytest then tests the .py it was meant to do without), and a module of
the set resolving to source because its .py survived beside the .so.  Neither
changes a line of the test output.

For every module of ``packaging/android_compile_set.txt`` this checks that
the import system resolves it to a native extension outside the repository,
with no .py or .pyc beside it.  Exit status 1 names each module that is not.
"""
from __future__ import annotations

import importlib.machinery
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TREE = ROOT / "src" / "polartx"
SET_FILE = ROOT / "packaging" / "android_compile_set.txt"


def compile_entries(path: Path = SET_FILE) -> list[str]:
    """The entries of the compile set file, comments and blanks dropped."""
    lines = (ln.strip() for ln in path.read_text(encoding="utf-8").splitlines())
    return [ln for ln in lines if ln and not ln.startswith("#")]


def selected_sources() -> list[Path]:
    """Every .py the set compiles -- by the builder's own rule, not a copy
    of it, so "what this checks" and "what gets built" cannot part ways."""
    sys.path.insert(0, str(ROOT / "packaging"))
    try:
        from android_wheel import select_sources
    finally:
        sys.path.pop(0)
    return select_sources(TREE, compile_entries())


def selected_modules() -> list[str]:
    """The same, as the dotted names the import system knows them by."""
    names = []
    for py in selected_sources():
        parts = py.relative_to(TREE).with_suffix("").parts
        if parts[-1] == "__init__":
            parts = parts[:-1]
        names.append(".".join(("polartx", *parts)))
    return names


def main() -> int:
    native = tuple(importlib.machinery.EXTENSION_SUFFIXES)
    bad = []
    names = selected_modules()
    for name in names:
        spec = importlib.util.find_spec(name)
        origin = Path(spec.origin) if spec and spec.origin else None
        if origin is None or not origin.name.endswith(native):
            bad.append(f"{name}: resolves to {origin}, not a native module")
        elif ROOT in origin.parents:
            bad.append(f"{name}: resolves inside the repository ({origin})")
        else:
            stem = origin.name.split(".")[0]
            strays = [p.name for p in origin.parent.glob(f"{stem}.py*")]
            if strays:
                bad.append(f"{name}: {strays[0]} sits beside the .so")
    for line in bad:
        print("FAIL", line)
    print(f"{len(names) - len(bad)} of {len(names)} modules of the compile "
          "set import as native code with no source beside them")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
