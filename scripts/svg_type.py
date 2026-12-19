"""OpenType-to-SVG vector typography renderer backed by Kuroform v0.4.0 WOFF2 fonts.

Shapes text with HarfBuzz (uharfbuzz) for authentic kerning, ligatures, and tabular
numerals, then emits deduplicated <defs><path/> + <use/> SVG glyphs. Because every
glyph is a pure static vector path, GitHub's Camo CSP (default-src 'none') renders
real Instrument Sans (Kuroform Sans) and Source Serif 4 (Kuroform Text) identically
across every OS and browser without external font fetches or <text> fallback drift.
"""

from __future__ import annotations

import html
import io
import pathlib
import re
from dataclasses import dataclass

import uharfbuzz as hb
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer

_NUM_RE = re.compile(r"-?\d+\.\d+")


def _compact_path(path_d: str) -> str:
    def _fmt(match: re.Match[str]) -> str:
        val = float(match.group(0))
        rounded = round(val, 1)
        if rounded.is_integer():
            return str(int(rounded))
        return f"{rounded:.1f}"

    return _NUM_RE.sub(_fmt, path_d)


@dataclass
class _Face:
    key: str
    ttfont: TTFont
    glyph_set: object
    hb_font: hb.Font
    upm: int
    glyph_order: list[str]


class SvgTypeEngine:
    """Loads Kuroform Sans and Kuroform Text variable WOFF2 fonts and emits SVG glyphs."""

    def __init__(self, font_root: pathlib.Path) -> None:
        sans_bytes = (font_root / "kuroform-sans" / "kuroform-sans-latin.woff2").read_bytes()
        serif_bytes = (font_root / "kuroform-text" / "kuroform-text-latin.woff2").read_bytes()
        italic_bytes = (font_root / "kuroform-text" / "kuroform-text-italic-latin.woff2").read_bytes()

        self._faces: dict[str, _Face] = {
            "sans_400": self._load_face("s4", sans_bytes, {"wght": 400}),
            "sans_500": self._load_face("s5", sans_bytes, {"wght": 500}),
            "sans_600": self._load_face("s6", sans_bytes, {"wght": 600}),
            "sans_700": self._load_face("s7", sans_bytes, {"wght": 700}),
            "serif_400": self._load_face("t4", serif_bytes, {"wght": 400}),
            "serif_italic_400": self._load_face("ti4", italic_bytes, {"wght": 400}),
        }
        self._defs: dict[str, str] = {}
        self._used_paths: dict[str, str] = {}

    def reset_defs(self) -> None:
        self._used_paths.clear()

    def _load_face(self, key: str, woff2_bytes: bytes, axes: dict[str, float]) -> _Face:
        base = TTFont(io.BytesIO(woff2_bytes), recalcTimestamp=False)
        static = instancer.instantiateVariableFont(base, axes, inplace=False)
        buf = io.BytesIO()
        static.flavor = None
        static.save(buf)
        ttf_bytes = buf.getvalue()

        ttfont = TTFont(io.BytesIO(ttf_bytes), recalcTimestamp=False)
        hb_blob = hb.Blob(ttf_bytes)
        hb_face = hb.Face(hb_blob)
        hb_font = hb.Font(hb_face)
        upm = int(ttfont["head"].unitsPerEm)
        hb_font.scale = (upm, upm)
        return _Face(
            key=key,
            ttfont=ttfont,
            glyph_set=ttfont.getGlyphSet(),
            hb_font=hb_font,
            upm=upm,
            glyph_order=ttfont.getGlyphOrder(),
        )

    def _glyph_path(self, face: _Face, gid: int) -> str:
        cache_key = f"{face.key}_{gid}"
        if cache_key in self._defs:
            return self._defs[cache_key]
        gname = face.glyph_order[gid]
        pen = SVGPathPen(face.glyph_set)
        face.glyph_set[gname].draw(pen)
        d = _compact_path(pen.getCommands())
        self._defs[cache_key] = d
        return d

    def _shape(
        self, face_name: str, text: str, tracking_em: float = 0.0, tnum: bool = False
    ) -> tuple[_Face, list[tuple[int, float, float, float]], float]:
        face = self._faces[face_name]
        buf = hb.Buffer()
        buf.add_str(text)
        buf.guess_segment_properties()
        feats: dict[str, bool | int] = {"kern": True, "liga": True, "calt": True, "lnum": True}
        if tnum:
            feats["tnum"] = True
        hb.shape(face.hb_font, buf, feats)
        infos = buf.glyph_infos
        positions = buf.glyph_positions
        tracking_units = tracking_em * face.upm
        placed: list[tuple[int, float, float, float]] = []
        cursor = 0.0
        for idx, (info, pos) in enumerate(zip(infos, positions)):
            gid = info.codepoint
            x = cursor + pos.x_offset
            y = pos.y_offset
            placed.append((gid, x, y, pos.x_advance))
            cursor += pos.x_advance
            if idx < len(infos) - 1:
                cursor += tracking_units
        return face, placed, cursor

    def measure(self, face_name: str, text: str, size: float, tracking_em: float = 0.0, tnum: bool = False) -> float:
        if not text:
            return 0.0
        face, _placed, total_units = self._shape(face_name, text, tracking_em=tracking_em, tnum=tnum)
        return total_units * (size / face.upm)

    def truncate_to_width(
        self,
        face_name: str,
        text: str,
        size: float,
        max_width: float,
        tracking_em: float = 0.0,
        tnum: bool = False,
        ellipsis: str = "...",
    ) -> str:
        clean = " ".join(text.split())
        if self.measure(face_name, clean, size, tracking_em=tracking_em, tnum=tnum) <= max_width:
            return clean
        ell_w = self.measure(face_name, ellipsis, size, tracking_em=tracking_em, tnum=tnum)
        if ell_w >= max_width:
            return ""
        # Binary search largest clean prefix fitting max_width, preferring word boundary.
        lo, hi = 0, len(clean)
        best = 0
        while lo <= hi:
            mid = (lo + hi) // 2
            cand = clean[:mid].rstrip(" ,;:-")
            if self.measure(face_name, cand, size, tracking_em=tracking_em, tnum=tnum) <= max_width - ell_w:
                best = mid
                lo = mid + 1
            else:
                hi = mid - 1
        prefix = clean[:best].rstrip(" ,;:-")
        if " " in prefix and best < len(clean) and clean[best] != " ":
            word_cut = prefix.rfind(" ")
            if word_cut >= len(prefix) // 2:
                prefix = prefix[:word_cut].rstrip(" ,;:-")
        return prefix + ellipsis

    def text(
        self,
        face_name: str,
        content: str,
        x: float,
        y: float,
        size: float,
        fill: str,
        anchor: str = "start",
        tracking_em: float = 0.0,
        tnum: bool = False,
        opacity: float | None = None,
    ) -> str:
        if not content:
            return ""
        face, placed, total_units = self._shape(face_name, content, tracking_em=tracking_em, tnum=tnum)
        scale = size / face.upm
        total_w = total_units * scale
        if anchor == "end":
            tx = x - total_w
        elif anchor == "middle":
            tx = x - total_w / 2.0
        else:
            tx = x
        uses: list[str] = []
        for gid, gx, gy, _adv in placed:
            d = self._glyph_path(face, gid)
            if not d:
                continue
            ref_id = f"{face.key}_{gid}"
            self._used_paths[ref_id] = d
            y_attr = f' y="{gy:.1f}"' if abs(gy) >= 0.1 else ""
            uses.append(f'<use href="#{ref_id}" x="{gx:.1f}"{y_attr}/>')
        if not uses:
            return ""
        op_attr = f' fill-opacity="{opacity:.2f}"' if opacity is not None else ""
        return (
            f'  <g transform="translate({tx:.2f},{y:.2f}) scale({scale:.5f},{-scale:.5f})" '
            f'fill="{html.escape(fill, quote=True)}"{op_attr} aria-hidden="true">'
            + "".join(uses)
            + "</g>"
        )

    def wrap_lines(
        self,
        face_name: str,
        content: str,
        size: float,
        max_width: float,
        max_lines: int = 3,
        tracking_em: float = 0.0,
    ) -> list[str]:
        words = content.split()
        lines: list[str] = []
        cur = ""
        for idx, word in enumerate(words):
            trial = word if not cur else f"{cur} {word}"
            if self.measure(face_name, trial, size, tracking_em=tracking_em) <= max_width:
                cur = trial
            else:
                if cur:
                    lines.append(cur)
                if len(lines) == max_lines - 1:
                    rest = " ".join(words[idx:])
                    lines.append(self.truncate_to_width(face_name, rest, size, max_width, tracking_em=tracking_em))
                    return lines
                cur = word
        if cur:
            lines.append(cur)
        return lines[:max_lines]

    def defs_xml(self) -> list[str]:
        return [f'    <path id="{gid}" d="{d}"/>' for gid, d in sorted(self._used_paths.items())]
