"""KWin 6.8 compatibility for the Acrylic Glass effect.

KWin 6.8 (from the 6.7.90 beta) removed snapToPixelGrid()/snapToPixelGridF()
from core/pixelgrid.h and made Effect::drawWindow() return a [[nodiscard]]
bool. Either change alone stops the effect compiling, which is how a KWin
update broke every reinstall. Upstream ported the effect in v0.55+; these
static guards keep that port in place across merges, and the native build
proves it against the host's KWin.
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
    # 6.7.90 (the 6.8 beta) is the floor, not 6.8: pre-releases already
    # carry the new API.
    assert top.count("VERSION_GREATER_EQUAL 6.7.90") == 2

    src = _read("src/CMakeLists.txt")
    assert "target_compile_definitions(liquidglass PRIVATE GLASS_KWIN_68)" in src
    assert "target_compile_definitions(liquidglass_x11 PRIVATE GLASS_KWIN_68)" in src


def test_effect_reprovides_the_removed_pixel_grid_helpers():
    effect = _read("src/effect.cpp")
    for signature in (
        "inline QRectF agSnapToPixelGridF(const QRectF& rect)",
        "inline QRect agSnapToPixelGrid(const QRectF& rect)",
    ):
        assert signature in effect, signature
    # Every call goes through the local names, so no KWin version can
    # resolve to the removed (or a differently-rounding) KWin helper.
    assert not re.search(r"(?<![A-Za-z_])snapToPixelGridF?\(", effect)
    assert "agSnapToPixelGrid(" in effect.split("void BlurEffect::blur(", 1)[1]


def test_draw_window_returns_the_paint_result_on_68():
    header = _read("src/kwin_version_compat.h")
    assert re.search(r"#ifdef GLASS_KWIN_68\n#define ACRYLIC_GLASS_KWIN_6_8 1\n"
                     r"using AcrylicGlassDrawWindowResult = bool;\n#else\n"
                     r"#define ACRYLIC_GLASS_KWIN_6_8 0\n"
                     r"using AcrylicGlassDrawWindowResult = void;\n", header)
    assert "AcrylicGlassDrawWindowResult drawWindow(" in _read("src/effect.h")
    effect = _read("src/effect.cpp")
    body = effect.split("AcrylicGlassDrawWindowResult BlurEffect::drawWindow(", 1)
    assert len(body) == 2
    assert re.search(r"#if ACRYLIC_GLASS_KWIN_6_8\n\s+return effects->drawWindow\(",
                     body[1].split("\n}\n", 1)[0])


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


def _staged_glass_frag():
    """glass.glsl with its includes inlined, as CMake stages glass.frag."""
    shaders = ROOT / "src/shaders"
    source = (shaders / "glass.glsl").read_text(encoding="utf-8")
    for name in re.findall(r'#include "([^"]+)"', source):
        source = source.replace(f'#include "{name}"', (shaders / name).read_text(encoding="utf-8"))
    return source


def test_glass_shader_extension_is_guarded_for_gles2_only():
    """KWin 6.8 loads the legacy glass.frag on desktop GL after a header that
    already holds statements; an unconditional #extension there is a hard
    error on NVIDIA and the onscreen pass never loads."""
    lines = [l.strip() for l in _staged_glass_frag().splitlines()]
    ext = [i for i, l in enumerate(lines) if l.startswith("#extension")]
    assert ext, "GLSL ES 1.00 still needs GL_OES_standard_derivatives"
    for i in ext:
        assert lines[i - 1] == "#if defined(GL_ES) && __VERSION__ < 300", lines[i - 1]
        assert lines[i + 1] == "#endif"


@pytest.mark.parametrize("prelude, expected", [
    ("#version 140\nout vec4 fragColor;\nvec4 kwinHelper(vec4 c) { return c; }\n", 0),
    ("#version 100\nprecision highp float;\n", 1),
])
def test_glass_shader_preprocesses_without_extension_on_desktop(tmp_path, prelude, expected):
    validator = shutil.which("glslangValidator")
    if not validator:
        pytest.skip("glslangValidator is required")
    frag = tmp_path / "glass.frag"
    frag.write_text(prelude + _staged_glass_frag(), encoding="utf-8")
    result = subprocess.run([validator, "-E", "-S", "frag", str(frag)],
                            capture_output=True, text=True, check=False, timeout=60)
    assert result.returncode == 0, result.stdout + result.stderr
    found = sum(1 for l in result.stdout.splitlines() if l.startswith("#extension"))
    assert found == expected
