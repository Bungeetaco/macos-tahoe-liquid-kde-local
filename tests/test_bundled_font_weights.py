"""Every bundled static SF face must reach fontconfig at the weight its style names.

The Bold faces ship with usWeightClass 600, the same as Semibold.
fontconfig then indexed Bold and Semibold at one weight, so any Semibold
request (the window title font among them) could render in Bold: heavier,
crowded glyphs, most visible as a squashed "i". BungeePC once patched the
font files; since v0.103.0 the faces come from upstream's verified
fonts.tar.xz and upstream's fontconfig scan rule
(60-mac-tahoe-sf-pro-bold.conf) re-weights them, so a wrong weight is only
acceptable where that rule covers it.
"""

from __future__ import annotations

import json
import struct

FONTS = "src/offline/fonts"
RULE = "60-mac-tahoe-sf-pro-bold.conf"

EXPECTED = {
    "Ultralight": 100,
    "Thin": 200,
    "Light": 300,
    "Regular": 400,
    "Medium": 500,
    "Semibold": 600,
    "Bold": 700,
    "Heavy": 800,
    "Black": 900,
}


def _us_weight_class(data: bytes) -> int:
    num_tables = struct.unpack(">H", data[4:6])[0]
    for i in range(num_tables):
        tag, _checksum, offset, _length = struct.unpack(
            ">4sIII", data[12 + 16 * i:28 + 16 * i],
        )
        if tag == b"OS/2":
            return struct.unpack(">H", data[offset + 4:offset + 6])[0]
    raise AssertionError("no OS/2 table")


def _style(stem: str) -> str | None:
    # "SF-Pro-Display-SemiboldItalic" -> "Semibold"; test Semibold before Bold.
    last = stem.rsplit("-", 1)[-1].removesuffix("Italic") or "Regular"
    return last if last in EXPECTED else None


def test_static_sf_faces_reach_fontconfig_at_their_style_weight(repo):
    from font_bundle import unpacked_fonts

    fonts = repo / FONTS
    faces = unpacked_fonts((fonts / "fonts.tar.xz").read_bytes(),
                           json.loads((fonts / "fonts.json").read_text()))
    faces.update({p.name: p.read_bytes() for p in fonts.glob("SF-*.otf")})
    assert any(name.startswith("SF-Pro") for name in faces), "no bundled SF static faces found"

    rule = (fonts / RULE).read_text()
    rule_covers_bold = all(
        f"<string>{style}</string>" in rule for style in ("Bold", "Bold Italic")
    ) and "<const>demibold</const>" in rule and "<const>bold</const>" in rule

    wrong = []
    for name, data in sorted(faces.items()):
        style = _style(name.rsplit(".", 1)[0])
        if style is None or not name.startswith("SF-"):
            continue
        weight = _us_weight_class(data)
        if weight == EXPECTED[style]:
            continue
        if style == "Bold" and weight == EXPECTED["Semibold"] and rule_covers_bold:
            continue
        wrong.append(f"{name}: {weight}, expected {EXPECTED[style]}")
    assert not wrong, "\n".join(wrong)
