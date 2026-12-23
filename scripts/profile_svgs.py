"""Profile SVGs: a career path, a project treemap and four measured results.

Each chart renders at two widths: 840 for desktop and 420 for phones. The README picks
one per viewport and color scheme with <picture> media queries. All text is outlined
with Kurofoam Sans (see svg_type.py), and fills use opacity so tiles sit on any
GitHub canvas color.
"""

from __future__ import annotations

import html
import pathlib
from dataclasses import dataclass

from svg_type import SvgTypeEngine

FONT_PATH = pathlib.Path(__file__).resolve().parent.parent / "fonts" / "kurofoam-sans-latin.woff2"
DESKTOP = 840
MOBILE = 420


@dataclass(frozen=True)
class Theme:
    name: str
    fg: str
    muted: str
    tile_alpha: float
    stroke_alpha: float
    panel: str
    panel_alpha: float
    panel_stroke_alpha: float
    track_alpha: float
    marker: str
    accent: str
    groups: tuple[str, ...]


# Kurofoam v0.5.0 Slate roles (foreground, mutedForeground, chart and warm inks).
DARK = Theme(
    name="dark",
    fg="#e5eef2",
    muted="#a8bac4",
    tile_alpha=0.17,
    stroke_alpha=0.30,
    panel="#ffffff",
    panel_alpha=0.035,
    panel_stroke_alpha=0.10,
    track_alpha=0.30,
    marker="#e7a36f",
    accent="#6cd6cc",
    groups=("#6cd6cc", "#98cdf5", "#f5c451", "#86dfa7", "#a8bac4"),
)
LIGHT = Theme(
    name="light",
    fg="#17252b",
    muted="#445a64",
    tile_alpha=0.15,
    stroke_alpha=0.24,
    panel="#17252b",
    panel_alpha=0.03,
    panel_stroke_alpha=0.10,
    track_alpha=0.22,
    marker="#8a3d07",
    accent="#005a53",
    groups=("#005a53", "#175183", "#784400", "#1a5d36", "#445a64"),
)


def fmt_k(n: int) -> str:
    return f"{round(n / 1000)}k" if n >= 10_000 else f"{n:,}"


def squarify(values: list[float], x: float, y: float, w: float, h: float) -> list[tuple[float, float, float, float]]:
    """Bruls et al. squarified treemap. `values` must be sorted descending and sum to w*h."""

    def worst(row: list[float], side: float) -> float:
        s = sum(row)
        return max(side * side * max(row) / (s * s), (s * s) / (side * side * min(row)))

    rects: list[tuple[float, float, float, float]] = []
    rest = list(values)
    while rest:
        side = min(w, h)
        row = [rest[0]]
        i = 1
        while i < len(rest) and worst(row + [rest[i]], side) <= worst(row, side):
            row.append(rest[i])
            i += 1
        total = sum(row)
        if w >= h:
            col_w = total / h
            cy = y
            for a in row:
                rects.append((x, cy, col_w, a / col_w))
                cy += a / col_w
            x += col_w
            w -= col_w
        else:
            row_h = total / w
            cx = x
            for a in row:
                rects.append((cx, y, a / row_h, row_h))
                cx += a / row_h
            y += row_h
            h -= row_h
        rest = rest[i:]
    return rects


def svg_doc(width: int, height: float, title: str, body: list[str], eng: SvgTypeEngine, extra_defs: list[str] | None = None) -> str:
    h = int(round(height))
    head = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{h}" viewBox="0 0 {width} {h}" role="img" aria-labelledby="t">',
        f"  <title id=\"t\">{html.escape(title)}</title>",
        "  <defs>",
        *(extra_defs or []),
        *eng.defs_xml(),
        "  </defs>",
    ]
    return "\n".join(head + body + ["</svg>", ""])


def rect(x: float, y: float, w: float, h: float, r: float, fill: str, alpha: float | None = None, stroke: str | None = None, stroke_alpha: float | None = None) -> str:
    attrs = f'x="{x:.1f}" y="{y:.1f}" width="{max(w, 0):.1f}" height="{max(h, 0):.1f}" rx="{r:g}" fill="{fill}"'
    if alpha is not None:
        attrs += f' fill-opacity="{alpha:.3f}"'
    if stroke:
        attrs += f' stroke="{stroke}" stroke-width="1"'
        if stroke_alpha is not None:
            attrs += f' stroke-opacity="{stroke_alpha:.3f}"'
    return f"  <rect {attrs}/>"


def dot(cx: float, cy: float, r: float, fill: str) -> str:
    return f'  <circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r:g}" fill="{fill}"/>'


def ring(cx: float, cy: float, r: float, stroke: str, alpha: float) -> str:
    return f'  <circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r:g}" fill="none" stroke="{stroke}" stroke-width="1.5" stroke-opacity="{alpha:.3f}"/>'


def _fit(eng: SvgTypeEngine, face: str, text: str, sizes: tuple[float, ...], width: float) -> float | None:
    for size in sizes:
        if eng.measure(face, text, size) <= width:
            return size
    return None


# ---------------------------------------------------------------- path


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

    title_size = _fit(eng, "sans_600", p["title"], (26, 24, 22) if compact else (34, 30, 26), width)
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
        for i, step in enumerate(steps):
            cy = top + i * row
            now = i == last
            stop(cx, cy, now)
            body.append(eng.text("sans_600" if now else "sans_500", step["year"], tx, cy - 6, 13.5, theme.accent if now else muted, tnum=True))
            size = _fit(eng, "sans_600", step["role"], (16, 15, 14), width - tx)
            if size is None:
                raise ValueError(f"Path role does not fit: {step['role']!r}")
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


# ---------------------------------------------------------------- breadth


FLAG_KEY = "Has flagship pull requests"
TILE_MIN = 8  # projects below this many merged PRs always share the "more projects" tile


def _tiles(repos: list[dict], folded: int) -> tuple[list[dict], list[dict]]:
    """One tile per project; the `folded` smallest projects share one neutral tile."""
    ordered = sorted(repos, key=lambda r: (-r["merged"], r["label"].lower()))
    keep = len(ordered) - folded
    tiles, tail = ordered[:keep], ordered[keep:]
    if tail:
        tiles.append(
            {
                "label": f"{len(tail)} more projects",
                "short": f"{len(tail)} more",
                "merged": sum(r["merged"] for r in tail),
                "flagship": sum(r["flagship"] for r in tail),
                "group": None,
            }
        )
    tiles.sort(key=lambda r: (-r["merged"], r["label"].lower()))
    return tiles, sorted(tail, key=lambda r: (-r["stars"], r["label"].lower()))


def breadth_alt(m: dict) -> str:
    top = sorted((r for g in m["groups"] for r in g["repos"]), key=lambda r: -r["merged"])
    named = ", ".join(f"{r['label']} {r['merged']}" for r in top[:6])
    return (
        f"{m['total']} merged pull requests across {m['repos']} open-source projects with {fmt_k(m['stars'])} combined stars. "
        f"Largest: {named}, and {len(top) - 6} more."
    )


def render_breadth(m: dict, theme: Theme, width: int) -> str:
    eng = SvgTypeEngine(FONT_PATH)
    body: list[str] = []
    fg, muted = theme.fg, theme.muted
    compact = width < DESKTOP
    num = f"{m['total']:,}"
    stars = f"{fmt_k(m['stars'])} combined stars"

    # Header: one hero number and the sentence it belongs to.
    if compact:
        body.append(eng.text("sans_600", num, 0, 58, 58, fg, tracking_em=-0.03))
        nx = eng.measure("sans_600", num, 58, tracking_em=-0.03) + 14
        body.append(eng.text("sans_500", "merged pull requests", nx, 22, 18, fg, tracking_em=-0.01))
        body.append(eng.text("sans_400", f"in {m['repos']} open-source projects", nx, 42, 14, muted))
        body.append(eng.text("sans_400", f"with {stars}", nx, 60, 14, muted))
        top, height = 82.0, 400.0
    else:
        body.append(eng.text("sans_600", num, 0, 64, 66, fg, tracking_em=-0.03))
        nx = eng.measure("sans_600", num, 66, tracking_em=-0.03) + 18
        body.append(eng.text("sans_500", "merged pull requests", nx, 34, 22, fg, tracking_em=-0.01))
        body.append(eng.text("sans_400", f"in {m['repos']} open-source projects with {stars}", nx, 60, 16, muted))
        kw = eng.measure("sans_400", FLAG_KEY, 13)
        body.append(dot(width - kw - 11, 30, 4, theme.marker))
        body.append(eng.text("sans_400", FLAG_KEY, width, 34.5, 13, muted, anchor="end"))
        top, height = 96.0, 340.0

    # Squarified treemap: one tile per project; the long tail shares one neutral tile.
    # Fold one more project into that tile until every tile has room for its name.
    gap = 5.0 if not compact else 4.0
    half = gap / 2
    ox, oy, ow, oh = -half, top - half, width + gap, height + gap
    scale = (ow * oh) / m["total"]
    repos = [r for g in m["groups"] for r in g["repos"]]
    small = sum(1 for r in repos if r["merged"] < TILE_MIN)
    probe = SvgTypeEngine(FONT_PATH)  # trial layouts must not add glyphs to this chart
    for folded in range(0 if small == 1 else small, len(repos) + 1):
        if folded == 1:
            continue  # a shared tile needs at least two projects
        tiles, tail = _tiles(repos, folded)
        boxes = [(rx + half, ry + half, rw - gap, rh - gap) for rx, ry, rw, rh in squarify([t["merged"] * scale for t in tiles], ox, oy, ow, oh)]
        if all(_tile_content(probe, theme, tile, *box) is not None for tile, box in zip(tiles, boxes)):
            break
    for tile, (x, y, w, h) in zip(tiles, boxes):
        gi = tile["group"]
        color = theme.muted if gi is None else theme.groups[gi]
        fill = "url(#gn)" if gi is None else f"url(#g{gi})"
        radius = 10 if min(w, h) >= 40 else 6
        body.append(rect(x, y, w, h, radius, fill, None, color, theme.stroke_alpha))
        body.extend(_tile_content(eng, theme, tile, x, y, w, h) or [])

    # Legend: group swatches with merged counts, flowing onto new rows as needed.
    size = 13.0
    row_h = 22.0
    ly = top + height + 30
    lx = 0.0
    items = [(theme.groups[g["index"]], g["name"], str(g["merged"])) for g in sorted(m["groups"], key=lambda g: -g["merged"])]
    if compact:
        items.append((None, FLAG_KEY, ""))
    for color, name, count in items:
        item_w = 17 + eng.measure("sans_500", name, size) + (6 + eng.measure("sans_400", count, size, tnum=True) if count else 0)
        if lx > 0 and lx + item_w > width:
            lx = 0.0
            ly += row_h
        if color is None:
            body.append(dot(lx + 5, ly - 4.5, 4, theme.marker))
            body.append(eng.text("sans_400", name, lx + 17, ly, size, muted))
        else:
            body.append(rect(lx, ly - 10, 10, 10, 3, color, None))
            body.append(eng.text("sans_500", name, lx + 17, ly, size, fg))
            body.append(eng.text("sans_400", count, lx + item_w - eng.measure("sans_400", count, size, tnum=True), ly, size, muted, tnum=True))
        lx += item_w + 22

    # The projects inside the shared tile, most-starred first.
    if tail:
        text = "More projects: " + ", ".join(r["label"] for r in tail)
        for line in eng.wrap_lines("sans_400", text, size, width, max_lines=3):
            ly += row_h if line else 0
            body.append(eng.text("sans_400", line, 0, ly, size, muted))

    grads = [
        f'    <linearGradient id="g{i}" x1="0" y1="0" x2="0" y2="1">'
        f'<stop offset="0" stop-color="{c}" stop-opacity="{theme.tile_alpha * 1.45:.3f}"/>'
        f'<stop offset="1" stop-color="{c}" stop-opacity="{theme.tile_alpha * 0.8:.3f}"/></linearGradient>'
        for i, c in list(enumerate(theme.groups)) + [("n", theme.muted)]
    ]
    return svg_doc(width, ly + 12, breadth_alt(m), body, eng, grads)


def _tile_content(eng: SvgTypeEngine, theme: Theme, repo: dict, x: float, y: float, w: float, h: float) -> list[str] | None:
    """A tile's name and count, or None when no name fits. Upright names win over rotated ones."""
    labels = [label for label in (repo["label"], repo.get("short")) if label]
    for rotated in (False, True):
        for label in labels:
            out = _named_tile(eng, theme, repo, label, x, y, w, h, rotated)
            if out is not None:
                return out
    return None


def _named_tile(eng: SvgTypeEngine, theme: Theme, repo: dict, label: str, x: float, y: float, w: float, h: float, rotated: bool) -> list[str] | None:
    out: list[str] = []
    fg, muted = theme.fg, theme.muted
    flag = repo["flagship"] > 0

    if w >= 150 and h >= 120:
        # Hero tile: name on top, large count at the bottom.
        pad = 14.0
        out.append(eng.text("sans_600", label, x + pad + 1, y + pad + 18, 16, fg))
        if flag:
            out.append(dot(x + w - pad - 4, y + pad + 12, 4, theme.marker))
        count = str(repo["merged"])
        out.append(eng.text("sans_600", count, x + pad - 1, y + h - pad - 4, 44, fg, tracking_em=-0.03))
        cw = eng.measure("sans_600", count, 44, tracking_em=-0.03)
        out.append(eng.text("sans_400", "merged", x + pad + cw + 8, y + h - pad - 5, 14, muted))
        return out

    pad = 11.0 if w >= 70 else 8.0
    room = w - 2 * pad - (10 if flag else 0)
    size = _fit(eng, "sans_600", label, (14, 13, 12), room) if h >= 40 else None
    if size is not None:
        if flag:
            out.append(dot(x + w - pad, y + pad + 1, 3.5, theme.marker))
        out.append(eng.text("sans_600", label, x + pad, y + pad + size, size, fg))
        if h >= 40 + size:
            line = f"{repo['merged']} merged"
            if eng.measure("sans_400", line, 12) > w - 2 * pad:
                line = str(repo["merged"])
            out.append(eng.text("sans_400", line, x + pad, y + pad + size + 18, 12, muted, tnum=True))
        return out

    words = label.split()
    if len(words) == 2 and h >= 64:
        wsize = next((sz for sz in (13, 12) if max(eng.measure("sans_600", wd, sz) for wd in words) <= room), None)
        if wsize is not None:
            # Two-word name that fits only when stacked.
            if flag:
                out.append(dot(x + w - pad, y + pad + 1, 3.5, theme.marker))
            for i, word in enumerate(words):
                out.append(eng.text("sans_600", word, x + pad, y + pad + wsize + i * (wsize + 3), wsize, fg))
            out.append(eng.text("sans_400", str(repo["merged"]), x + pad, y + pad + 2 * wsize + 21, 12, muted, tnum=True))
            return out

    vsize = _fit(eng, "sans_600", label, (14, 13, 12), h - 2 * pad - 34) if rotated and w >= 30 else None
    if vsize is not None:
        # Tall, narrow tile: count on top, flagship dot below it, name reading upward.
        out.append(eng.text("sans_500", str(repo["merged"]), x + w / 2, y + pad + 12, 12, muted, anchor="middle", tnum=True))
        if flag:
            out.append(dot(x + w / 2, y + pad + 26, 3.5, theme.marker))
        text = eng.text("sans_600", label, 0, 0, vsize, fg)
        out.append(f'  <g transform="translate({x + w / 2 + vsize * 0.36:.1f},{y + h - pad:.1f}) rotate(-90)">{text.strip()}</g>')
        return out
    return None


# ---------------------------------------------------------------- results


def results_alt(m: dict) -> str:
    parts = [f"{r['label']} #{r['number']}, {r['value']} {r['unit']}: {r['text']} ({r['note']})." for r in m["results"]]
    return "Measured results from four flagship pull requests. " + " ".join(parts)


def render_results(m: dict, theme: Theme, width: int) -> str:
    eng = SvgTypeEngine(FONT_PATH)
    body: list[str] = []
    fg, muted = theme.fg, theme.muted
    compact = width < DESKTOP

    body.append(eng.text("sans_600", "Measured results", 0, 26, 20 if compact else 22, fg, tracking_em=-0.01))
    sub = "Four flagship pull requests. Figures come from each pull request's description."
    sub_size = 13.0 if compact else 15.0
    lines = eng.wrap_lines("sans_400", sub, sub_size, width, max_lines=2)
    for i, line in enumerate(lines):
        body.append(eng.text("sans_400", line, 0, 50 + i * 19, sub_size, muted))

    cols = 1 if compact else 2
    gap = 12.0 if compact else 16.0
    top = 50 + (len(lines) - 1) * 19 + 26
    tw, th = (width - gap * (cols - 1)) / cols, 200.0
    for idx, res in enumerate(m["results"]):
        x = (idx % cols) * (tw + gap)
        y = top + (idx // cols) * (th + gap)
        body.extend(_result_tile(eng, theme, res, x, y, tw, th))

    rows = (len(m["results"]) + cols - 1) // cols
    return svg_doc(width, top + rows * th + (rows - 1) * gap + 2, results_alt(m), body, eng)


def _result_tile(eng: SvgTypeEngine, theme: Theme, res: dict, x: float, y: float, tw: float, th: float) -> list[str]:
    fg, muted = theme.fg, theme.muted
    pad = 22.0
    inner = tw - 2 * pad
    out = [rect(x + 0.5, y + 0.5, tw - 1, th - 1, 16, theme.panel, theme.panel_alpha, theme.panel, theme.panel_stroke_alpha)]
    out.append(dot(x + pad + 4, y + 29.5, 4, theme.groups[res["group"]]))
    out.append(eng.text("sans_500", f"{res['label']} \u00b7 #{res['number']}", x + pad + 15, y + 34, 13, muted))

    out.append(eng.text("sans_600", res["value"], x + pad - 2, y + 90, 52, fg, tracking_em=-0.03))
    vw = eng.measure("sans_600", res["value"], 52, tracking_em=-0.03)
    out.append(eng.text("sans_500", res["unit"], x + pad + vw + 10, y + 89, 17, muted))

    size = _fit(eng, "sans_400", res["text"], (15, 14, 13), inner)
    if size is None:
        raise ValueError(f"Result text does not fit its tile: {res['text']!r}")
    out.append(eng.text("sans_400", res["text"], x + pad, y + 117, size, fg))
    note_size = _fit(eng, "sans_400", res["note"], (12.5, 12), inner)
    if note_size is None:
        raise ValueError(f"Result note does not fit its tile: {res['note']!r}")
    out.append(eng.text("sans_400", res["note"], x + pad, y + 137, note_size, muted))

    label_w, val_w = 52.0, 72.0
    bx = x + pad + label_w
    bw = inner - label_w - val_w
    b_val = res["before"][0]
    rows = (
        ("Before", res["before"], muted, theme.track_alpha * 1.6, "sans_400", muted),
        ("After", res["after"], theme.accent, None, "sans_600", fg),
    )
    for row, (lab, (val, vlab), color, alpha, face, ink) in enumerate(rows):
        base = y + 166 + row * 20
        out.append(eng.text("sans_400", lab, x + pad, base, 12, muted))
        out.append(rect(bx, base - 7, bw, 6, 3, muted, theme.track_alpha * 0.45))
        if val > 0:
            out.append(rect(bx, base - 7, max(bw * val / b_val, 6), 6, 3, color, alpha))
        out.append(eng.text(face, vlab, x + tw - pad, base, 13, ink, anchor="end", tnum=True))
    return out
