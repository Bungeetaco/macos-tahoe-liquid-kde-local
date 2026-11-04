"""Every QML type the bundled plasmoids instantiate must exist on the host.

Plasma 6.8 removed PlasmaCore.WindowThumbnail. One missing type makes the whole
file fail to compile, so the dock's task manager stopped loading and every pinned
launcher vanished, while the config still held all of them. Nothing failed at
build or install time: QML types resolve only when plasmashell loads the applet.
This checks each `Alias.Type {` instantiation against the exports of the module
installed on this machine, so a removal shows up here first.
"""

import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
PLASMOIDS = REPO / "src/offline/plasmoids"
QML_ROOT = Path("/usr/lib/qt6/qml")

IMPORT = re.compile(r"^\s*import\s+([A-Za-z][\w.]*)(?:\s+[\d.]+)?\s+as\s+(\w+)", re.M)


def _module_dir(module):
    return QML_ROOT / module.replace(".", "/")


def _exports(module, seen=None):
    """Type names a module exports, following its qmldir re-imports."""
    seen = set() if seen is None else seen
    if module in seen:
        return set()
    seen.add(module)
    directory = _module_dir(module)
    names = set()
    qmldir = directory / "qmldir"
    if qmldir.is_file():
        for line in qmldir.read_text(encoding="utf-8").splitlines():
            parts = line.split()
            if len(parts) >= 3 and parts[0][:1].isupper() and parts[-1].endswith(".qml"):
                names.add(parts[0])
            else:
                # "import X", plus QtQuick.Controls' style re-exports
                # ("default import X auto", "optional import X auto").
                while parts and parts[0] in ("default", "optional"):
                    parts = parts[1:]
                if len(parts) >= 2 and parts[0] == "import":
                    names |= _exports(parts[1], seen)
    pattern = re.compile(r'"%s/([A-Z]\w*)' % re.escape(module))
    for types in directory.glob("*.qmltypes"):
        names |= set(pattern.findall(types.read_text(encoding="utf-8", errors="replace")))
    return names


def _repo_modules():
    """Exports of the QML modules this repo builds itself, read from source.

    The installed copy of such a module is whatever the last install left, so
    a type added since then is missing there until the next install; the
    repo's own qt_add_qml_module is the truth for these.
    """
    modules = {}
    for cmake in (REPO / "src").rglob("CMakeLists.txt"):
        text = cmake.read_text(encoding="utf-8", errors="replace")
        for block in re.findall(r"qt_add_qml_module\((.*?)\)", text, re.S):
            uri = re.search(r"\bURI\s+([\w.]+)", block)
            if not uri:
                continue
            names = set()
            files = re.search(r"\bQML_FILES\s+(.*?)(?=\n\s*[A-Z_]{4,}\s|\Z)", block, re.S)
            for name in (files.group(1).split() if files else []):
                names.add(Path(name).stem)
            sources = re.search(r"\bSOURCES\s+(.*?)(?=\n\s*[A-Z_]{4,}\s|\Z)", block, re.S)
            for header in (sources.group(1).split() if sources else []):
                path = cmake.parent / header
                if path.suffix == ".h" and path.is_file():
                    code = path.read_text(encoding="utf-8", errors="replace")
                    names |= set(re.findall(r"QML_NAMED_ELEMENT\((\w+)\)", code))
                    for cls, body in re.findall(r"class\s+(\w+)[^{;]*\{(.*?)\n\};", code, re.S):
                        if re.search(r"\bQML_ELEMENT\b", body):
                            names.add(cls)
            modules[uri.group(1)] = names
    return modules


def test_repo_module_exports_are_read_from_source():
    exports = _repo_modules().get("org.kde.mac.tahoe.launcher")
    assert exports is not None, "the launcher module's qt_add_qml_module was not found"
    assert {"DockIcon", "DockCell", "DockMetrics", "IconThemeWatcher", "LauncherSearchPopup"} <= exports


def test_instantiated_types_exist_in_host_modules():
    if not QML_ROOT.is_dir():
        pytest.skip("no Qt 6 QML modules on this host")
    cache, missing, checked = dict(_repo_modules()), [], 0
    for qml in sorted(PLASMOIDS.rglob("*.qml")):
        text = qml.read_text(encoding="utf-8", errors="replace")
        for module, alias in IMPORT.findall(text):
            if module not in cache and not _module_dir(module).is_dir():
                continue  # not installed here; nothing to compare against
            if module not in cache:
                cache[module] = _exports(module)
            for name in sorted(set(re.findall(r"\b%s\.([A-Z]\w*)\s*\{" % alias, text))):
                checked += 1
                if name not in cache[module]:
                    missing.append(f"{qml.relative_to(PLASMOIDS)}: {alias}.{name} ({module})")
    assert checked, "no aliased instantiations found; the scan is not looking at anything"
    assert not missing, "types the installed Plasma/Qt no longer provide:\n" + "\n".join(missing)
