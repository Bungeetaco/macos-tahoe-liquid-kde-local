"""Source guards for which surfaces Acrylic Glass renders, and how.

Two regressions are pinned here:

- Spectacle's region overlay is a fullscreen normal window. KWin places it in
  ActiveLayer only while it is the active window, so a layer-only exclusion
  lets the overlay through and the whole capture selector renders as glass.
- The top menu bar is a dock a few dozen pixels tall. The lens, RGB drift and
  edge highlight stages are sized for window-scale glass and smear the
  background across the bar's full height, so the menu bar gets plain frosted
  blur while the bottom Dock and every window keep the full glass.
"""

from __future__ import annotations

import re

EFFECT = "src/offline/kwin-effects/acrylic-glass/src/effect.cpp"


def _function_body(source: str, signature: str) -> str:
    return source.split(signature, 1)[1].split("\n}\n", 1)[0]


def test_layer_shell_overlay_surfaces_are_never_glassed(repo):
    """slurp-style region pickers are layer-shell overlay surfaces with no
    resource class; the skip must key on the layer, ahead of WindowClasses."""
    body = _function_body(
        (repo / EFFECT).read_text(), "bool BlurEffect::shouldBlur(",
    )

    skip = 'layer == OverlayLayer && w->window()->inherits("KWin::LayerShellV1Window")'
    assert skip in body
    assert body.split(skip, 1)[1].lstrip(") {\n").startswith("return false;")
    assert body.index(skip) < body.index("m_windowClasses.contains")


def test_top_menu_bar_is_plain_frosted_blur(repo):
    source = (repo / EFFECT).read_text()
    body = source.split("void BlurEffect::blur(", 1)[1].split(
        "read->colorAttachment()->bind();\n\n        glEnable(GL_BLEND)", 1,
    )[0]

    detect = body.split("bool frostedBar = false;", 1)[1].split(
        "BorderRadius cornerRadius", 1,
    )[0]
    assert "w->isDock()" in detect
    assert "effects->clientArea(ScreenArea, w)" in detect
    assert "frame.top() <= screenArea.top()" in detect
    assert "frame.width() >= screenArea.width()" in detect

    # Corner rounding is not part of the frosted treatment: the bar keeps the
    # dock radius so a rounded panel tint can follow it.
    assert "cornerRadius = BorderRadius(0.0, 0.0, 0.0, 0.0)" not in body

    for location, member in (
        ("rgbDriftStrengthLocation", "optics.rgbDrift"),
        ("magnifyGlassStrengthLocation", "optics.refraction"),
        ("edgeLensDepthLocation", "optics.edgeLens"),
        ("highlightStrengthLocation", "optics.highlightStrength"),
    ):
        # The bar zeroes the stage; everything else keeps the component
        # material's value (which may be scaled by the viewport).
        assert re.search(
            rf"(?:m_roundedOnscreenPass|pass)\.{location},\s*frostedBar \? 0\.0f : "
            rf"[^;]*\b{re.escape(member)}\b[^;]*\);",
            body,
        ), location


SHADERS = (
    "src/offline/kwin-effects/acrylic-glass/src/shaders/glass.glsl",
    "src/offline/kwin-effects/acrylic-glass/src/shaders/glass_core.glsl",
)


def test_glass_shaders_emit_premultiplied_colour(repo):
    """The onscreen draw blends with GL_ONE, GL_ONE_MINUS_SRC_ALPHA, so the
    shader must premultiply. Straight colour makes the antialiased edge band
    add over a destination it only partly attenuates: a bright hairline
    around every glassed surface, seen as a halo on the top menu bar."""
    effect = (repo / EFFECT).read_text()
    assert "glBlendFunc(GL_ONE, GL_ONE_MINUS_SRC_ALPHA)" in effect

    for shader in SHADERS:
        body = (repo / shader).read_text()
        # The opaque surface colour is scaled as a whole by the mask (and the
        # opacity/coverage factors), so rgb carries the same factor as alpha.
        assert "vec4 surface = vec4(col, 1.0) * colorMatrix;" in body, shader
        assert re.search(r"LG_OUT = surface \* \(mask \* [^;]+\);", body), shader
        assert "LG_OUT = vec4(col, mask)" not in body, shader
