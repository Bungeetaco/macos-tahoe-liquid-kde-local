"""The top bar's Panel Colorizer settings in every layout script.

The bar must (1) keep the native panel background enabled at opacity 0, so
plasmashell publishes the blur region Acrylic Glass needs, and (2) carry a
translucent panel layer in the colour scheme's Window background, so the
bar is light frosted glass with dark text in light mode and dark glass with
light text in dark mode. Without (2) the bar is clear: light-mode text is
near-black on a dark wallpaper (seen 2026-10-23 after a reinstall).
"""
import json
import re

import pytest

LAYOUTS = (
    "src/offline/layouts/mac-tahoe.js",
    "src/offline/look-and-feel/MacTahoeLiquidKde-Light/contents/layouts/org.kde.plasma.desktop-layout.js",
    "src/offline/look-and-feel/MacTahoeLiquidKde-Dark/contents/layouts/org.kde.plasma.desktop-layout.js",
)
COLORIZER_GLOBALS = "src/offline/plasmoids/luisbocanegra.panel.colorizer/contents/ui/code/globals.js"


def _bar_settings(text: str) -> dict:
    """The JSON literal the script writes as the top bar Colorizer's globalSettings."""
    start = text.index('colorizer.writeConfig("globalSettings", JSON.stringify(')
    start = text.index("{", start)
    depth = 0
    for end in range(start, len(text)):
        depth += {"{": 1, "}": -1}.get(text[end], 0)
        if depth == 0:
            return json.loads(text[start:end + 1])
    raise AssertionError("unterminated globalSettings literal")


@pytest.mark.parametrize("path", LAYOUTS)
def test_top_bar_publishes_glass_region(repo, path):
    settings = _bar_settings((repo / path).read_text())
    background = settings["nativePanel"]["background"]
    assert background["enabled"] is True
    assert background["opacity"] == 0


@pytest.mark.parametrize("path", LAYOUTS)
def test_top_bar_has_theme_following_tint(repo, path):
    normal = _bar_settings((repo / path).read_text())["panel"]["normal"]
    assert normal["enabled"] is True
    assert normal["blurBehind"] is False  # Acrylic Glass does the blur
    color = normal["backgroundColor"]
    assert color["enabled"] is True
    assert color["sourceType"] == 1  # system colour: follows light / dark
    assert (color["systemColor"], color["systemColorSet"]) == ("backgroundColor", "Window")
    assert 0 < color["alpha"] < 1
    assert normal["radius"]["enabled"] is True
    assert set(normal["radius"]["corner"].values()) == {12}


@pytest.mark.parametrize("path", LAYOUTS)
def test_top_bar_has_no_widget_layer(repo, path):
    """A widgets layer on top of the panel layer draws dark blocks behind
    the floating applets; only the panel layer is wanted."""
    settings = _bar_settings((repo / path).read_text())
    assert not settings.get("widgets", {}).get("normal", {}).get("enabled", False)


def test_tint_keys_exist_in_colorizer_defaults(repo):
    """Colorizer deep-merges the layout's partial settings over its
    defaults, so a misspelt key would be silently ignored."""
    defaults = (repo / COLORIZER_GLOBALS).read_text()
    for key in ("nativePanel", "blurBehind", "backgroundColor", "sourceType",
                "systemColor", "systemColorSet", "alpha", "radius", "corner",
                "topLeft", "topRight", "bottomRight", "bottomLeft"):
        assert re.search(rf'\b{key}\b\s*:', defaults) or f'"{key}"' in defaults, key


MIGRATION = "src/offline/layouts/migrate-settings-context.js"


def _literal_after(text: str, anchor: str) -> dict:
    start = text.index("{", text.index(anchor))
    depth = 0
    for end in range(start, len(text)):
        depth += {"{": 1, "}": -1}.get(text[end], 0)
        if depth == 0:
            return json.loads(text[start:end + 1])
    raise AssertionError(f"unterminated literal after {anchor}")


def test_settings_migration_keeps_the_glass_region_and_tint(repo):
    """Every plasmoids/layout install runs this repair over the live bar.
    Upstream's version forced the native background off, which drops the
    blur region; it must enforce the same values the layouts write."""
    text = (repo / MIGRATION).read_text()
    assert "background.enabled = true;" in text
    assert "background.enabled = false;" not in text
    assert "background.opacity = 0;" in text
    layout = _bar_settings((repo / LAYOUTS[0]).read_text())
    assert _literal_after(text, "settings.panel = ") == layout["panel"]
