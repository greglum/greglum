#!/usr/bin/env python3
"""Generate the Kuroform-styled GitHub profile README and dual-theme SVGs for greglum.

Reads only allowlisted public merged upstream pull requests (from live GitHub GraphQL
via `gh api graphql` or an exported public story JSON file). Private operational
metadata, numeric scores, and internal grading labels are never written to outputs.
"""

from __future__ import annotations

import argparse
import html
import json
import pathlib
import re
import subprocess
from collections import Counter
from datetime import date, datetime, timedelta, timezone

ROOT = pathlib.Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "profile_config.json"
FONT_OUTLINES_PATH = ROOT / "assets" / "font" / "shelfwake-outlines.json"
ASSETS_DIR = ROOT / "assets"
README_PATH = ROOT / "README.md"

MERGED_GQL = """query($q: String!, $cursor: String) {
  search(query: $q, type: ISSUE, first: 100, after: $cursor) {
    issueCount
    pageInfo { hasNextPage endCursor }
    nodes {
      ... on PullRequest {
        number title url createdAt mergedAt additions deletions changedFiles
        repository { nameWithOwner stargazerCount description primaryLanguage { name } }
      }
    }
  }
}"""

IMPACT_TIER_MAP = {"core": "Core", "high-value": "High value"}

FONT_SANS = '-apple-system, BlinkMacSystemFont, "Segoe UI", "Noto Sans", Helvetica, Arial, sans-serif'
FONT_MONO = 'ui-monospace, SFMono-Regular, "SF Mono", Menlo, Consolas, "Liberation Mono", monospace'

# Kuroform Slate (dark, active T3 Code theme) and Kuroform Oceanic Warm Paper (light).
# Impact series verified CVD-safe via refine-dataviz palette_check.py (0 failing pairs).
THEMES = {
    "dark": {
        "sheet": "#131b20", "sheet_border": "#2a3a43",
        "surface": "#1c272e", "surface_border": "#3c4f5a",
        "divider": "#24323b", "track": "#0e1519",
        "fg": "#e5eef2", "muted": "#a8bac4", "accent": "#6cd6cc",
        "core": "#f5c451", "core_bg": "#3a3d33",
        "high": "#98cdf5", "high_bg": "#2d3e4a", "other": "#6a7f8c",
    },
    "light": {
        "sheet": "#f7f5ed", "sheet_border": "#d7deda",
        "surface": "#fbfdfc", "surface_border": "#c8d5db",
        "divider": "#dce5e9", "track": "#e6ece9",
        "fg": "#17252b", "muted": "#445a64", "accent": "#176359",
        "core": "#904311", "core_bg": "#f3dfd0",
        "high": "#175183", "high_bg": "#dfe8ef", "other": "#627b73",
    },
}

SHELFWAKE_SPACE = 275
SHELFWAKE_KERN = {
    ("O", "p"): -14, ("r", "a"): -9, ("r", "e"): -12, ("r", "o"): -10,
    ("r", "c"): -8, ("w", "o"): -14, ("r", "k"): -6, ("T", "o"): -60,
    ("T", "a"): -61, ("T", "e"): -56, ("V", "o"): -42, ("W", "o"): -33,
    ("Y", "o"): -56, ("F", "o"): -28, ("P", "o"): -23, ("k", "o"): -10,
}


def load_shelfwake(path: pathlib.Path = FONT_OUTLINES_PATH) -> dict[str, list]:
    return json.loads(path.read_text(encoding="utf-8"))


def measure_shelfwake(outlines: dict[str, list], text: str, size: float) -> float:
    scale = size / 1000.0
    units = 0.0
    prev: str | None = None
    for ch in text:
        if prev is not None:
            units += SHELFWAKE_KERN.get((prev, ch), 0)
        if ch == " ":
            units += SHELFWAKE_SPACE
        elif ch in outlines:
            units += float(outlines[ch][0])
        else:
            raise ValueError(f"Unsupported Shelfwake Title glyph: {ch!r}")
        prev = ch
    return units * scale


def render_shelfwake_text(
    outlines: dict[str, list], text: str, x: float, y: float, size: float, fill: str
) -> str:
    scale = size / 1000.0
    cursor = x
    prev: str | None = None
    paths: list[str] = []
    for ch in text:
        if prev is not None:
            cursor += SHELFWAKE_KERN.get((prev, ch), 0) * scale
        if ch == " ":
            cursor += SHELFWAKE_SPACE * scale
        else:
            adv, path_d = outlines[ch]
            if path_d:
                paths.append(
                    f'    <path d="{path_d}" transform="translate({cursor:.2f},{y:.2f}) '
                    f'scale({scale:.5f},{-scale:.5f})" fill="{fill}" fill-rule="evenodd"/>'
                )
            cursor += float(adv) * scale
        prev = ch
    return '  <g aria-hidden="true">\n' + "\n".join(paths) + "\n  </g>"


def gh_json(args: list[str]) -> dict:
    proc = subprocess.run(["gh", *args], check=True, capture_output=True, text=True)
    return json.loads(proc.stdout)


def _node_to_pr(node: dict) -> dict | None:
    if not isinstance(node, dict) or not node.get("mergedAt"):
        return None
    repo_obj = node.get("repository") or {}
    repo = str(repo_obj.get("nameWithOwner") or "")
    if not repo:
        return None
    lang = (repo_obj.get("primaryLanguage") or {}).get("name") or ""
    title = str(node.get("title") or "").strip()
    return {
        "repo": repo, "number": int(node["number"]), "title": title,
        "url": str(node.get("url") or ""), "createdAt": str(node.get("createdAt") or ""),
        "mergedAt": str(node["mergedAt"]),
        "additions": int(node.get("additions") or 0), "deletions": int(node.get("deletions") or 0),
        "changedFiles": int(node.get("changedFiles") or 0),
        "stars": int(repo_obj.get("stargazerCount") or 0),
        "language": lang,
    }


def _graphql_search_page(query: str, cursor: str | None = None) -> dict:
    cmd = ["api", "graphql", "-f", f"query={MERGED_GQL}", "-f", f"q={query}"]
    if cursor:
        cmd.extend(["-f", f"cursor={cursor}"])
    data = gh_json(cmd)
    if data.get("errors"):
        raise RuntimeError(f"GitHub GraphQL returned errors for {query!r}: {data['errors']}")
    search = (data.get("data") or {}).get("search")
    if not isinstance(search, dict):
        raise RuntimeError(f"Unexpected GitHub GraphQL response for {query!r}")
    return search


def _drain_pages(query: str, first: dict, seen: dict[tuple[str, int], dict]) -> None:
    page = first
    while True:
        for node in page.get("nodes") or []:
            pr = _node_to_pr(node)
            if pr is not None:
                seen[(pr["repo"].lower(), pr["number"])] = pr
        info = page.get("pageInfo") or {}
        if not info.get("hasNextPage"):
            break
        cursor = info.get("endCursor")
        if not cursor:
            raise RuntimeError(f"GraphQL pageInfo missing endCursor for {query!r}")
        page = _graphql_search_page(query, cursor=cursor)


def _fetch_window(base_q: str, start: date, end: date, seen: dict[tuple[str, int], dict]) -> None:
    window_q = f"{base_q} merged:{start.isoformat()}..{end.isoformat()}"
    first = _graphql_search_page(window_q)
    if int(first.get("issueCount") or 0) > 900:
        if start >= end:
            raise RuntimeError(f"More than 900 merged PRs on {start.isoformat()}; refine query.")
        mid = start + timedelta(days=(end - start).days // 2)
        _fetch_window(base_q, start, mid, seen)
        _fetch_window(base_q, mid + timedelta(days=1), end, seen)
        return
    _drain_pages(window_q, first, seen)


def fetch_live_prs(user: str) -> list[dict]:
    base_q = f"is:pr is:merged is:public author:{user} -user:{user}"
    seen: dict[tuple[str, int], dict] = {}
    first = _graphql_search_page(base_q)
    if int(first.get("issueCount") or 0) <= 900:
        _drain_pages(base_q, first, seen)
    else:
        _fetch_window(base_q, date(2015, 1, 1), datetime.now(timezone.utc).date() + timedelta(days=1), seen)
    return list(seen.values())


def load_story_prs(story_path: pathlib.Path, user: str) -> list[dict]:
    raw = json.loads(story_path.read_text(encoding="utf-8"))
    repo_meta = {r["repo"]: r for r in raw.get("repos") or []}
    own_prefix = f"{user.lower()}/"
    prs: list[dict] = []
    for p in raw.get("prs") or []:
        if not isinstance(p, dict) or not p.get("m"):
            continue
        repo = str(p.get("repo") or "")
        if not repo or repo.lower().startswith(own_prefix):
            continue
        meta = repo_meta.get(repo, {})
        lang = str(meta.get("language") or "")
        title = str(p.get("t") or "").strip()
        prs.append({
            "repo": repo, "number": int(p["n"]), "title": title,
            "url": str(p.get("url") or f"https://github.com/{repo}/pull/{int(p['n'])}"),
            "createdAt": str(p.get("o") or ""), "mergedAt": str(p["m"]),
            "additions": int(p.get("a") or 0), "deletions": int(p.get("d") or 0),
            "changedFiles": int(p.get("f") or 0), "stars": int(meta.get("stars") or 0),
            "language": lang,
        })
    return prs


def sync_public_tiers(scores_path: pathlib.Path, prs_by_key: dict[tuple[str, int], dict], allowed: set[str]) -> dict[str, str]:
    raw = json.loads(scores_path.read_text(encoding="utf-8"))
    out: dict[str, str] = {}
    for row in raw.get("rows") or []:
        repo = str(row.get("repo") or "")
        if repo.lower() not in allowed:
            continue
        num = int(row["number"])
        pr = prs_by_key.get((repo.lower(), num))
        if pr is None:
            continue
        public_word = IMPACT_TIER_MAP.get(str(row.get("tier") or ""))
        if public_word:
            out[f"{pr['repo']}#{pr['number']}"] = public_word
    return dict(sorted(out.items(), key=lambda kv: (kv[0].lower(), kv[1])))


def validate_impact_tiers(
    cfg: dict, allowed: set[str], prs_by_key: dict[tuple[str, int], dict]
) -> dict[tuple[str, int], str]:
    validated: dict[tuple[str, int], str] = {}
    for raw_key, tier in (cfg.get("impact_tiers") or {}).items():
        if tier not in {"Core", "High value"}:
            raise ValueError(f"Invalid public impact tier {tier!r} for {raw_key}")
        repo, num_str = raw_key.rsplit("#", 1)
        key = (repo.lower(), int(num_str))
        if key[0] not in allowed or key not in prs_by_key:
            raise ValueError(f"impact_tiers entry is not an allowlisted merged PR: {raw_key}")
        validated[key] = tier
    return validated


def fmt_compact(num: int) -> str:
    return f"{num / 1000:.1f}k" if num >= 1_000 else str(num)


def fmt_whole_k(num: int) -> str:
    return f"{round(num / 1000)}k" if num >= 1_000 else str(num)


def esc(text: str) -> str:
    return html.escape(text, quote=True)


def truncate(text: str, limit: int = 92) -> str:
    clean = " ".join(text.split())
    if len(clean) <= limit:
        return clean
    cutoff = limit - 3
    space_idx = clean.rfind(" ", 0, cutoff + 1)
    if space_idx >= cutoff // 2:
        return clean[:space_idx].rstrip(" ,;:-") + "..."
    return clean[:cutoff].rstrip() + "..."


def safe_md_cell(text: str, limit: int = 92) -> str:
    clipped = truncate(text, limit)
    if clipped.count("`") % 2 == 1:
        clipped = clipped.replace("`", "")
    return (
        clipped.replace("<", "&lt;").replace(">", "&gt;")
        .replace("[", "\\[").replace("]", "\\]").replace("|", "\\|")
    )


def compute_metrics(prs: list[dict], now: datetime) -> dict:
    by_repo: dict[str, dict] = {}
    cutoff_30 = now - timedelta(days=30)
    merged_30d = 0
    for pr in prs:
        entry = by_repo.setdefault(
            pr["repo"], {"repo": pr["repo"], "merged": 0, "stars": pr["stars"], "language": pr["language"]}
        )
        entry["merged"] += 1
        entry["stars"] = max(entry["stars"], pr["stars"])
        if datetime.fromisoformat(pr["mergedAt"].replace("Z", "+00:00")) >= cutoff_30:
            merged_30d += 1
    repo_list = sorted(by_repo.values(), key=lambda r: (-r["merged"], -r["stars"], r["repo"]))
    sorted_by_merge = sorted(prs, key=lambda p: (p["mergedAt"], p["repo"], p["number"]))
    first_dt = datetime.fromisoformat(sorted_by_merge[0]["mergedAt"].replace("Z", "+00:00"))
    last_dt = datetime.fromisoformat(sorted_by_merge[-1]["mergedAt"].replace("Z", "+00:00"))
    if (first_dt.year, first_dt.month) == (last_dt.year, last_dt.month):
        date_span = last_dt.strftime("%b %Y")
    elif first_dt.year == last_dt.year:
        date_span = f"{first_dt.strftime('%b')} to {last_dt.strftime('%b %Y')}"
    else:
        date_span = f"{first_dt.strftime('%b %Y')} to {last_dt.strftime('%b %Y')}"
    return {
        "total_merged": len(prs), "total_repos": len(repo_list),
        "combined_stars": sum(r["stars"] for r in repo_list),
        "merged_30d": merged_30d,
        "date_span": date_span,
        "repos": repo_list, "repos_by_name": {k.lower(): v for k, v in by_repo.items()},
        "prs_by_key": {(p["repo"].lower(), int(p["number"])): p for p in prs},
        "latest_prs": list(reversed(sorted_by_merge)),
    }


def _repo_tier_counts(metrics: dict, impact_map: dict[tuple[str, int], str]) -> dict[str, Counter[str]]:
    counts: dict[str, Counter[str]] = {r["repo"].lower(): Counter() for r in metrics["repos"]}
    for key, pr in metrics["prs_by_key"].items():
        tier = impact_map.get(key)
        bucket = "core" if tier == "Core" else ("high" if tier == "High value" else "other")
        counts[pr["repo"].lower()][bucket] += 1
    return counts


def _validate_highlights(
    cfg: dict,
    allowed: set[str],
    prs_by_key: dict[tuple[str, int], dict],
    impact_map: dict[tuple[str, int], str],
) -> list[dict]:
    out: list[dict] = []
    for item in cfg["highlighted_prs"]:
        repo = str(item["repo"])
        num = int(item["number"])
        key = (repo.lower(), num)
        if key[0] not in allowed:
            raise ValueError(f"highlighted_prs repo not in allowed_repos: {repo}#{num}")
        pr = prs_by_key.get(key)
        if pr is None:
            raise ValueError(f"highlighted_prs not found in verified merged PRs: {repo}#{num}")
        tier = str(item.get("tier") or "")
        if tier not in {"Core", "High value"}:
            raise ValueError(f"highlighted_prs tier must be Core or High value for {repo}#{num}, got {tier!r}")
        if impact_map.get(key) != tier:
            raise ValueError(f"highlighted_prs tier {tier!r} disagrees with impact_tiers for {repo}#{num}")
        out.append({**item, "pr": pr, "tier": tier})
    return out


def _bar_segments(rc: Counter[str], fill_w: float, c: dict[str, str]) -> list[tuple[str, float]]:
    total_r = max(rc["core"] + rc["high"] + rc["other"], 1)
    raw = [("core", rc["core"], c["core"]), ("high", rc["high"], c["high"]), ("other", rc["other"], c["other"])]
    active = [(k, cnt, col) for k, cnt, col in raw if cnt > 0]
    if not active:
        return []
    widths: dict[str, float] = {}
    for k, cnt, _col in active:
        w = (cnt / total_r) * fill_w
        if k in ("core", "high"):
            w = max(w, 1.5)
        widths[k] = w
    if "other" in widths and len(active) > 1:
        used = sum(v for k, v in widths.items() if k != "other")
        if used < fill_w:
            widths["other"] = fill_w - used
        else:
            widths["other"] = 0.0
    total_w = sum(widths.values())
    scale = fill_w / total_w if total_w > 0 else 1.0
    return [(col, widths[k] * scale) for k, _cnt, col in active if widths[k] > 0.0]


def render_dashboard_svg(
    metrics: dict,
    highlights: list[dict],
    impact_map: dict[tuple[str, int], str],
    outlines: dict[str, list],
    theme_name: str,
    updated_date: str,
) -> str:
    c = THEMES[theme_name]
    w, h = 840, 476
    repo_tiers = _repo_tier_counts(metrics, impact_map)
    core_total = sum(1 for t in impact_map.values() if t == "Core")
    high_total = sum(1 for t in impact_map.values() if t == "High value")
    top_repos = metrics["repos"][:5]
    max_merged = max((r["merged"] for r in top_repos), default=1)
    remaining = max(0, metrics["total_repos"] - len(top_repos))

    parts: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" '
        f'role="img" aria-labelledby="dash-title dash-desc">',
        "  <title id=\"dash-title\">Greg Lum open-source work</title>",
        f'  <desc id="dash-desc">{metrics["total_merged"]} merged public upstream pull requests across '
        f'{metrics["total_repos"]} repositories ({fmt_compact(metrics["combined_stars"])} combined stars). '
        f'{core_total} core and {high_total} high value. Updated {esc(updated_date)} UTC.</desc>',
        "  <defs>",
    ]
    bar_x, bar_max_w = 202.0, 152.0
    bar_fill_ws: list[float] = []
    for idx, repo_row in enumerate(top_repos):
        ry = 254 + idx * 32
        fill_w = max(8.0, (max(repo_row["merged"], 1) / max_merged) * bar_max_w)
        bar_fill_ws.append(fill_w)
        parts.append(f'    <clipPath id="rbar-{idx}"><rect x="{bar_x:.0f}" y="{ry - 7}" width="{fill_w:.1f}" height="8" rx="2"/></clipPath>')
    parts.extend([
        "  </defs>",
        f"  <style>.sans{{font-family:{FONT_SANS};}}.mono{{font-family:{FONT_MONO};}}</style>",
        f'  <rect x="0.5" y="0.5" width="{w - 1}" height="{h - 1}" rx="20" fill="{c["sheet"]}" stroke="{c["sheet_border"]}" stroke-width="1"/>',
        # Left editorial zone: signature Kuroform hairline + primary tick, Shelfwake display head.
        f'  <line x1="36" y1="34.5" x2="396" y2="34.5" stroke="{c["divider"]}" stroke-width="1"/>',
        f'  <rect x="36" y="33" width="28" height="3" rx="1.5" fill="{c["accent"]}"/>',
        render_shelfwake_text(outlines, "Open-source work", 36.0, 78.0, 34.0, c["fg"]),
        f'  <text x="36" y="102" class="sans" font-size="12.5" fill="{c["muted"]}">{esc(metrics["date_span"])} \u00b7 Public merged PRs</text>',
    ])

    stat_items = [
        (str(metrics["total_merged"]), "MERGED"),
        (str(metrics["total_repos"]), "REPOS"),
        (fmt_whole_k(metrics["combined_stars"]), "REPO STARS"),
    ]
    stat_size = 48.0
    stat_ws = [measure_shelfwake(outlines, val_str, stat_size) for val_str, _ in stat_items]
    col_span = 360.0  # x=36..396
    stat_gap = max(24.0, (col_span - sum(stat_ws)) / max(len(stat_items) - 1, 1))
    stat_x = 36.0
    for (val_str, label), vw in zip(stat_items, stat_ws):
        parts.append(render_shelfwake_text(outlines, val_str, stat_x, 162.0, stat_size, c["fg"]))
        parts.append(f'  <text x="{stat_x:.1f}" y="183" class="mono" font-size="10.5" font-weight="600" letter-spacing="0.06em" fill="{c["muted"]}">{esc(label)}</text>')
        stat_x += vw + stat_gap

    parts.extend([
        f'  <line x1="36" y1="206.5" x2="396" y2="206.5" stroke="{c["divider"]}" stroke-width="1"/>',
        f'  <text x="36" y="230" class="sans" font-size="12" font-weight="600" fill="{c["muted"]}">Impact by repo</text>',
        f'  <rect x="239" y="222.5" width="7" height="7" rx="2" fill="{c["core"]}"/>',
        f'  <text x="250" y="230" class="sans" font-size="10.5" fill="{c["muted"]}">Core</text>',
        f'  <rect x="285" y="222.5" width="7" height="7" rx="2" fill="{c["high"]}"/>',
        f'  <text x="296" y="230" class="sans" font-size="10.5" fill="{c["muted"]}">High value</text>',
        f'  <rect x="357" y="222.5" width="7" height="7" rx="2" fill="{c["other"]}"/>',
        f'  <text x="368" y="230" class="sans" font-size="10.5" fill="{c["muted"]}">Other</text>',
    ])

    for idx, (repo_row, fill_w) in enumerate(zip(top_repos, bar_fill_ws)):
        ry = 254 + idx * 32
        segs = _bar_segments(repo_tiers[repo_row["repo"].lower()], fill_w, c)
        parts.extend([
            f'  <text x="36" y="{ry}" class="sans" font-size="12" font-weight="500" fill="{c["fg"]}">{esc(truncate(repo_row["repo"], 26))}</text>',
            f'  <rect x="{bar_x:.0f}" y="{ry - 7}" width="{bar_max_w:.0f}" height="8" rx="2" fill="{c["track"]}"/>',
            f'  <g clip-path="url(#rbar-{idx})">',
        ])
        cx = bar_x
        for seg_i, (col, sw) in enumerate(segs):
            parts.append(f'    <rect x="{cx:.2f}" y="{ry - 7}" width="{sw:.2f}" height="8" fill="{col}"/>')
            if seg_i < len(segs) - 1 and fill_w >= 48.0 and sw >= 3.0 and segs[seg_i + 1][1] >= 3.0:
                parts.append(f'    <rect x="{cx + sw - 0.75:.2f}" y="{ry - 7}" width="0.75" height="8" fill="{c["sheet"]}"/>')
            cx += sw
        parts.extend([
            "  </g>",
            f'  <text x="396" y="{ry}" text-anchor="end" class="mono" font-size="12" font-weight="600" fill="{c["fg"]}">{repo_row["merged"]}</text>',
        ])

    parts.append(
        f'  <text x="36" y="414" class="sans" font-size="11.5" fill="{c["muted"]}">+{remaining} more repos \u00b7 {metrics["merged_30d"]} merged in last 30 days</text>'
    )

    # Right elevated panel: exact Kuroform Slate card (rx=12, 1px hairline border, no shadow).
    parts.extend([
        f'  <rect x="428.5" y="32.5" width="375" height="390" rx="12" fill="{c["surface"]}" stroke="{c["surface_border"]}" stroke-width="1"/>',
        f'  <text x="448" y="60" class="sans" font-size="12" font-weight="600" fill="{c["muted"]}">Highlights</text>',
        f'  <text x="784" y="60" text-anchor="end" class="mono" font-size="11.5" fill="{c["fg"]}">{core_total} core \u00b7 {high_total} high value</text>',
        f'  <line x1="448" y1="74.5" x2="784" y2="74.5" stroke="{c["divider"]}" stroke-width="1"/>',
    ])

    for idx, item in enumerate(highlights[:5]):
        band_top = 74.5 + idx * 60.0
        if idx > 0:
            parts.append(f'  <line x1="448" y1="{band_top:.1f}" x2="784" y2="{band_top:.1f}" stroke="{c["divider"]}" stroke-width="1"/>')
        tier = item["tier"]
        is_core = tier == "Core"
        pw = 46 if is_core else 70
        pill_bg = c["core_bg"] if is_core else c["high_bg"]
        pill_fg = c["core"] if is_core else c["high"]
        tx = 448 + pw + 10
        pr = item["pr"]
        merged_lbl = datetime.fromisoformat(pr["mergedAt"].replace("Z", "+00:00")).strftime("%b %d")
        card_title = truncate(str(item.get("card_title") or pr["title"]), 34)
        meta_text = truncate(f'{pr["repo"]} #{pr["number"]} \u00b7 {merged_lbl}', 44)
        parts.extend([
            f'  <rect x="448" y="{band_top + 11.5:.1f}" width="{pw}" height="20" rx="10" fill="{pill_bg}"/>',
            f'  <text x="{448 + pw / 2:.1f}" y="{band_top + 25.0:.1f}" text-anchor="middle" class="sans" font-size="10.5" font-weight="600" fill="{pill_fg}">{esc(tier)}</text>',
            f'  <text x="{tx}" y="{band_top + 25.5:.1f}" class="sans" font-size="12.5" font-weight="600" fill="{c["fg"]}">{esc(card_title)}</text>',
            f'  <text x="{tx}" y="{band_top + 45.5:.1f}" class="mono" font-size="10.5" fill="{c["muted"]}">{esc(meta_text)}</text>',
        ])

    parts.extend([
        '  <line x1="448" y1="374.5" x2="784" y2="374.5" stroke="' + c["divider"] + '" stroke-width="1"/>',
        f'  <text x="448" y="402" class="sans" font-size="11" fill="{c["muted"]}">Full PR links below \u00b7 public merges only</text>',
        # Sheet footer with Kuroform 4-point diamond mark.
        f'  <path d="M42 442.5 L47.5 448 L42 453.5 L36.5 448 Z" fill="{c["accent"]}"/>',
        f'  <text x="55" y="452" class="sans" font-size="11.5" font-weight="500" fill="{c["muted"]}">greglum.com</text>',
        f'  <text x="804" y="452" text-anchor="end" class="mono" font-size="11" fill="{c["muted"]}">Updated {esc(updated_date)} UTC</text>',
        "</svg>",
        "",
    ])
    return "\n".join(parts)


def render_readme(
    cfg: dict, metrics: dict, highlights: list[dict], impact_map: dict[tuple[str, int], str], updated_date: str
) -> str:
    core_total = sum(1 for t in impact_map.values() if t == "Core")
    high_total = sum(1 for t in impact_map.values() if t == "High value")
    alt_text = (
        f"Greg Lum open-source work: {metrics['total_merged']} merged public upstream pull requests across "
        f"{metrics['total_repos']} repositories ({fmt_compact(metrics['combined_stars'])} combined stars, "
        f"{core_total} core and {high_total} high value). Full PR links in tables below."
    )
    highlight_rows = [
        f"| [{item['pr']['repo']}](https://github.com/{item['pr']['repo']}) | "
        f"[#{item['pr']['number']}]({item['pr']['url']}) | `{item['tier']}` | {safe_md_cell(item['summary'], 160)} |"
        for item in highlights
    ]
    latest_rows = [
        f"| `{pr['mergedAt'][:10]}` | [{pr['repo']}](https://github.com/{pr['repo']}) | "
        f"[#{pr['number']}]({pr['url']}) {safe_md_cell(pr['title'], 92)} |"
        for pr in metrics["latest_prs"][: int(cfg.get("latest_count", 6))]
    ]
    core_links: list[str] = []
    core_names = set()
    for eco in cfg["core_ecosystems"]:
        stats = metrics["repos_by_name"].get(eco["repo"].lower())
        if stats:
            core_names.add(stats["repo"].lower())
            core_links.append(f"[{stats['repo']}](https://github.com/{stats['repo']}) ({stats['merged']})")
    other_count = sum(1 for r in metrics["repos"] if r["repo"].lower() not in core_names)
    upstream_line = ", ".join(core_links) + (f", and {other_count} more." if other_count else ".")
    project_links = ", ".join(
        f"[{p['repo'].split('/', 1)[-1]}](https://github.com/{p['repo']})" for p in cfg["public_projects"]
    )
    lines = [
        f"**{cfg['name']}** &middot; {cfg['location']} &middot; "
        f"[{cfg['website'].removeprefix('https://')}]({cfg['website']}) &middot; "
        f"[LinkedIn]({cfg['linkedin']})",
        "",
        cfg["headline"],
        "",
        "<picture>",
        '  <source media="(prefers-color-scheme: dark)" srcset="assets/oss-dashboard-dark.svg">',
        '  <source media="(prefers-color-scheme: light)" srcset="assets/oss-dashboard-light.svg">',
        f'  <img alt="{esc(alt_text)}" src="assets/oss-dashboard-light.svg" width="840">',
        "</picture>",
        "",
        "### Highlighted contributions",
        "",
        "| Repository | PR | Tier | Impact |",
        "| --- | --- | --- | --- |",
        *highlight_rows,
        "",
        "### Latest merged",
        "",
        "<!-- latest-merged:start -->",
        "| Date | Repository | Pull request |",
        "| --- | --- | --- |",
        *latest_rows,
        "<!-- latest-merged:end -->",
        "",
        "### Ecosystems and projects",
        "",
        f"**Upstream:** {upstream_line}",
        "",
        f"**Public tools:** {project_links}.",
        "",
        "---",
        "",
        f"<sub><a href=\"{cfg['website']}\">greglum.com</a> &middot; "
        f"<a href=\"{cfg['linkedin']}\">LinkedIn</a> &middot; "
        f"Public merged upstream PRs only &middot; Updated {updated_date} UTC &middot; "
        f"<code>scripts/update_profile.py</code></sub>",
        "",
    ]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=pathlib.Path, default=CONFIG_PATH)
    parser.add_argument("--story-json", type=pathlib.Path, default=None)
    parser.add_argument("--sync-tiers-from", type=pathlib.Path, default=None)
    parser.add_argument("--today", default=None)
    args = parser.parse_args()

    cfg = json.loads(args.config.read_text(encoding="utf-8"))
    allowed = {r.lower() for r in cfg["allowed_repos"]}
    raw_prs = load_story_prs(args.story_json, cfg["user"]) if args.story_json else fetch_live_prs(cfg["user"])
    filtered = [p for p in raw_prs if p["repo"].lower() in allowed]
    if not filtered:
        raise SystemExit("No allowlisted public merged PRs found.")

    if args.today:
        now = datetime.fromisoformat(f"{args.today}T23:59:59+00:00")
        updated_date = args.today
    else:
        now = datetime.now(timezone.utc)
        updated_date = now.strftime("%Y-%m-%d")

    metrics = compute_metrics(filtered, now)
    if args.sync_tiers_from is not None:
        cfg["impact_tiers"] = sync_public_tiers(args.sync_tiers_from, metrics["prs_by_key"], allowed)
        args.config.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")

    impact_map = validate_impact_tiers(cfg, allowed, metrics["prs_by_key"])
    highlights = _validate_highlights(cfg, allowed, metrics["prs_by_key"], impact_map)
    outlines = load_shelfwake()
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    for theme in ("dark", "light"):
        svg = render_dashboard_svg(metrics, highlights, impact_map, outlines, theme, updated_date)
        (ASSETS_DIR / f"oss-dashboard-{theme}.svg").write_text(svg, encoding="utf-8")
    README_PATH.write_text(render_readme(cfg, metrics, highlights, impact_map, updated_date), encoding="utf-8")
    print(
        f"Generated Kuroform profile: {metrics['total_merged']} merged PRs across "
        f"{metrics['total_repos']} repos ({fmt_compact(metrics['combined_stars'])} stars), "
        f"{sum(1 for t in impact_map.values() if t == 'Core')} core, "
        f"{sum(1 for t in impact_map.values() if t == 'High value')} high value."
    )


if __name__ == "__main__":
    main()
