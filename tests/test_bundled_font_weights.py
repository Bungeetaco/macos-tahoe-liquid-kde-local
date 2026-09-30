"""Every bundled static SF face must declare the OS/2 weight its style names.

The Bold faces once shipped with usWeightClass 600, the same as Semibold.
fontconfig then indexed Bold and Semibold at one weight, so any Semibold
request (the window title font among them) could render in Bold: heavier,
crowded glyphs, most visible as a squashed "i".
"""

from __future__ import annotations

import struct

FONTS = "src/offline/fonts"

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


def test_static_sf_faces_declare_their_style_weight(repo):
    faces = sorted((repo / FONTS).glob("SF-*.otf"))
    assert faces, "no bundled SF static faces found"

    wrong = []
    for face in faces:
        style = _style(face.stem)
        if style is None:
            continue
        weight = _us_weight_class(face.read_bytes())
        if weight != EXPECTED[style]:
            wrong.append(f"{face.name}: {weight}, expected {EXPECTED[style]}")
    assert not wrong, "\n".join(wrong)
