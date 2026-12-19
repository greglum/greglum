#!/usr/bin/env python3
"""Generate README.md and dual-theme SVG dashboard assets for github.com/greglum.

Reads only allowlisted public merged upstream pull requests (from live GitHub
GraphQL via `gh api graphql` or from an exported public story JSON file).
Private operational metadata is never read or written.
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
ASSETS_DIR = ROOT / "assets"
README_PATH = ROOT / "README.md"

MERGED_GQL = """query($q: String!, $cursor: String) {
  search(query: $q, type: ISSUE, first: 100, after: $cursor) {
    issueCount
    pageInfo { hasNextPage endCursor }
    nodes {
      ... on PullRequest {
        number
        title
        url
        createdAt
        mergedAt
        additions
        deletions
        changedFiles
        repository {
          nameWithOwner
          stargazerCount
          description
          primaryLanguage { name }
        }
      }
    }
  }
}"""

SCOPE_RE = re.compile(r"^\s*[a-z]+(?:\(([^)]+)\))?!?:", re.I)
BRACKET_RE = re.compile(r"^\s*\[([^\]]+)\]")
TYPE_RE = re.compile(r"^\s*([a-z]+)(?:\([^)]*\))?!?:", re.I)

AREA_BY_SCOPE = {
    "python": "Python",
    "py": "Python",
    "pylance": "Python",
    "nodejs": "Node / TS",
    "node": "Node / TS",
    "ts": "Node / TS",
    "typescript": "Node / TS",
    "js": "Node / TS",
    "java": "Java",
    "jni": "Java",
    "rust": "Rust",
    "core": "Rust",
    "fts": "Rust",
    "mem_wal": "Rust",
    "file": "Rust",
    "web": "Web UI",
    "ui": "Web UI",
    "desktop": "Desktop",
    "mobile": "Mobile",
    "ios": "Apple apps",
    "macos": "Apple apps",
    "docs": "Docs",
    "ci": "CI / Build",
    "build": "CI / Build",
    "deps": "CI / Build",
}

FONT_SANS = '-apple-system, BlinkMacSystemFont, "Segoe UI", "Noto Sans", Helvetica, Arial, sans-serif'
FONT_MONO = 'ui-monospace, SFMono-Regular, "SF Mono", Menlo, Consolas, "Liberation Mono", monospace'

THEMES = {
    "dark": {
        "card": "#112327",
        "track": "#091518",
        "border": "#37545a",
        "divider": "#233c42",
        "fg": "#eaf5f1",
        "muted": "#aac1bc",
        "primary": "#80cebc",
        "accent": "#9fc4e0",
        "gold": "#F4C35A",
        "warm": "#e3a06c",
        "slate": "#75958f",
        "gap": "#112327",
    },
    "light": {
        "card": "#fbfdfc",
        "track": "#e6efec",
        "border": "#bdcdc7",
        "divider": "#d8e4e0",
        "fg": "#112923",
        "muted": "#435e55",
        "primary": "#176359",
        "accent": "#285779",
        "gold": "#904311",
        "warm": "#d97706",
        "slate": "#627b73",
        "gap": "#fbfdfc",
    },
}


def classify_type(title: str) -> str:
    m = TYPE_RE.match(title or "")
    prefix = m.group(1).lower() if m else ""
    if prefix == "fix":
        return "Bug Fixes"
    if prefix == "perf":
        return "Performance"
    if prefix == "feat":
        return "Features"
    if prefix == "docs":
        return "Docs"
    if prefix == "test":
        return "Tests"
    low = (title or "").lower()
    if any(w in low for w in ("fix ", "fixes ", "bug", "crash", "error", "race", "leak")):
        return "Bug Fixes"
    if any(w in low for w in ("perf", "faster", "optimiz", "cache", "batch")):
        return "Performance"
    if any(w in low for w in ("add ", "support ", "implement ", "feat")):
        return "Features"
    if any(w in low for w in ("doc", "readme")):
        return "Docs"
    if any(w in low for w in ("test",)):
        return "Tests"
    return "Maintenance"


ALLOWED_TIERS = {"", "Core", "High value", "Routine"}
SHORT_AREA_LABELS = {
    "Node / TS": "TS",
    "Apple apps": "Swift",
    "CI / Build": "CI",
    "R / Data": "R",
}


def classify_area(title: str, language: str | None) -> str:
    text = title or ""
    raw_scope: str | None = None
    m = SCOPE_RE.match(text)
    if m and m.group(1):
        raw_scope = m.group(1)
    else:
        bm = BRACKET_RE.match(text)
        if bm and bm.group(1):
            raw_scope = bm.group(1)
    if raw_scope:
        for token in re.split(r"[,/ ]+", raw_scope.lower()):
            if token in AREA_BY_SCOPE:
                return AREA_BY_SCOPE[token]
    return {
        "Python": "Python",
        "TypeScript": "Node / TS",
        "JavaScript": "Node / TS",
        "Java": "Java",
        "Rust": "Rust",
        "Swift": "Apple apps",
        "R": "R / Data",
        "C": "R / Data",
    }.get(language or "", "Core")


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
        "repo": repo,
        "number": int(node["number"]),
        "title": title,
        "url": str(node.get("url") or ""),
        "createdAt": str(node.get("createdAt") or ""),
        "mergedAt": str(node["mergedAt"]),
        "additions": int(node.get("additions") or 0),
        "deletions": int(node.get("deletions") or 0),
        "changedFiles": int(node.get("changedFiles") or 0),
        "stars": int(repo_obj.get("stargazerCount") or 0),
        "language": lang,
        "type": classify_type(title),
        "area": classify_area(title, lang),
    }


def _graphql_search_page(query: str, cursor: str | None = None) -> dict:
    cmd = ["api", "graphql", "-f", f"query={MERGED_GQL}", "-f", f"q={query}"]
    if cursor:
        cmd.extend(["-f", f"cursor={cursor}"])
    data = gh_json(cmd)
    errors = data.get("errors")
    if errors:
        raise RuntimeError(f"GitHub GraphQL returned errors for query {query!r}: {errors}")
    search = (data.get("data") or {}).get("search")
    if not isinstance(search, dict):
        raise RuntimeError(f"Unexpected GitHub GraphQL response for query {query!r}")
    return search


def _fetch_window(base_query: str, start: date, end: date, seen: dict[tuple[str, int], dict]) -> None:
    window_q = f"{base_query} merged:{start.isoformat()}..{end.isoformat()}"
    first = _graphql_search_page(window_q)
    issue_count = int(first.get("issueCount") or 0)
    if issue_count > 900:
        if start >= end:
            raise RuntimeError(f"More than 900 merged PRs on single date {start.isoformat()}; refine query.")
        mid = start + timedelta(days=(end - start).days // 2)
        _fetch_window(base_query, start, mid, seen)
        _fetch_window(base_query, mid + timedelta(days=1), end, seen)
        return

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
            raise RuntimeError(f"GraphQL pageInfo missing endCursor for query {window_q!r}")
        page = _graphql_search_page(window_q, cursor=cursor)


def fetch_live_prs(user: str) -> list[dict]:
    base_query = f"is:pr is:merged is:public author:{user} -user:{user}"
    seen: dict[tuple[str, int], dict] = {}
    first = _graphql_search_page(base_query)
    if int(first.get("issueCount") or 0) <= 900:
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
                raise RuntimeError(f"GraphQL pageInfo missing endCursor for query {base_query!r}")
            page = _graphql_search_page(base_query, cursor=cursor)
    else:
        today_utc = datetime.now(timezone.utc).date() + timedelta(days=1)
        _fetch_window(base_query, date(2015, 1, 1), today_utc, seen)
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
        pr_type = str(p.get("type") or classify_type(title))
        if pr_type == "Perf":
            pr_type = "Performance"
        prs.append(
            {
                "repo": repo,
                "number": int(p["n"]),
                "title": title,
                "url": str(p.get("url") or f"https://github.com/{repo}/pull/{int(p['n'])}"),
                "createdAt": str(p.get("o") or ""),
                "mergedAt": str(p["m"]),
                "additions": int(p.get("a") or 0),
                "deletions": int(p.get("d") or 0),
                "changedFiles": int(p.get("f") or 0),
                "stars": int(meta.get("stars") or 0),
                "language": lang,
                "type": pr_type,
                "area": classify_area(title, lang),
            }
        )
    return prs


def fmt_compact(num: int) -> str:
    if num >= 1_000:
        return f"{num / 1000:.1f}k"
    return str(num)


def esc(text: str) -> str:
    return html.escape(text, quote=True)


def truncate(text: str, limit: int = 96) -> str:
    clean = " ".join(text.split())
    if len(clean) <= limit:
        return clean
    cutoff = limit - 3
    space_idx = clean.rfind(" ", 0, cutoff + 1)
    if space_idx >= cutoff // 2:
        return clean[:space_idx].rstrip(" ,;:-") + "..."
    return clean[:cutoff].rstrip() + "..."


def safe_md_cell(text: str, limit: int = 96) -> str:
    clipped = truncate(text, limit)
    if clipped.count("`") % 2 == 1:
        clipped = clipped.replace("`", "")
    clipped = clipped.replace("<", "&lt;").replace(">", "&gt;")
    clipped = clipped.replace("[", "\\[").replace("]", "\\]")
    clipped = clipped.replace("|", "\\|")
    return clipped


def compute_metrics(prs: list[dict], now: datetime) -> dict:
    by_repo: dict[str, dict] = {}
    type_counts: Counter[str] = Counter()
    area_counts: Counter[str] = Counter()
    cutoff_30 = now - timedelta(days=30)
    merged_30d = 0

    for pr in prs:
        repo = pr["repo"]
        entry = by_repo.setdefault(
            repo,
            {
                "repo": repo,
                "merged": 0,
                "stars": pr["stars"],
                "language": pr["language"],
            },
        )
        entry["merged"] += 1
        entry["stars"] = max(entry["stars"], pr["stars"])

        t = pr["type"]
        if t in ("Tests", "Docs"):
            type_counts["Tests & Docs"] += 1
        else:
            type_counts[t] += 1
        area_counts[pr["area"]] += 1

        merged_dt = datetime.fromisoformat(pr["mergedAt"].replace("Z", "+00:00"))
        if merged_dt >= cutoff_30:
            merged_30d += 1

    repo_list = sorted(by_repo.values(), key=lambda r: (-r["merged"], -r["stars"], r["repo"]))
    sorted_by_merge = sorted(prs, key=lambda p: (p["mergedAt"], p["repo"], p["number"]))
    first_dt = datetime.fromisoformat(sorted_by_merge[0]["mergedAt"].replace("Z", "+00:00")) if sorted_by_merge else now

    return {
        "total_merged": len(prs),
        "total_repos": len(repo_list),
        "combined_stars": sum(r["stars"] for r in repo_list),
        "merged_30d": merged_30d,
        "first_month_label": first_dt.strftime("%b %Y"),
        "repos": repo_list,
        "repos_by_name": by_repo,
        "type_counts": type_counts,
        "area_counts": area_counts,
        "prs_by_key": {(p["repo"].lower(), int(p["number"])): p for p in prs},
        "latest_prs": list(reversed(sorted_by_merge)),
    }


def _top_area_summary(area_counts: Counter[str]) -> str:
    labels: list[str] = []
    for name, _count in area_counts.most_common():
        if name == "Core":
            continue
        labels.append(SHORT_AREA_LABELS.get(name, name))
        if len(labels) == 4:
            break
    return ", ".join(labels) if labels else "Multi-language"


def render_dashboard_svg(metrics: dict, theme_name: str, updated_date: str) -> str:
    c = THEMES[theme_name]
    w, h = 840, 456
    total = max(metrics["total_merged"], 1)
    area_sub = _top_area_summary(metrics["area_counts"])

    tiles = [
        ("MERGED UPSTREAM PRS", f"{metrics['total_merged']:,}", "Merged outside own repos", c["primary"]),
        ("UPSTREAM REPOS", f"{metrics['total_repos']}", area_sub, c["accent"]),
        ("ECOSYSTEM REACH", f"{fmt_compact(metrics['combined_stars'])} \u2605", "Distinct upstream stars", c["gold"]),
        ("LAST 30 DAYS", f"{metrics['merged_30d']:,}", f"Active since {metrics['first_month_label']}", c["primary"]),
    ]

    parts: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" '
        f'role="img" aria-labelledby="dash-title dash-desc">',
        '  <title id="dash-title">Greg Lum Open-Source Contribution Dashboard</title>',
        f'  <desc id="dash-desc">{metrics["total_merged"]} merged public upstream pull requests across '
        f'{metrics["total_repos"]} repositories ({fmt_compact(metrics["combined_stars"])} combined stars). '
        f'Updated {esc(updated_date)} UTC.</desc>',
        "  <defs>",
        '    <clipPath id="mix-bar-clip"><rect x="498" y="194" width="324" height="12" rx="4"/></clipPath>',
        "  </defs>",
        "  <style>",
        f"    .sans {{ font-family: {FONT_SANS}; }}",
        f"    .mono {{ font-family: {FONT_MONO}; }}",
        "  </style>",
        f'  <text x="2" y="18" class="mono" font-size="11" font-weight="600" letter-spacing="0.08em" fill="{c["muted"]}">OPEN-SOURCE CONTRIBUTION DASHBOARD</text>',
        f'  <text x="838" y="18" text-anchor="end" class="mono" font-size="11" fill="{c["muted"]}">Public merged upstream PRs \u00b7 Updated {esc(updated_date)} UTC</text>',
    ]

    # Row 1: 4 equal KPI cards (198px each, 16px gutter -> x=0, 214, 428, 642)
    tile_w = 198
    gutter = 16
    for idx, (label, value, sub, accent_hex) in enumerate(tiles):
        tx = idx * (tile_w + gutter)
        parts.extend(
            [
                f'  <rect x="{tx + 0.5:.1f}" y="32.5" width="{tile_w - 1}" height="95" rx="8" fill="{c["card"]}" stroke="{c["border"]}" stroke-width="1"/>',
                f'  <rect x="{tx + 16}" y="46" width="24" height="3" rx="1.5" fill="{accent_hex}"/>',
                f'  <text x="{tx + 16}" y="66" class="mono" font-size="10.5" font-weight="600" letter-spacing="0.05em" fill="{c["muted"]}">{esc(label)}</text>',
                f'  <text x="{tx + 16}" y="98" class="mono" font-size="25" font-weight="700" fill="{c["fg"]}">{esc(value)}</text>',
                f'  <text x="{tx + 16}" y="116" class="sans" font-size="11" fill="{c["muted"]}">{esc(sub)}</text>',
            ]
        )

    # Row 2 Left: Top Upstream Repositories (x=0.5, y=144.5, w=463, h=275)
    parts.extend(
        [
            f'  <rect x="0.5" y="144.5" width="463" height="275" rx="8" fill="{c["card"]}" stroke="{c["border"]}" stroke-width="1"/>',
            f'  <text x="18" y="168" class="mono" font-size="11" font-weight="600" letter-spacing="0.06em" fill="{c["muted"]}">TOP UPSTREAM REPOSITORIES</text>',
            f'  <text x="446" y="168" text-anchor="end" class="mono" font-size="11" fill="{c["muted"]}">Merged PRs</text>',
            f'  <line x1="18" y1="179.5" x2="446" y2="179.5" stroke="{c["divider"]}" stroke-width="1"/>',
        ]
    )

    top_repos = metrics["repos"][:6]
    max_repo_merged = max((r["merged"] for r in top_repos), default=1)
    bar_x = 18
    bar_max_w = 428
    for idx, repo_row in enumerate(top_repos):
        ry = 194 + idx * 37
        bw = max(10, round((repo_row["merged"] / max_repo_merged) * bar_max_w))
        star_text = f"{fmt_compact(repo_row['stars'])} \u2605"
        parts.extend(
            [
                f'  <text x="18" y="{ry + 10}" class="sans" font-size="12.5" font-weight="600" fill="{c["fg"]}">{esc(repo_row["repo"])}</text>',
                f'  <text x="396" y="{ry + 10}" text-anchor="end" class="mono" font-size="11" fill="{c["muted"]}">{esc(star_text)}</text>',
                f'  <text x="446" y="{ry + 10}" text-anchor="end" class="mono" font-size="12.5" font-weight="700" fill="{c["fg"]}">{repo_row["merged"]}</text>',
                f'  <rect x="{bar_x}" y="{ry + 18}" width="{bar_max_w}" height="7" rx="3.5" fill="{c["track"]}"/>',
                f'  <rect x="{bar_x}" y="{ry + 18}" width="{bw}" height="7" rx="3.5" fill="{c["primary"]}"/>',
            ]
        )

    # Row 2 Right: Contribution Mix + Top Technical Areas (x=480.5, y=144.5, w=359, h=275)
    parts.extend(
        [
            f'  <rect x="480.5" y="144.5" width="359" height="275" rx="8" fill="{c["card"]}" stroke="{c["border"]}" stroke-width="1"/>',
            f'  <text x="498" y="168" class="mono" font-size="11" font-weight="600" letter-spacing="0.06em" fill="{c["muted"]}">CONTRIBUTION MIX</text>',
            f'  <text x="822" y="168" text-anchor="end" class="mono" font-size="11" fill="{c["muted"]}">By PR type</text>',
            f'  <line x1="498" y1="179.5" x2="822" y2="179.5" stroke="{c["divider"]}" stroke-width="1"/>',
        ]
    )

    mix_spec = [
        ("Bug Fixes", c["primary"]),
        ("Maintenance", c["accent"]),
        ("Performance", c["gold"]),
        ("Features", c["warm"]),
        ("Tests & Docs", c["slate"]),
    ]
    mix_items = [(name, metrics["type_counts"].get(name, 0), col) for name, col in mix_spec]
    mix_items = [item for item in mix_items if item[1] > 0]
    seg_total_w = 324.0
    cursor_x = 498.0
    parts.append('  <g clip-path="url(#mix-bar-clip)">')
    parts.append(f'    <rect x="498" y="194" width="324" height="12" fill="{c["track"]}"/>')
    for idx, (_name, count, col) in enumerate(mix_items):
        if idx == len(mix_items) - 1:
            seg_w = max(0.0, 498.0 + seg_total_w - cursor_x)
        else:
            seg_w = round((count / total) * seg_total_w, 1)
        parts.append(
            f'    <rect x="{cursor_x:.1f}" y="194" width="{seg_w:.1f}" height="12" fill="{col}"/>'
        )
        if idx < len(mix_items) - 1 and seg_w > 2:
            parts.append(
                f'    <rect x="{cursor_x + seg_w - 1.5:.1f}" y="194" width="1.5" height="12" fill="{c["gap"]}"/>'
            )
        cursor_x += seg_w
    parts.append("  </g>")

    for idx, (name, count, col) in enumerate(mix_items):
        col_i = idx % 2
        row_i = idx // 2
        lx = 498 if col_i == 0 else 668
        rx = 652 if col_i == 0 else 822
        ly = 228 + row_i * 20
        pct = round((count / total) * 100)
        parts.extend(
            [
                f'  <rect x="{lx}" y="{ly - 8}" width="8" height="8" rx="2" fill="{col}"/>',
                f'  <text x="{lx + 14}" y="{ly}" class="sans" font-size="11.5" fill="{c["fg"]}">{esc(name)}</text>',
                f'  <text x="{rx}" y="{ly}" text-anchor="end" class="mono" font-size="10.5" fill="{c["muted"]}">{count} ({pct}%)</text>',
            ]
        )

    parts.extend(
        [
            f'  <line x1="498" y1="286.5" x2="822" y2="286.5" stroke="{c["divider"]}" stroke-width="1"/>',
            f'  <text x="498" y="306" class="mono" font-size="11" font-weight="600" letter-spacing="0.06em" fill="{c["muted"]}">TOP TECHNICAL AREAS</text>',
            f'  <text x="822" y="306" text-anchor="end" class="mono" font-size="11" fill="{c["muted"]}">Merged PRs</text>',
        ]
    )

    top_areas = metrics["area_counts"].most_common(5)
    max_area = max((cnt for _, cnt in top_areas), default=1)
    for idx, (area_name, count) in enumerate(top_areas):
        ay = 320 + idx * 19
        abw = max(8, round((count / max_area) * 184))
        parts.extend(
            [
                f'  <text x="498" y="{ay + 8}" class="sans" font-size="11.5" fill="{c["fg"]}">{esc(area_name)}</text>',
                f'  <rect x="590" y="{ay + 1}" width="184" height="7" rx="3.5" fill="{c["track"]}"/>',
                f'  <rect x="590" y="{ay + 1}" width="{abw}" height="7" rx="3.5" fill="{c["accent"]}"/>',
                f'  <text x="822" y="{ay + 8}" text-anchor="end" class="mono" font-size="11.5" font-weight="600" fill="{c["fg"]}">{count}</text>',
            ]
        )

    parts.extend(
        [
            f'  <text x="2" y="444" class="mono" font-size="10.5" fill="{c["muted"]}">Public merged upstream PRs only \u00b7 greglum.com</text>',
            f'  <text x="838" y="444" text-anchor="end" class="mono" font-size="10.5" fill="{c["muted"]}">github.com/greglum</text>',
            "</svg>",
            "",
        ]
    )
    return "\n".join(parts)


def render_readme(cfg: dict, metrics: dict, allowed: set[str], updated_date: str) -> str:
    dark_src = "assets/oss-dashboard-dark.svg"
    light_src = "assets/oss-dashboard-light.svg"
    alt_text = (
        f"Greg Lum open-source contribution dashboard: {metrics['total_merged']} merged public upstream pull "
        f"requests across {metrics['total_repos']} repositories ({fmt_compact(metrics['combined_stars'])} combined "
        f"stars). Full breakdown in tables below."
    )

    core_rows: list[str] = []
    core_names = set()
    for eco in cfg["core_ecosystems"]:
        repo = eco["repo"]
        if repo.lower() not in allowed:
            raise ValueError(f"core_ecosystems repo not in allowed_repos: {repo}")
        core_names.add(repo)
        stats = metrics["repos_by_name"].get(repo)
        if not stats:
            continue
        core_rows.append(
            f"| [{repo}](https://github.com/{repo}) | {fmt_compact(stats['stars'])} | {stats['merged']} | {eco['focus']} |"
        )

    other_repos = [r["repo"] for r in metrics["repos"] if r["repo"] not in core_names]
    other_links = ", ".join(f"[{r}](https://github.com/{r})" for r in other_repos)

    highlight_rows: list[str] = []
    for item in cfg["highlighted_prs"]:
        repo = str(item["repo"])
        num = int(item["number"])
        key = (repo.lower(), num)
        if repo.lower() not in allowed:
            raise ValueError(f"highlighted_prs repo not in allowed_repos: {repo}#{num}")
        pr = metrics["prs_by_key"].get(key)
        if pr is None:
            raise ValueError(f"highlighted_prs entry not found in verified merged PRs: {repo}#{num}")
        tier = str(item.get("tier") or "")
        if tier not in ALLOWED_TIERS:
            raise ValueError(f"highlighted_prs invalid public tier {tier!r} for {repo}#{num}")
        tier_cell = f"`{tier}`" if tier else ""
        highlight_rows.append(
            f"| [{pr['repo']}](https://github.com/{pr['repo']}) | [#{pr['number']}]({pr['url']}) | {tier_cell} | {item['summary']} |"
        )

    latest_rows: list[str] = []
    for pr in metrics["latest_prs"][: int(cfg.get("latest_count", 8))]:
        date_str = pr["mergedAt"][:10]
        clean_title = safe_md_cell(pr["title"], 96)
        latest_rows.append(
            f"| `{date_str}` | [{pr['repo']}](https://github.com/{pr['repo']}) | "
            f"[#{pr['number']}]({pr['url']}) {clean_title} | {pr['area']} |"
        )

    project_rows: list[str] = []
    for proj in cfg["public_projects"]:
        repo = proj["repo"]
        short_name = repo.split("/", 1)[-1]
        project_rows.append(
            f"| [{short_name}](https://github.com/{repo}) | {proj['language']} | {proj['description']} |"
        )

    lines = [
        f"## {cfg['name']}",
        "",
        cfg["headline"],
        "",
        (
            f"<samp>"
            f"<a href=\"{cfg['website']}\">greglum.com</a> &middot; "
            f"<a href=\"{cfg['linkedin']}\">LinkedIn</a> &middot; "
            f"<a href=\"#core-open-source-ecosystems\">Ecosystems</a> &middot; "
            f"<a href=\"#highlighted-contributions\">Highlighted PRs</a> &middot; "
            f"<a href=\"#latest-merged-contributions\">Latest Merged</a> &middot; "
            f"<a href=\"#selected-public-projects\">Public Projects</a>"
            f"</samp>"
        ),
        "",
        "<picture>",
        f'  <source media="(prefers-color-scheme: dark)" srcset="{dark_src}">',
        f'  <source media="(prefers-color-scheme: light)" srcset="{light_src}">',
        f'  <img alt="{esc(alt_text)}" src="{light_src}" width="840">',
        "</picture>",
        "",
        "### Core Open-Source Ecosystems",
        "",
        "<!-- ecosystems:start -->",
        "| Repository | Stars | Merged PRs | Focus |",
        "| --- | ---: | ---: | --- |",
        *core_rows,
        "<!-- ecosystems:end -->",
        "",
    ]
    if other_links:
        lines.extend(
            [
                f"Additional merged contributions: {other_links}.",
                "",
            ]
        )

    lines.extend(
        [
            "### Highlighted Contributions",
            "",
            "| Repository | PR | Tier | Impact |",
            "| --- | --- | --- | --- |",
            *highlight_rows,
            "",
            "### Latest Merged Contributions",
            "",
            "<!-- latest-merged:start -->",
            "| Date | Repository | Pull Request | Area |",
            "| --- | --- | --- | --- |",
            *latest_rows,
            "<!-- latest-merged:end -->",
            "",
            "### Selected Public Projects",
            "",
            "| Project | Language | Summary |",
            "| --- | --- | --- |",
            *project_rows,
            "",
            "---",
            "",
            (
                f"<sub>"
                f"<a href=\"{cfg['website']}\">greglum.com</a> &middot; "
                f"<a href=\"{cfg['linkedin']}\">LinkedIn</a> &middot; "
                f"Public merged upstream pull requests only &middot; "
                f"Updated {updated_date} UTC via <code>scripts/update_profile.py</code>"
                f"</sub>"
            ),
            "",
        ]
    )
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=pathlib.Path, default=CONFIG_PATH)
    parser.add_argument(
        "--story-json",
        type=pathlib.Path,
        default=None,
        help="Optional exported public story.json path; defaults to live GitHub GraphQL via gh.",
    )
    parser.add_argument(
        "--today",
        default=None,
        help="Optional YYYY-MM-DD override for deterministic output.",
    )
    args = parser.parse_args()

    cfg = json.loads(args.config.read_text(encoding="utf-8"))
    allowed = {r.lower() for r in cfg["allowed_repos"]}

    if args.story_json is not None:
        raw_prs = load_story_prs(args.story_json, cfg["user"])
    else:
        raw_prs = fetch_live_prs(cfg["user"])

    filtered_prs = [p for p in raw_prs if p["repo"].lower() in allowed]
    if not filtered_prs:
        raise SystemExit("No allowlisted public merged PRs found.")

    if args.today:
        now = datetime.fromisoformat(f"{args.today}T23:59:59+00:00")
        updated_date = args.today
    else:
        now = datetime.now(timezone.utc)
        updated_date = now.strftime("%Y-%m-%d")

    metrics = compute_metrics(filtered_prs, now)
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    for theme in ("dark", "light"):
        svg = render_dashboard_svg(metrics, theme, updated_date)
        (ASSETS_DIR / f"oss-dashboard-{theme}.svg").write_text(svg, encoding="utf-8")

    readme = render_readme(cfg, metrics, allowed, updated_date)
    README_PATH.write_text(readme, encoding="utf-8")
    print(
        f"Generated profile for {cfg['user']}: {metrics['total_merged']} merged PRs across "
        f"{metrics['total_repos']} allowlisted repos ({fmt_compact(metrics['combined_stars'])} stars) "
        f"-> {README_PATH}"
    )


if __name__ == "__main__":
    main()
