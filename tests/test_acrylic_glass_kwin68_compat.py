"""KWin 6.8 compatibility for the Acrylic Glass effect.

KWin 6.8 (from 6.7.80) removed snapToPixelGrid()/snapToPixelGridF() from
core/pixelgrid.h and made Effect::drawWindow() return a [[nodiscard]] bool.
Either change alone stops the effect compiling, which is how a KWin update
broke every reinstall. The static guards keep the port in place across
upstream merges; the native build proves it against the host's KWin.
"""

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
ROOT = REPO / "src/offline/kwin-effects/acrylic-glass"


def _read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


def test_cmake_derives_the_68_flag_for_both_backends():
    top = _read("CMakeLists.txt")
    assert "set(GLASS_KWIN_68_WAYLAND ON)" in top
    assert "set(GLASS_KWIN_68_X11 ON)" in top
    # 6.7.80 is the 6.8 development floor, not 6.8: dev snapshots already
    # carry the new API.
    assert top.count("VERSION_GREATER_EQUAL 6.7.80") == 2

    src = _read("src/CMakeLists.txt")
    assert "target_compile_definitions(liquidglass PRIVATE GLASS_KWIN_68)" in src
    assert "target_compile_definitions(liquidglass_x11 PRIVATE GLASS_KWIN_68)" in src


def test_compat_header_reprovides_the_removed_pixel_grid_helpers():
    header = _read("src/kwin_version_compat.h")
    gated = header.split("#ifdef GLASS_KWIN_68\n#include <QPointF>", 1)
    assert len(gated) == 2, "the 6.8 helpers must sit behind GLASS_KWIN_68"
    body = gated[1]
    for signature in (
        "inline QPoint snapToPixelGrid(const QPointF &point)",
        "inline QPointF snapToPixelGridF(const QPointF &point)",
        "inline QRect snapToPixelGrid(const QRectF &rect)",
        "inline QRectF snapToPixelGridF(const QRectF &rect)",
    ):
        assert signature in body, signature


def test_draw_window_returns_the_paint_result_on_68():
    header = _read("src/kwin_version_compat.h")
    assert re.search(r"#ifdef GLASS_KWIN_68\n#define ACRYLIC_GLASS_DRAW_RESULT bool\n"
                     r"#define ACRYLIC_GLASS_RETURN_DRAW return\n#else\n"
                     r"#define ACRYLIC_GLASS_DRAW_RESULT void\n", header)
    assert "ACRYLIC_GLASS_DRAW_RESULT drawWindow(" in _read("src/effect.h")
    effect = _read("src/effect.cpp")
    assert "ACRYLIC_GLASS_DRAW_RESULT BlurEffect::drawWindow(" in effect
    assert "ACRYLIC_GLASS_RETURN_DRAW effects->drawWindow(" in effect


@pytest.mark.skipif(
    not os.environ.get("MAC_TAHOE_RUN_SLOW"),
    reason="native build: run with ./test --slow",
)
def test_effect_builds_against_host_kwin(tmp_path):
    """Builds the effect against the installed KWin and checks the plugin
    IID matches it, so a KWin API change fails here, not in ./install."""
    config = Path("/usr/include/kwin/config-kwin.h")
    if not shutil.which("cmake") or not config.is_file():
        pytest.skip("cmake and the KWin development headers are required")
    host = re.search(r'#define KWIN_PLUGIN_VERSION_STRING "([^"]+)"',
                     config.read_text(encoding="utf-8"))
    assert host, "KWIN_PLUGIN_VERSION_STRING not found in config-kwin.h"

    # A clean PATH: /opt/cuda/bin makes CMake resolve KWin through
    # /opt/cuda/lib/cmake and fail on Vulkan.
    env = {"HOME": str(tmp_path), "PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"}
    build = tmp_path / "build"
    for command in (
        ["cmake", "-S", str(ROOT), "-B", str(build), "-DCMAKE_BUILD_TYPE=Release"],
        ["cmake", "--build", str(build), "--parallel", "4"],
    ):
        result = subprocess.run(command, capture_output=True, text=True,
                                env=env, check=False, timeout=900)
        assert result.returncode == 0, result.stdout[-4000:] + result.stderr[-4000:]

    plugin = build / "src/liquidglass.so"
    assert plugin.is_file() and plugin.stat().st_size > 0
    iid = b"org.kde.kwin.EffectPluginFactory" + host.group(1).encode()
    assert iid in plugin.read_bytes(), f"plugin is not built for KWin {host.group(1)}"
