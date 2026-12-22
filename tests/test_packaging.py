"""Packaging claims, checked against the package.

Two facts get stated twice in this repo and can therefore disagree: the
version (pyproject.toml and polartx.__version__) and the promise that the
inline annotations ship (the py.typed marker plus the package-data entry that
actually puts it in the wheel -- either half alone is a silent no-op).

pyproject.toml is parsed with a regex rather than tomllib because tomllib
arrives in 3.11 and this package declares 3.10, which the test-floor CI job
really runs.
"""
from __future__ import annotations

import re
from pathlib import Path

import polartx

ROOT = Path(__file__).resolve().parent.parent
PYPROJECT = (ROOT / "pyproject.toml").read_text(encoding="utf-8")


def test_version_is_declared_once_in_effect():
    """__version__ and the built distribution's version are the same string."""
    m = re.search(r'^version = "([^"]+)"', PYPROJECT, re.M)
    assert m, "pyproject.toml no longer declares a literal version"
    assert polartx.__version__ == m.group(1), (
        f"polartx.__version__ is {polartx.__version__!r} but pyproject.toml "
        f"says {m.group(1)!r}; a release would ship the second one under the "
        "name of the first.")


def test_inline_annotations_are_actually_shipped():
    """PEP 561 needs BOTH the marker file and a package-data entry.

    Dropping either one leaves a package whose annotations are invisible to
    a consumer's type checker, with nothing failing to say so.
    """
    assert (ROOT / "src" / "polartx" / "py.typed").is_file(), (
        "src/polartx/py.typed is missing: without the marker, a consumer's "
        "type checker ignores the annotations CI checks.")
    pkg_data = re.search(r"\[tool\.setuptools\.package-data\](.*?)(\n\[|\Z)",
                         PYPROJECT, re.S)
    assert pkg_data and "py.typed" in pkg_data.group(1), (
        "py.typed exists but no [tool.setuptools.package-data] entry ships "
        "it, so it is absent from the wheel.")


# ------------------------------------------------- the Android compile set
#
# The compiled APK ships part of the package as native code with the .py
# deleted.  WHICH part is packaging/android_compile_set.txt; that the suite
# passes without those .py is what ci.yml's compiled-wheel job measures.
# What neither of them can see is a module nobody decided about: a new file
# is simply absent from the set, ships as bytecode, and every check stays
# green.  Five modelling modules got there that way.

#: Outside vendor/ and deliberately NOT compiled -- each with the reason,
#: because "it was never added" and "it was left out" look the same in a
#: list.  The criterion is the one docs/android.md states: compiling buys
#: nothing where the content is public anyway or never reaches a phone.
NOT_COMPILED = {
    "__init__.py": "the package's public surface: names and re-exports",
    "appbridge.py": "its whole method table is plain text in webui/www/app.js",
    "guispec.py": "the front-end contract: every knob, range and metric "
                  "meaning in it is sent to the page and shown there",
    "webhost.py": "the desktop/browser host; the phone never imports it",
}


def _compile_set():
    import sys
    sys.path.insert(0, str(ROOT / "packaging"))
    try:
        import check_compiled_install as c
    finally:
        sys.path.pop(0)
    tree = ROOT / "src" / "polartx"
    selected = {p.relative_to(tree).as_posix() for p in c.selected_sources()}
    everything = {p.relative_to(tree).as_posix() for p in tree.rglob("*.py")}
    return selected, everything


def test_every_module_has_a_compile_decision():
    selected, everything = _compile_set()
    vendored = {m for m in everything if m.startswith("vendor/")}
    undecided = everything - selected - vendored - set(NOT_COMPILED)
    assert not undecided, (
        f"{sorted(undecided)} would ship in the compiled APK as readable "
        "bytecode by default.  Add each to packaging/android_compile_set.txt "
        "(the compiled-wheel CI job then proves the suite passes without its "
        ".py), or to NOT_COMPILED here with the reason it is left readable.")
    assert not selected & vendored, (
        "vendor/ is an auditable adapted copy and not polartx's own code; "
        f"it stays source: {sorted(selected & vendored)}")
    assert not selected & set(NOT_COMPILED), sorted(selected & set(NOT_COMPILED))
    stale = set(NOT_COMPILED) - everything
    assert not stale, f"NOT_COMPILED names files that are gone: {sorted(stale)}"


def test_nothing_restates_the_compile_set():
    """A list typed into a workflow or a how-to is a second copy, and the
    set the compiled-wheel job proves must be the one the APK is built
    from.  (docs/android.md carried a third copy of the old list in its
    build instructions; it was found while removing the second.)"""
    for path in (".github/workflows/android.yml", ".github/workflows/ci.yml",
                 "docs/android.md"):
        text = (ROOT / path).read_text(encoding="utf-8")
        builds = re.findall(r"android_wheel\.py.*?--compile\s+(\S+)", text, re.S)
        assert builds, f"{path} no longer builds a compiled wheel"
        for arg in builds:
            assert "android_compile_set.txt" in text and arg.startswith('"$('), (
                f"{path} passes --compile {arg}: a literal list, not "
                "packaging/android_compile_set.txt")


def test_docs_state_the_compile_set_that_exists():
    """README and docs/android.md say how much of the package the compiled
    APK turns into native code.  That number sat at 42 / 101 for four
    months while the tree went to 117 modules."""
    selected, everything = _compile_set()
    want = (str(len(selected)), str(len(everything)))
    for doc, pattern in (
            ("docs/android.md", r"\*\*(\d+) / (\d+) 个模块编译\*\*"),
            ("README.md", r"编译版（(\d+) / (\d+) 个模块）")):
        found = re.findall(pattern, (ROOT / doc).read_text(encoding="utf-8"))
        assert found == [want], (
            f"{doc} states {found}, the compile set is {want[0]} of "
            f"{want[1]} modules")
