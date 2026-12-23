"""The career path SVG that leads the profile. It reads only `path` from the config."""

from __future__ import annotations

from profile_svgs import DESKTOP, FONT_PATH, Theme, _fit, dot, rect, svg_doc
from svg_type import SvgTypeEngine


def ring(cx: float, cy: float, r: float, stroke: str, alpha: float) -> str:
    return f'  <circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r:g}" fill="none" stroke="{stroke}" stroke-width="1.5" stroke-opacity="{alpha:.3f}"/>'


def path_alt(m: dict) -> str:
    p = m["path"]
    steps = " ".join(f"{s['year']}: {s['role']}." for s in p["steps"])
    return f"{p['title']}. {p['subtitle']} Career path, oldest first. {steps}"


def render_path(m: dict, theme: Theme, width: int) -> str:
    """The page lead: a headline and one stop per role. Reads only `path` from the config."""
    eng = SvgTypeEngine(FONT_PATH)
    p = m["path"]
    steps = p["steps"]
    last = len(steps) - 1
    fg, muted = theme.fg, theme.muted
    compact = width < DESKTOP
    body: list[str] = []

    title_size = _fit(eng, "sans_600", p["title"], (26, 24, 22, 20) if compact else (34, 30, 26), width)
    if title_size is None:
        raise ValueError(f"Path title does not fit: {p['title']!r}")
    y = title_size + 2
    body.append(eng.text("sans_600", p["title"], 0, y, title_size, fg, tracking_em=-0.02))
    sub_size = 14.0 if compact else 16.0
    for line in eng.wrap_lines("sans_400", p["subtitle"], sub_size, width, max_lines=2):
        y += 24 if not compact else 22
        body.append(eng.text("sans_400", line, 0, y, sub_size, muted))

    def stop(cx: float, cy: float, now: bool) -> None:
        if now:
            body.append(ring(cx, cy, 10, theme.accent, 0.40))
        body.append(dot(cx, cy, 5.5 if now else 4.5, theme.accent if now else muted))

    if compact:
        # Vertical rail with one row per role.
        cx, tx, row = 11.0, 34.0, 60.0
        top = y + 40
        body.append(rect(cx - 1, top, 2, row * last, 1, muted, theme.track_alpha * 1.4))
        size = next((sz for sz in (16, 15, 14, 13) if all(eng.measure("sans_600", st["role"], sz) <= width - tx for st in steps)), None)
        if size is None:
            raise ValueError("A path role does not fit the phone layout")
        for i, step in enumerate(steps):
            cy = top + i * row
            now = i == last
            stop(cx, cy, now)
            body.append(eng.text("sans_600" if now else "sans_500", step["year"], tx, cy - 6, 13.5, theme.accent if now else muted, tnum=True))
            body.append(eng.text("sans_600", step["role"], tx, cy + 15, size, fg))
        height = top + row * last + 32
        defs = None
    else:
        # Horizontal rail: stops left to right, fading out past the current role.
        col = width / len(steps)
        top = y + 62
        xs = [i * col + 11 for i in range(len(steps))]
        body.append(rect(xs[0], top - 1, xs[-1] - xs[0], 2, 1, muted, theme.track_alpha * 1.4))
        body.append(rect(xs[-1], top - 1, width - xs[-1], 2, 1, "url(#fade)"))
        lines_max = 1
        for i, (step, cx) in enumerate(zip(steps, xs)):
            now = i == last
            stop(cx, top, now)
            tx = i * col
            body.append(eng.text("sans_600" if now else "sans_500", step["year"], tx, top - 22, 13, theme.accent if now else muted, tnum=True))
            lines = eng.wrap_lines("sans_600", step["role"], 14.5, col - 20, max_lines=3)
            lines_max = max(lines_max, len(lines))
            for j, line in enumerate(lines):
                body.append(eng.text("sans_600", line, tx, top + 32 + j * 19, 14.5, fg))
        height = top + 32 + (lines_max - 1) * 19 + 14
        defs = [
            '    <linearGradient id="fade" x1="0" y1="0" x2="1" y2="0">'
            f'<stop offset="0" stop-color="{theme.accent}" stop-opacity="0.55"/>'
            f'<stop offset="1" stop-color="{theme.accent}" stop-opacity="0"/></linearGradient>'
        ]
    return svg_doc(width, height, path_alt(m), body, eng, defs)
