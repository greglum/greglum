"""Render dual-theme Kuroform v0.4.0 BI storytelling SVGs for greglum/greglum.

Produces two complementary 840px editorial graphics (each in Kuroform Slate Dark
and Kuroform Oceanic Warm Paper Light), using HarfBuzz-shaped vector glyphs from
Kuroform Sans (Instrument Sans) and Kuroform Text (Source Serif 4).

Palette colors are verified CVD-safe (0 failing pairs across normal vision,
protanopia, deuteranopia, and tritanopia) via refine-dataviz palette_check.py.
"""

from __future__ import annotations

import html
from datetime import date, datetime, timedelta

from svg_type import SvgTypeEngine

THEMES = {
    "dark": {
        "sheet": "#131b20",
        "sheet_border": "#2a3a43",
        "surface": "#1c272e",
        "surface_border": "#3c4f5a",
        "divider": "#24323b",
        "track": "#0e1519",
        "grid": "#1e2b33",
        "fg": "#e5eef2",
        "muted": "#a8bac4",
        "primary": "#6cd6cc",
        "blue": "#3b82b6",
        "warm": "#e7a36f",
        "neutral": "#637885",
        "area_opacity": "0.14",
    },
    "light": {
        "sheet": "#f7f5ed",
        "sheet_border": "#d7deda",
        "surface": "#fbfdfc",
        "surface_border": "#c8d5db",
        "divider": "#dce5e9",
        "track": "#e6ece9",
        "grid": "#e3e8e4",
        "fg": "#112923",
        "muted": "#435e55",
        "primary": "#176359",
        "blue": "#3a7da8",
        "warm": "#904311",
        "neutral": "#627b73",
        "area_opacity": "0.11",
    },
}


def fmt_k(num: int) -> str:
    if num >= 1_000:
        return f"{num / 1000:.1f}k"
    return str(num)


def esc(text: str) -> str:
    return html.escape(text, quote=True)


def _header_bar(t: SvgTypeEngine, c: dict[str, str], w: int, tick_color: str) -> list[str]:
    return [
        f'  <line x1="36" y1="30.5" x2="{w - 36}" y2="30.5" stroke="{c["divider"]}" stroke-width="1"/>',
        f'  <rect x="36" y="29" width="28" height="3" rx="1.5" fill="{tick_color}"/>',
    ]


def _footer_bar(t: SvgTypeEngine, c: dict[str, str], w: int, line_y: float, left_label: str, updated_date: str) -> list[str]:
    y = line_y + 18.5
    return [
        f'  <line x1="36" y1="{line_y:.1f}" x2="{w - 36}" y2="{line_y:.1f}" stroke="{c["divider"]}" stroke-width="1"/>',
        f'  <path d="M41.5 {y - 8.5:.1f} L46.5 {y - 3.5:.1f} L41.5 {y + 1.5:.1f} L36.5 {y - 3.5:.1f} Z" fill="{c["primary"]}"/>',
        t.text("sans_400", left_label, 54.0, y, 10.5, c["muted"]),
        t.text("sans_400", f"Updated {updated_date} UTC", w - 36, y, 10.5, c["muted"], anchor="end", tnum=True),
    ]


def render_overview_svg(
    metrics: dict,
    cfg: dict,
    flagship_count: int,
    t: SvgTypeEngine,
    theme_name: str,
    updated_date: str,
) -> str:
    c = THEMES[theme_name]
    w, h = 840, 508
    t.reset_defs()

    body: list[str] = []
    defs_extra: list[str] = []

    body.append(
        f'  <rect x="0.5" y="0.5" width="{w - 1}" height="{h - 1}" rx="20" '
        f'fill="{c["sheet"]}" stroke="{c["sheet_border"]}" stroke-width="1"/>'
    )
    body.extend(_header_bar(t, c, w, c["primary"]))

    # Masthead: story-first display title in Kuroform Sans, italic lead in Kuroform Text.
    headline = f'{metrics["total_merged"]} merged PRs across {metrics["total_repos"]} open-source repositories'
    meta_right = f'{metrics["date_span"]} \u00b7 Public merges only'
    meta_w = t.measure("sans_400", meta_right, 11.0, tnum=True)
    headline_fit = t.truncate_to_width("sans_600", headline, 21.5, w - 72 - meta_w - 20, tracking_em=-0.025)
    body.append(t.text("sans_600", headline_fit, 36.0, 61.0, 21.5, c["fg"], tracking_em=-0.025))
    body.append(t.text("sans_400", meta_right, w - 36, 60.0, 11.0, c["muted"], anchor="end", tnum=True))
    lead = "Public upstream engineering across vector storage, data lakehouses, AI tooling, R, and Apple platforms."
    body.append(t.text("serif_italic_400", lead, 36.0, 84.0, 13.0, c["muted"]))
    body.append(f'  <line x1="36" y1="101.5" x2="{w - 36}" y2="101.5" stroke="{c["divider"]}" stroke-width="1"/>')

    # Asymmetric unboxed KPI strip with hairline vertical dividers.
    kpis = [
        (36.0, str(metrics["total_merged"]), 40.0, "sans_600", c["fg"], "Merged upstream PRs", f'{metrics["merged_30d"]} in last 30 days', c["primary"]),
        (274.0, str(metrics["total_repos"]), 30.0, "sans_500", c["fg"], "Public repositories", f'{fmt_k(metrics["combined_stars"])} combined stars', c["muted"]),
        (454.0, f'+{fmt_k(metrics["total_additions"])}', 30.0, "sans_500", c["fg"], "Lines shipped", f'{metrics["total_files"]:,} files changed', c["muted"]),
        (634.0, str(flagship_count), 30.0, "sans_500", c["warm"], "Flagship PRs shipped", "APIs, security, perf & core", c["muted"]),
    ]
    for div_x in (254.5, 434.5, 614.5):
        body.append(f'  <line x1="{div_x:.1f}" y1="116" x2="{div_x:.1f}" y2="188" stroke="{c["divider"]}" stroke-width="1"/>')
    for kx, val, sz, face, col, lbl, sub, sub_col in kpis:
        body.append(t.text(face, val, kx, 151.0, sz, col, tracking_em=-0.025, tnum=True))
        body.append(t.text("sans_500", lbl, kx, 171.0, 11.5, c["fg"]))
        body.append(t.text("sans_400", sub, kx, 186.5, 11.0, sub_col, tnum=True))

    body.append(f'  <line x1="36" y1="204.5" x2="{w - 36}" y2="204.5" stroke="{c["divider"]}" stroke-width="1"/>')
    body.append(f'  <line x1="496.5" y1="220" x2="496.5" y2="458" stroke="{c["divider"]}" stroke-width="1"/>')

    # Left column: top 8 repositories (single-tone volume bars + lines added).
    body.append(t.text("sans_600", "Contributions by repository", 36.0, 230.0, 12.5, c["fg"], tracking_em=-0.01))
    body.append(t.text("sans_400", "PRs \u00b7 lines added", 478.0, 230.0, 10.5, c["muted"], anchor="end"))

    top_repos = metrics["repos"][:8]
    max_merged = max((r["merged"] for r in top_repos), default=1)
    bar_x, bar_max_w = 214.0, 166.0
    for idx, row in enumerate(top_repos):
        ry = 258.0 + idx * 24.5
        fill_w = max(5.0, (row["merged"] / max_merged) * bar_max_w)
        rname = t.truncate_to_width("sans_500", row["repo"], 11.5, 168.0)
        body.append(t.text("sans_500", rname, 36.0, ry, 11.5, c["fg"]))
        body.append(f'  <rect x="{bar_x:.0f}" y="{ry - 7.5:.1f}" width="{bar_max_w:.0f}" height="7" rx="2" fill="{c["track"]}"/>')
        body.append(f'  <rect x="{bar_x:.0f}" y="{ry - 7.5:.1f}" width="{fill_w:.1f}" height="7" rx="2" fill="{c["primary"]}"/>')
        body.append(t.text("sans_600", str(row["merged"]), 420.0, ry, 11.5, c["fg"], anchor="end", tnum=True))
        body.append(t.text("sans_400", f'+{fmt_k(row["additions"])}', 478.0, ry, 10.5, c["muted"], anchor="end", tnum=True))

    rem_repos = metrics["repos"][8:]
    rem = len(rem_repos)
    if rem > 0:
        seen_orgs: list[str] = []
        for r in sorted(rem_repos, key=lambda x: (-x["stars"], -x["merged"], x["repo"])):
            org = r["repo"].split("/", 1)[0]
            if org not in seen_orgs:
                seen_orgs.append(org)
        shown = seen_orgs[:4]
        suffix = " & others" if len(seen_orgs) > 4 else ""
        r_word = "repository" if rem == 1 else "repositories"
        more_txt = f"+{rem} more {r_word} \u00b7 {', '.join(shown)}{suffix}"
        body.append(t.text("serif_italic_400", t.truncate_to_width("serif_italic_400", more_txt, 11.0, 442.0), 36.0, 454.0, 11.0, c["muted"]))

    # Right top: dynamic engineering domains.
    total_domains = len(metrics["domains"])
    domains = metrics["domains"][:5]
    d_word = "domain" if total_domains == 1 else "domains"
    dom_hdr = (
        f'{metrics["total_repos"]} repos \u00b7 top 5 of {total_domains} domains'
        if total_domains > 5
        else f'{metrics["total_repos"]} repos in {total_domains} {d_word}'
    )
    body.append(t.text("sans_600", "Ecosystem breadth", 516.0, 230.0, 12.5, c["fg"], tracking_em=-0.01))
    body.append(t.text("sans_400", dom_hdr, 804.0, 230.0, 10.5, c["muted"], anchor="end", tnum=True))

    max_dom = max((d["merged"] for d in domains), default=1)
    dom_w = 288.0
    for idx, dom in enumerate(domains):
        dy = 254.0 + idx * 26.5
        fill_w = max(5.0, (dom["merged"] / max_dom) * dom_w)
        r_word = "repo" if dom["repos"] == 1 else "repos"
        meta = f'{dom["repos"]} {r_word} \u00b7 {dom["merged"]} PRs'
        body.append(t.text("sans_500", dom["name"], 516.0, dy, 11.0, c["fg"]))
        body.append(t.text("sans_400", meta, 804.0, dy, 10.5, c["muted"], anchor="end", tnum=True))
        body.append(f'  <rect x="516" y="{dy + 5.5:.1f}" width="{dom_w:.0f}" height="5" rx="2" fill="{c["track"]}"/>')
        body.append(f'  <rect x="516" y="{dy + 5.5:.1f}" width="{fill_w:.1f}" height="5" rx="2" fill="{c["blue"]}"/>')

    # Right bottom: 4-tone CVD-safe language strip + 6 named counts below.
    body.append(f'  <line x1="516" y1="383.5" x2="804" y2="383.5" stroke="{c["divider"]}" stroke-width="1"/>')
    body.append(t.text("sans_600", "Languages & surfaces", 516.0, 403.0, 12.5, c["fg"], tracking_em=-0.01))
    body.append(t.text("sans_400", "by PR scope & repo", 804.0, 403.0, 10.5, c["muted"], anchor="end"))

    lang_groups = metrics["language_strip"]
    strip_colors = [c["primary"], c["blue"], c["warm"], c["neutral"]]
    total_lang = max(sum(g["count"] for g in lang_groups), 1)
    defs_extra.append('    <clipPath id="lang-strip"><rect x="516" y="413" width="288" height="9" rx="2"/></clipPath>')
    body.append('  <g clip-path="url(#lang-strip)">')
    sx = 516.0
    for idx, grp in enumerate(lang_groups):
        sw = (grp["count"] / total_lang) * 288.0
        col = strip_colors[idx % len(strip_colors)]
        body.append(f'    <rect x="{sx:.2f}" y="413" width="{sw:.2f}" height="9" fill="{col}"/>')
        if idx < len(lang_groups) - 1:
            body.append(f'    <rect x="{sx + sw - 0.75:.2f}" y="413" width="1.5" height="9" fill="{c["sheet"]}"/>')
        sx += sw
    body.append("  </g>")

    lang_legend = metrics["language_legend"][:6]
    color_by_lbl = {
        "Python": c["primary"],
        "Rust": c["blue"],
        "TypeScript": c["warm"],
    }
    for idx, entry in enumerate(lang_legend):
        col_i = idx % 3
        row_i = idx // 3
        lx = 516.0 + col_i * 98.0
        ly = 439.0 + row_i * 16.5
        dot_col = color_by_lbl.get(entry["name"], c["neutral"])
        body.append(f'  <rect x="{lx:.1f}" y="{ly - 6.5:.1f}" width="6" height="6" rx="1.5" fill="{dot_col}"/>')
        label = f'{entry["name"]} {entry["count"]}'
        body.append(t.text("sans_400", label, lx + 10.0, ly, 10.5, c["muted"], tnum=True))

    body.extend(_footer_bar(t, c, w, 469.5, "greglum.com", updated_date))

    desc = (
        f'{metrics["total_merged"]} merged public upstream pull requests across {metrics["total_repos"]} repositories '
        f'({fmt_k(metrics["combined_stars"])} combined stars, +{fmt_k(metrics["total_additions"])} lines added, '
        f'{flagship_count} flagship feature, security, and performance PRs). Updated {updated_date} UTC.'
    )
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" '
        f'role="img" aria-labelledby="ov-title ov-desc">',
        '  <title id="ov-title">Greg Lum open-source overview</title>',
        f'  <desc id="ov-desc">{esc(desc)}</desc>',
        "  <defs>",
        *defs_extra,
        *t.defs_xml(),
        "  </defs>",
        *body,
        "</svg>",
        "",
    ]
    return "\n".join(parts)


def _compute_daily_ramp(prs: list[dict], start_day: date, end_day: date) -> tuple[list[date], list[tuple[date, int, int]]]:
    prior_dates: list[date] = []
    counts: dict[date, int] = {}
    for pr in prs:
        d = datetime.fromisoformat(pr["mergedAt"].replace("Z", "+00:00")).date()
        if d < start_day:
            prior_dates.append(d)
        elif d <= end_day:
            counts[d] = counts.get(d, 0) + 1
    series: list[tuple[date, int, int]] = []
    cum = len(prior_dates)
    cur = start_day
    while cur <= end_day:
        day_n = counts.get(cur, 0)
        cum += day_n
        series.append((cur, day_n, cum))
        cur += timedelta(days=1)
    return prior_dates, series


def render_story_svg(
    metrics: dict,
    cfg: dict,
    t: SvgTypeEngine,
    theme_name: str,
    updated_date: str,
) -> str:
    c = THEMES[theme_name]
    w, h = 840, 476
    t.reset_defs()
    body: list[str] = []

    body.append(
        f'  <rect x="0.5" y="0.5" width="{w - 1}" height="{h - 1}" rx="20" '
        f'fill="{c["sheet"]}" stroke="{c["sheet_border"]}" stroke-width="1"/>'
    )
    body.extend(_header_bar(t, c, w, c["warm"]))

    body.append(t.text("sans_600", "Flagship engineering outcomes and shipping velocity", 36.0, 61.0, 21.0, c["fg"], tracking_em=-0.025))
    body.append(
        t.text(
            "serif_italic_400",
            "Security architecture, cross-layer runtime performance, and multi-language SDKs shipped upstream.",
            36.0, 83.0, 13.0, c["muted"],
        )
    )

    # Top showcase panel: 4 flagship pillars (flat Kuroform card, vertical hairlines, zero nested boxes).
    body.append(
        f'  <rect x="36.5" y="99.5" width="767" height="122" rx="12" '
        f'fill="{c["surface"]}" stroke="{c["surface_border"]}" stroke-width="1"/>'
    )
    body.append(t.text("sans_600", "Flagship merged contributions", 52.0, 120.5, 11.5, c["fg"]))
    body.append(t.text("sans_400", "New APIs, security, perf & cross-layer fixes \u00b7 links below", 788.0, 120.5, 10.5, c["muted"], anchor="end"))
    body.append(f'  <line x1="52" y1="130.5" x2="788" y2="130.5" stroke="{c["divider"]}" stroke-width="1"/>')

    pillars = cfg["flagship_pillars"][:4]
    col_w = (767.0) / 4.0
    for idx, pil in enumerate(pillars):
        cx = 52.0 + idx * col_w
        if idx > 0:
            dx = 36.5 + idx * col_w
            body.append(f'  <line x1="{dx:.2f}" y1="142" x2="{dx:.2f}" y2="207" stroke="{c["divider"]}" stroke-width="1"/>')
        body.append(f'  <circle cx="{cx + 3.0:.1f}" cy="146.5" r="3" fill="{c["warm"]}"/>')
        body.append(t.text("sans_500", pil["tag"], cx + 10.5, 150.0, 10.5, c["warm"], tnum=True))
        body.append(t.text("sans_600", pil["title"], cx, 169.5, 12.5, c["fg"], tracking_em=-0.01))
        for li, line in enumerate(t.wrap_lines("serif_400", pil["receipt"], 11.0, col_w - 30.0, max_lines=2)):
            body.append(t.text("serif_400", line, cx, 187.5 + li * 15.0, 11.0, c["muted"]))

    # Bottom analytical split: Cumulative Velocity + Lollipop Engineering Focus Mix.
    body.append(f'  <line x1="498.5" y1="242" x2="498.5" y2="424" stroke="{c["divider"]}" stroke-width="1"/>')

    body.append(t.text("sans_600", "Cumulative merged PRs", 36.0, 255.0, 12.5, c["fg"], tracking_em=-0.01))
    last_dt = datetime.fromisoformat(metrics["latest_prs"][0]["mergedAt"].replace("Z", "+00:00")).date()
    window_days = int(cfg.get("ramp_window_days") or 60)
    rolling_start = last_dt - timedelta(days=window_days)
    cfg_start = date.fromisoformat(cfg["ramp_start_date"]) if cfg.get("ramp_start_date") else rolling_start
    start_dt = max(cfg_start, rolling_start)
    if last_dt < start_dt:
        start_dt = last_dt - timedelta(days=25)
    prior_dates, series = _compute_daily_ramp(metrics["all_prs"], start_dt, last_dt)
    prior = len(prior_dates)
    date_lbl = f'{start_dt.strftime("%b %d")} to {last_dt.strftime("%b %d, %Y")}'
    date_lbl_w = t.measure("sans_400", date_lbl, 10.0, tnum=True)
    body.append(t.text("sans_400", date_lbl, 478.0, 255.0, 10.0, c["muted"], anchor="end", tnum=True))
    leg_txt = "Daily merges"
    leg_w = t.measure("sans_400", leg_txt, 10.0)
    leg_x = 478.0 - date_lbl_w - 14.0 - leg_w
    body.append(f'  <rect x="{leg_x - 9.0:.1f}" y="248.5" width="5" height="7" rx="1" fill="{c["blue"]}" fill-opacity="0.48"/>')
    body.append(t.text("sans_400", leg_txt, leg_x, 255.0, 10.0, c["muted"]))

    px0, px1 = 66.0, 474.0
    py0, py1 = 278.0, 404.0  # y0=top, y1=baseline
    max_cum = max(metrics["total_merged"], 100)
    if max_cum <= 350:
        step = 100
    elif max_cum <= 700:
        step = 200
    elif max_cum <= 1400:
        step = 250
    else:
        step = 500
    half = max(step // 2, 50)
    y_top = ((int(max_cum * 1.08) + half - 1) // half) * half
    ticks = list(range(0, y_top + 1, step))
    if ticks[-1] == y_top and y_top - max_cum < step * 0.25:
        y_top += half

    span = max((last_dt - start_dt).days, 1)

    def x_for(d: date) -> float:
        return px0 + ((d - start_dt).days / span) * (px1 - px0)

    def y_for(val: float) -> float:
        return py1 - (val / y_top) * (py1 - py0)

    # Horizontal gridlines scaled dynamically to y_top.
    for tv in ticks:
        ty = y_for(tv)
        stroke = c["surface_border"] if tv == 0 else c["grid"]
        body.append(f'  <line x1="{px0:.1f}" y1="{ty:.1f}" x2="{px1:.1f}" y2="{ty:.1f}" stroke="{stroke}" stroke-width="1"/>')
        body.append(t.text("sans_400", str(tv), px0 - 8.0, ty + 3.5, 10.0, c["muted"], anchor="end", tnum=True))

    # Daily merge bars on the shared cumulative y-axis (daily <= cumulative always holds).
    bar_w = 4.0 if span <= 35 else max(2.0, min(4.0, (px1 - px0) / (span * 1.8)))
    for d, dn, _cm in series:
        if dn <= 0:
            continue
        sx = x_for(d)
        stem_y = y_for(dn)
        stem_h = max(2.0, py1 - stem_y)
        body.append(f'  <rect x="{sx - bar_w / 2.0:.2f}" y="{py1 - stem_h:.2f}" width="{bar_w:.2f}" height="{stem_h:.2f}" rx="1" fill="{c["blue"]}" fill-opacity="0.48"/>')

    # Cumulative step/line path + subtle area fill.
    pts = [(x_for(d), y_for(cm)) for d, _dn, cm in series]
    line_d = "M " + " L ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
    area_d = f"M {pts[0][0]:.1f},{py1:.1f} L " + " L ".join(f"{x:.1f},{y:.1f}" for x, y in pts) + f" L {pts[-1][0]:.1f},{py1:.1f} Z"
    body.append(f'  <path d="{area_d}" fill="{c["primary"]}" fill-opacity="{c["area_opacity"]}"/>')
    body.append(f'  <path d="{line_d}" fill="none" stroke="{c["primary"]}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>')

    # X-axis labels: endpoints plus interior ticks clear of endpoints.
    tick_step = 7 if span <= 35 else 14
    min_edge_gap = 4 if span <= 35 else 8
    label_dates: list[date] = [start_dt]
    cur_tick = start_dt + timedelta(days=tick_step)
    while cur_tick < last_dt:
        if (cur_tick - start_dt).days >= min_edge_gap and (last_dt - cur_tick).days >= min_edge_gap:
            label_dates.append(cur_tick)
        cur_tick += timedelta(days=tick_step)
    if last_dt != start_dt:
        label_dates.append(last_dt)
    for ld in label_dates:
        lx = x_for(ld)
        anchor = "start" if ld == start_dt else ("end" if ld == last_dt else "middle")
        body.append(t.text("sans_400", ld.strftime("%b %d"), lx, py1 + 16.0, 10.0, c["muted"], anchor=anchor, tnum=True))

    if prior > 0:
        p_min, p_max = min(prior_dates), max(prior_dates)
        if (p_min.year, p_min.month) == (p_max.year, p_max.month):
            prior_span = p_min.strftime("%b")
        elif p_min.year == p_max.year:
            prior_span = f"{p_min.strftime('%b')} to {p_max.strftime('%b')}"
        else:
            prior_span = f"{p_min.strftime('%b %Y')} to {p_max.strftime('%b %Y')}"
        p_word = "merge" if prior == 1 else "merges"
        body.append(t.text("serif_italic_400", f"{prior} prior {p_word} ({prior_span})", px0 + 4.0, py1 - 12.0, 10.0, c["muted"]))

    # Config-driven FT-style milestone callouts in the open upper-left canvas with leader lines.
    cum_by_day = {d: cm for d, _dn, cm in series}
    milestones = [
        (date.fromisoformat(m["date"]), str(m["label"]))
        for m in cfg.get("velocity_milestones") or []
    ]
    milestones = [(md, lbl) for md, lbl in milestones if md in cum_by_day]
    milestones.sort(key=lambda item: item[0], reverse=True)
    for idx, (md, mtext) in enumerate(milestones):
        label_y = py0 + 14.0 + idx * 24.0
        mx = x_for(md)
        my = y_for(cum_by_day[md])
        body.append(f'  <line x1="{mx:.1f}" y1="{my:.1f}" x2="{mx:.1f}" y2="{label_y - 3.5:.1f}" stroke="{c["surface_border"]}" stroke-width="1" stroke-dasharray="2,2"/>')
        text_x = mx - 8.0
        body.append(f'  <line x1="{text_x + 2.0:.1f}" y1="{label_y - 3.5:.1f}" x2="{mx:.1f}" y2="{label_y - 3.5:.1f}" stroke="{c["surface_border"]}" stroke-width="1"/>')
        body.append(f'  <circle cx="{mx:.1f}" cy="{my:.1f}" r="3.5" fill="{c["warm"]}" stroke="{c["sheet"]}" stroke-width="1.5"/>')
        body.append(t.text("serif_italic_400", mtext, text_x, label_y, 10.5, c["fg"], anchor="end"))

    # Bottom-right: Ranked lollipop chart scaled 0-100% against total_focus.
    focus_rows = metrics["focus_mix"][:5]
    total_focus = max(sum(f["count"] for f in focus_rows), 1)
    body.append(t.text("sans_600", "Engineering focus mix", 518.0, 255.0, 12.5, c["fg"], tracking_em=-0.01))
    body.append(t.text("sans_400", f"all {total_focus} PRs", 804.0, 255.0, 10.0, c["muted"], anchor="end", tnum=True))

    track_w = 286.0
    for idx, frow in enumerate(focus_rows):
        fy = 286.0 + idx * 30.0
        pct = round((frow["count"] / total_focus) * 100)
        body.append(t.text("sans_500", frow["name"], 518.0, fy, 11.5, c["fg"]))
        body.append(t.text("sans_400", f'{frow["count"]} \u00b7 {pct}%', 804.0, fy, 10.5, c["muted"], anchor="end", tnum=True))
        cx = 518.0 + max(4.5, (frow["count"] / total_focus) * (track_w - 6.0))
        body.append(f'  <rect x="518" y="{fy + 9.0:.1f}" width="{track_w:.0f}" height="2" rx="1" fill="{c["divider"]}"/>')
        if cx > 522.5:
            body.append(f'  <rect x="518" y="{fy + 9.0:.1f}" width="{cx - 518.0:.1f}" height="2" rx="1" fill="{c["primary"]}"/>')
        body.append(f'  <circle cx="{cx:.1f}" cy="{fy + 10.0:.1f}" r="4.5" fill="{c["primary"]}" stroke="{c["sheet"]}" stroke-width="1.5"/>')

    body.extend(_footer_bar(t, c, w, 439.5, "Styled with Kuroform v0.4.0 \u00b7 Instrument Sans + Source Serif 4", updated_date))

    desc = (
        "Flagship merged upstream pull requests across Unity Catalog, LanceDB, T3 Code, and Lance, "
        f"plus cumulative shipping cadence and engineering focus mix through {updated_date} UTC."
    )
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" '
        f'role="img" aria-labelledby="st-title st-desc">',
        '  <title id="st-title">Flagship engineering outcomes and shipping velocity</title>',
        f'  <desc id="st-desc">{esc(desc)}</desc>',
        "  <defs>",
        *t.defs_xml(),
        "  </defs>",
        *body,
        "</svg>",
        "",
    ]
    return "\n".join(parts)
