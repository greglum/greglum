#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = [
#   "fonttools==4.60.1",
#   "brotli==1.1.0",
#   "uharfbuzz==0.57.0",
# ]
# ///
"""Generate the Kuroform v0.4.0 GitHub profile README and dual-theme BI storytelling SVGs.

Reads only allowlisted public merged upstream pull requests (from live GitHub GraphQL
via `gh api graphql` or an exported public story JSON file). Uses Kuroform Sans
(Instrument Sans) and Kuroform Text (Source Serif 4) WOFF2 fonts shaped with HarfBuzz
into static vector SVG paths compatible with GitHub's Camo CSP.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import os
import pathlib
import re
import subprocess
import tempfile
from collections import Counter
from datetime import date, datetime, timedelta, timezone

from render_story_svgs import fmt_k, render_overview_svg, render_story_svg
from svg_type import SvgTypeEngine

ROOT = pathlib.Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "profile_config.json"
FONT_ROOT = ROOT / "assets" / "font"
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

CONV_RE = re.compile(r"^\s*([a-zA-Z]+)(?:\(([^)]+)\))?!?:\s*")
BRACKET_RE = re.compile(r"^\s*\[([^\]]+)\]\s*")
SECURITY_KW_RE = re.compile(
    r"\b(security|encrypt\w*|credentials?|key rotation|sanitiz\w*|auth|authoriz\w*|oauth\w*|secretreference|csrf|xss|injection|synthetic propert\w*)\b"
    r"|\b(?:secret|token|credential|key|data|info|error)\s+leak\w*"
    r"|mask internal errors?",
    re.IGNORECASE,
)

SCOPE_TO_LANG = {
    "python": "Python", "py": "Python", "pydantic": "Python", "dspy": "Python", "langchain": "Python",
    "rust": "Rust", "core": "Rust", "fts": "Rust", "table-runtime": "Rust", "vector": "Rust", "file": "Rust",
    "io": "Rust", "index": "Rust", "dataset": "Rust", "mem_wal": "Rust", "mem-wal": "Rust", "scan": "Rust",
    "node": "TypeScript", "nodejs": "TypeScript", "js": "TypeScript", "ts": "TypeScript", "typescript": "TypeScript",
    "web": "TypeScript", "ui": "TypeScript", "client-runtime": "TypeScript", "desktop": "TypeScript",
    "mobile": "TypeScript", "contracts": "TypeScript", "server": "TypeScript",
    "java": "Java", "spark": "Java", "hadoop": "Java", "cli": "Java", "client": "Java", "connectors": "Java",
    "swift": "Swift", "ios": "Swift", "macos": "Swift",
    "r": "R / C", "wb": "R / C", "read": "R / C", "write": "R / C",
}

FOCUS_ORDER = [
    "Bug fixes & reliability",
    "Features & SDK APIs",
    "Performance & IO",
    "Security & integrity",
    "Docs & build tooling",
]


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
    return {
        "repo": repo,
        "number": int(node["number"]),
        "title": str(node.get("title") or "").strip(),
        "url": str(node.get("url") or ""),
        "createdAt": str(node.get("createdAt") or ""),
        "mergedAt": str(node["mergedAt"]),
        "additions": int(node.get("additions") or 0),
        "deletions": int(node.get("deletions") or 0),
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
        prs.append({
            "repo": repo,
            "number": int(p["n"]),
            "title": str(p.get("t") or "").strip(),
            "url": str(p.get("url") or f"https://github.com/{repo}/pull/{int(p['n'])}"),
            "createdAt": str(p.get("o") or ""),
            "mergedAt": str(p["m"]),
            "additions": int(p.get("a") or 0),
            "deletions": int(p.get("d") or 0),
            "changedFiles": int(p.get("f") or 0),
            "stars": int(meta.get("stars") or 0),
            "language": str(meta.get("language") or ""),
        })
    return prs


def classify_language(pr: dict) -> str:
    title = pr["title"]
    repo_l = pr["repo"].lower()
    conv = CONV_RE.match(title)
    if conv and conv.group(2):
        for tok in re.split(r"[,/\s]+", conv.group(2).strip().lower()):
            if tok in SCOPE_TO_LANG:
                if tok == "server" and "unitycatalog" in repo_l:
                    return "Java"
                return SCOPE_TO_LANG[tok]
    br = BRACKET_RE.match(title)
    if br:
        tok = br.group(1).strip().lower()
        if tok in ("docs", "build", "ci"):
            return "Other"
        if tok in SCOPE_TO_LANG:
            if tok == "server" and "unitycatalog" in repo_l:
                return "Java"
            return SCOPE_TO_LANG[tok]
    primary = (pr.get("language") or "").strip()
    if primary in ("R", "C"):
        return "R / C"
    if primary in ("Python", "Rust", "TypeScript", "Java", "Swift"):
        return primary
    if primary == "JavaScript":
        return "TypeScript"
    return "Other"


def classify_focus(pr: dict) -> str:
    title = pr["title"]
    if SECURITY_KW_RE.search(title):
        return "Security & integrity"
    conv = CONV_RE.match(title)
    if conv:
        kind = conv.group(1).lower()
        if kind == "perf":
            return "Performance & IO"
        if kind == "feat":
            return "Features & SDK APIs"
        if kind in ("docs", "build", "ci", "chore", "test", "style", "refactor"):
            return "Docs & build tooling"
        if kind == "fix":
            return "Bug fixes & reliability"
    br = BRACKET_RE.match(title)
    if br:
        tag = br.group(1).strip().lower()
        if tag in ("docs", "build", "ci", "test"):
            return "Docs & build tooling"
        if re.search(r"\b(add|support|expose|inline)\b", title, re.IGNORECASE):
            return "Features & SDK APIs"
        if re.search(r"\b(perf|batch|cache|concurrent|fast)\b", title, re.IGNORECASE):
            return "Performance & IO"
    return "Bug fixes & reliability"


def validate_impact_tiers(
    cfg: dict, allowed: set[str], prs_by_key: dict[tuple[str, int], dict]
) -> dict[tuple[str, int], str]:
    validated: dict[tuple[str, int], str] = {}
    for raw_key, tier in (cfg.get("impact_tiers") or {}).items():
        if tier not in {"Core", "High value"}:
            raise ValueError(f"Invalid tier {tier!r} for {raw_key}")
        repo, num_str = raw_key.rsplit("#", 1)
        key = (repo.lower(), int(num_str))
        if key[0] not in allowed or key not in prs_by_key:
            raise ValueError(f"impact_tiers entry is not an allowlisted merged PR: {raw_key}")
        validated[key] = tier
    return validated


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
            raise ValueError(f"highlighted_prs tier invalid for {repo}#{num}: {tier!r}")
        if impact_map.get(key) != tier:
            raise ValueError(f"highlighted_prs tier {tier!r} disagrees with impact_tiers for {repo}#{num}")
        out.append({**item, "pr": pr, "tier": tier})
    return out


def _validate_pillars(
    cfg: dict,
    allowed: set[str],
    impact_map: dict[tuple[str, int], str],
    highlighted_keys: set[tuple[str, int]],
) -> None:
    for pillar in cfg.get("flagship_pillars") or []:
        for raw_ref in pillar.get("prs") or []:
            repo, num_str = raw_ref.rsplit("#", 1)
            key = (repo.lower(), int(num_str))
            if key[0] not in allowed:
                raise ValueError(f"flagship_pillars repo not in allowed_repos: {raw_ref}")
            if key not in impact_map:
                raise ValueError(f"flagship_pillars PR missing from impact_tiers: {raw_ref}")
            if key not in highlighted_keys:
                raise ValueError(f"flagship_pillars PR missing from highlighted_prs: {raw_ref}")


def _validate_repo_highlights(
    cfg: dict,
    allowed: set[str],
    prs_by_key: dict[tuple[str, int], dict],
) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for repo, item in (cfg.get("repo_highlights") or {}).items():
        repo_l = repo.lower()
        if repo_l not in allowed:
            raise ValueError(f"repo_highlights repo not in allowed_repos: {repo}")
        num = int(item["number"])
        pr = prs_by_key.get((repo_l, num))
        if pr is None:
            raise ValueError(f"repo_highlights PR not found in verified merged PRs: {repo}#{num}")
        out[repo_l] = {"pr": pr, "summary": str(item["summary"])}
    return out


def compute_metrics(prs: list[dict], cfg: dict, now: datetime) -> dict:
    by_repo: dict[str, dict] = {}
    cutoff_30 = now - timedelta(days=30)
    merged_30d = 0
    total_add = 0
    total_del = 0
    total_files = 0
    lang_counts: Counter[str] = Counter()
    focus_counts: Counter[str] = Counter()

    for pr in prs:
        entry = by_repo.setdefault(
            pr["repo"],
            {"repo": pr["repo"], "merged": 0, "additions": 0, "deletions": 0, "files": 0, "stars": pr["stars"], "language": pr["language"]},
        )
        entry["merged"] += 1
        entry["additions"] += pr["additions"]
        entry["deletions"] += pr["deletions"]
        entry["files"] += pr["changedFiles"]
        entry["stars"] = max(entry["stars"], pr["stars"])
        total_add += pr["additions"]
        total_del += pr["deletions"]
        total_files += pr["changedFiles"]
        if datetime.fromisoformat(pr["mergedAt"].replace("Z", "+00:00")) >= cutoff_30:
            merged_30d += 1
        lang_counts[classify_language(pr)] += 1
        focus_counts[classify_focus(pr)] += 1

    repo_list = sorted(by_repo.values(), key=lambda r: (-r["merged"], -r["additions"], -r["stars"], r["repo"]))
    sorted_by_merge = sorted(prs, key=lambda p: (p["mergedAt"], p["repo"], p["number"]))
    first_dt = datetime.fromisoformat(sorted_by_merge[0]["mergedAt"].replace("Z", "+00:00"))
    last_dt = datetime.fromisoformat(sorted_by_merge[-1]["mergedAt"].replace("Z", "+00:00"))
    if (first_dt.year, first_dt.month) == (last_dt.year, last_dt.month):
        date_span = last_dt.strftime("%b %Y")
    elif first_dt.year == last_dt.year:
        date_span = f"{first_dt.strftime('%b')} to {last_dt.strftime('%b %Y')}"
    else:
        date_span = f"{first_dt.strftime('%b %Y')} to {last_dt.strftime('%b %Y')}"

    # Group allowlisted repos into configured engineering domains.
    by_repo_lower = {k.lower(): v for k, v in by_repo.items()}
    assigned: set[str] = set()
    domains: list[dict] = []
    for dom in cfg.get("domains") or []:
        active_repos = [by_repo_lower[r.lower()] for r in dom["repos"] if r.lower() in by_repo_lower]
        for r in active_repos:
            assigned.add(r["repo"].lower())
        if active_repos:
            domains.append({
                "name": dom["name"],
                "repos": len(active_repos),
                "merged": sum(r["merged"] for r in active_repos),
                "additions": sum(r["additions"] for r in active_repos),
            })
    unassigned = [v for k, v in by_repo_lower.items() if k not in assigned]
    if unassigned:
        domains.append({
            "name": "Other",
            "repos": len(unassigned),
            "merged": sum(r["merged"] for r in unassigned),
            "additions": sum(r["additions"] for r in unassigned),
        })
    domains.sort(key=lambda d: (-d["merged"], -d["repos"], d["name"]))

    # 4-tone CVD-safe language strip: Python, Rust, TypeScript, and Java/Swift/R/C/Other.
    py_n = lang_counts.get("Python", 0)
    rs_n = lang_counts.get("Rust", 0)
    ts_n = lang_counts.get("TypeScript", 0)
    jv_n = lang_counts.get("Java", 0)
    sw_n = lang_counts.get("Swift", 0)
    rc_n = lang_counts.get("R / C", 0)
    ot_n = lang_counts.get("Other", 0)
    language_strip = [
        {"name": "Python", "count": py_n},
        {"name": "Rust", "count": rs_n},
        {"name": "TypeScript", "count": ts_n},
        {"name": "Other", "count": jv_n + sw_n + rc_n + ot_n},
    ]
    language_legend = [
        {"name": "Python", "count": py_n},
        {"name": "Rust", "count": rs_n},
        {"name": "TypeScript", "count": ts_n},
        {"name": "Java", "count": jv_n},
        {"name": "Swift", "count": sw_n},
        {"name": "R, C & Docs", "count": rc_n + ot_n},
    ]

    focus_mix = sorted(
        ({"name": name, "count": focus_counts.get(name, 0)} for name in FOCUS_ORDER),
        key=lambda x: (-x["count"], x["name"]),
    )

    return {
        "all_prs": prs,
        "total_merged": len(prs),
        "total_repos": len(repo_list),
        "combined_stars": sum(r["stars"] for r in repo_list),
        "total_additions": total_add,
        "total_deletions": total_del,
        "total_files": total_files,
        "merged_30d": merged_30d,
        "date_span": date_span,
        "repos": repo_list,
        "repos_by_name": by_repo_lower,
        "prs_by_key": {(p["repo"].lower(), int(p["number"])): p for p in prs},
        "latest_prs": list(reversed(sorted_by_merge)),
        "domains": domains,
        "language_strip": language_strip,
        "language_legend": language_legend,
        "focus_mix": focus_mix,
    }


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
        clipped.replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace("[", "\\[")
        .replace("]", "\\]")
        .replace("|", "\\|")
    )


def render_readme(
    cfg: dict,
    metrics: dict,
    highlights: list[dict],
    repo_highlights: dict[str, dict],
    impact_map: dict[tuple[str, int], str],
    flagship_count: int,
    updated_date: str,
) -> str:
    ov_alt = (
        f"Greg Lum open-source overview: {metrics['total_merged']} merged public upstream pull requests across "
        f"{metrics['total_repos']} repositories, {fmt_k(metrics['combined_stars'])} combined stars, "
        f"+{fmt_k(metrics['total_additions'])} lines shipped, and {flagship_count} flagship PRs."
    )
    st_alt = (
        "Flagship merged engineering outcomes across Unity Catalog, LanceDB, T3 Code, and Lance, "
        "plus cumulative shipping cadence and engineering focus mix."
    )
    highlight_rows = [
        f"| [{item['pr']['repo']}](https://github.com/{item['pr']['repo']}) | "
        f"[#{item['pr']['number']}]({item['pr']['url']}) | {safe_md_cell(item.get('focus') or item['tier'], 30)} | "
        f"{safe_md_cell(item['summary'], 160)} |"
        for item in highlights
    ]

    prs_by_repo: dict[str, list[dict]] = {}
    for pr in metrics["all_prs"]:
        prs_by_repo.setdefault(pr["repo"].lower(), []).append(pr)

    def _standout_rank(pr: dict) -> tuple[int, int, int]:
        tier = impact_map.get((pr["repo"].lower(), int(pr["number"])), "")
        tier_rank = 2 if tier == "Core" else (1 if tier == "High value" else 0)
        return (tier_rank, pr["additions"] + pr["deletions"], int(pr["number"]))

    repo_rows: list[str] = []
    for r in metrics["repos"]:
        repo_l = r["repo"].lower()
        chosen = repo_highlights.get(repo_l)
        if chosen is not None:
            sp = chosen["pr"]
            sp_summary = safe_md_cell(chosen["summary"], 140)
        else:
            sp = max(prs_by_repo[repo_l], key=_standout_rank)
            sp_summary = safe_md_cell(sp["title"], 140)
        repo_rows.append(
            f"| [{r['repo']}](https://github.com/{r['repo']}) | {r['merged']} | +{fmt_k(r['additions'])} | "
            f"[#{sp['number']}]({sp['url']}) {sp_summary} |"
        )

    latest_rows = [
        f"| `{pr['mergedAt'][:10]}` | [{pr['repo']}](https://github.com/{pr['repo']}) | "
        f"[#{pr['number']}]({pr['url']}) {safe_md_cell(pr['title'], 92)} |"
        for pr in metrics["latest_prs"][: int(cfg.get("latest_count", 6))]
    ]
    tool_rows = [
        f"| [{p['repo'].split('/', 1)[-1]}](https://github.com/{p['repo']}) | "
        f"{safe_md_cell(p['language'], 24)} | {safe_md_cell(p['description'], 140)} |"
        for p in cfg["public_projects"]
    ]
    lines = [
        f"**{cfg['name']}** &middot; {cfg['location']} &middot; "
        f"[{cfg['website'].removeprefix('https://')}]({cfg['website']}) &middot; "
        f"[LinkedIn]({cfg['linkedin']})",
        "",
        cfg["headline"],
        "",
        "<picture>",
        '  <source media="(prefers-color-scheme: dark)" srcset="assets/impact-overview-dark.svg">',
        '  <source media="(prefers-color-scheme: light)" srcset="assets/impact-overview-light.svg">',
        f'  <img alt="{esc(ov_alt)}" src="assets/impact-overview-light.svg" width="840">',
        "</picture>",
        "",
        "<picture>",
        '  <source media="(prefers-color-scheme: dark)" srcset="assets/impact-story-dark.svg">',
        '  <source media="(prefers-color-scheme: light)" srcset="assets/impact-story-light.svg">',
        f'  <img alt="{esc(st_alt)}" src="assets/impact-story-light.svg" width="840">',
        "</picture>",
        "",
        "### Flagship contributions",
        "",
        f"*Flagship PR: {cfg['flagship_definition']}*",
        "",
        "| Repository | PR | Focus | Impact |",
        "| --- | --- | --- | --- |",
        *highlight_rows,
        "",
        "### Contributions by repository",
        "",
        "Every public upstream repository with merged contributions and one standout PR from each.",
        "",
        "| Repository | Merged | Lines | Standout PR |",
        "| --- | ---: | ---: | --- |",
        *repo_rows,
        "",
        "### Latest merged",
        "",
        "<!-- latest-merged:start -->",
        "| Date | Repository | Pull request |",
        "| --- | --- | --- |",
        *latest_rows,
        "<!-- latest-merged:end -->",
        "",
        "### Public tools",
        "",
        "| Project | Language | Summary |",
        "| --- | --- | --- |",
        *tool_rows,
        "",
        "---",
        "",
        f'<sub><a href="{cfg["website"]}">greglum.com</a> &middot; '
        f'<a href="{cfg["linkedin"]}">LinkedIn</a> &middot; '
        f'Styled with <a href="https://github.com/greglum/kuroform">Kuroform</a> &middot; '
        f"Public merged upstream PRs only &middot; Updated {updated_date} UTC &middot; "
        f"<code>scripts/update_profile.py</code></sub>",
        "",
    ]
    return "\n".join(lines)


def sync_scores_into_config(
    cfg: dict,
    scores_path: pathlib.Path,
    allowed: set[str],
    prs_by_key: dict[tuple[str, int], dict],
) -> bool:
    """Promote allowlisted merged core/high-value PRs in memory from a local scores JSON file."""
    raw = json.loads(scores_path.read_text(encoding="utf-8"))
    tier_map = {"core": "Core", "high-value": "High value"}
    rank = {"High value": 1, "Core": 2}
    tiers = dict(cfg.get("impact_tiers") or {})
    existing_by_lower = {k.lower(): k for k in tiers}
    upgraded_keys: dict[tuple[str, int], str] = {}
    changed = False
    for row in raw.get("rows") or []:
        if not isinstance(row, dict):
            continue
        mapped = tier_map.get(str(row.get("tier") or "").strip().lower())
        repo = str(row.get("repo") or "").strip()
        if not mapped or not repo or row.get("number") is None:
            continue
        repo_l = repo.lower()
        if repo_l not in allowed:
            continue
        num = int(row["number"])
        pr = prs_by_key.get((repo_l, num))
        if pr is None:
            continue
        canonical_key = f"{pr['repo']}#{num}"
        key_l = canonical_key.lower()
        existing_key = existing_by_lower.get(key_l)
        if existing_key is None:
            tiers[canonical_key] = mapped
            existing_by_lower[key_l] = canonical_key
            upgraded_keys[(repo_l, num)] = mapped
            changed = True
        elif rank[mapped] > rank.get(tiers[existing_key], 0):
            tiers[existing_key] = mapped
            upgraded_keys[(repo_l, num)] = mapped
            changed = True
    if changed:
        cfg["impact_tiers"] = dict(sorted(tiers.items()))
        for item in cfg.get("highlighted_prs") or []:
            key = (str(item.get("repo") or "").lower(), int(item["number"]))
            new_tier = upgraded_keys.get(key)
            if new_tier and rank.get(new_tier, 0) > rank.get(str(item.get("tier") or ""), 0):
                item["tier"] = new_tier
    return changed


def _write_json_atomic(path: pathlib.Path, obj: dict, *, indent: int | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=".tmp-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            if indent is not None:
                json.dump(obj, fh, indent=indent)
            else:
                json.dump(obj, fh, sort_keys=True)
            fh.write("\n")
        os.replace(tmp_name, path)
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise


def compute_data_signature(
    cfg: dict,
    metrics: dict,
    impact_map: dict[tuple[str, int], str],
    flagship_count: int,
) -> str:
    """Stable SHA-256 over rendered data excluding updated_date and raw star jitter."""
    latest_count = int(cfg.get("latest_count", 6))
    payload = {
        "total_merged": metrics["total_merged"],
        "total_repos": metrics["total_repos"],
        "merged_30d": metrics["merged_30d"],
        "combined_stars_k": fmt_k(metrics["combined_stars"]),
        "total_additions_k": fmt_k(metrics["total_additions"]),
        "total_files": metrics["total_files"],
        "flagship_count": flagship_count,
        "date_span": metrics["date_span"],
        "repos": [[r["repo"], r["merged"], fmt_k(r["additions"])] for r in metrics["repos"]],
        "domains": metrics["domains"],
        "language_strip": metrics["language_strip"],
        "language_legend": metrics["language_legend"],
        "focus_mix": metrics["focus_mix"],
        "latest_prs": [
            [p["repo"], p["number"], p["title"], p["mergedAt"][:10]]
            for p in metrics["latest_prs"][:latest_count]
        ],
        "highlighted_prs": cfg.get("highlighted_prs") or [],
        "repo_highlights": cfg.get("repo_highlights") or {},
        "flagship_pillars": cfg.get("flagship_pillars") or [],
        "public_projects": cfg.get("public_projects") or [],
        "headline": cfg.get("headline") or "",
        "name": cfg.get("name") or "",
        "location": cfg.get("location") or "",
        "website": cfg.get("website") or "",
        "linkedin": cfg.get("linkedin") or "",
        "flagship_definition": cfg.get("flagship_definition") or "",
        "velocity_milestones": cfg.get("velocity_milestones") or [],
        "ramp_start_date": cfg.get("ramp_start_date") or "",
        "ramp_window_days": cfg.get("ramp_window_days") or 60,
        "impact_tiers": sorted([f"{r}#{n}", t] for (r, n), t in impact_map.items()),
    }
    blob = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()


def _write_state_atomic(state_path: pathlib.Path, signature: str) -> None:
    _write_json_atomic(state_path, {"signature": signature})


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=pathlib.Path, default=CONFIG_PATH)
    parser.add_argument("--story-json", type=pathlib.Path, default=None)
    parser.add_argument("--today", default=None)
    parser.add_argument("--sync-scores", type=pathlib.Path, default=None)
    parser.add_argument("--state-file", type=pathlib.Path, default=None)
    parser.add_argument("--write-state-file", type=pathlib.Path, default=None)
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

    metrics = compute_metrics(filtered, cfg, now)
    config_changed = False
    if args.sync_scores and args.sync_scores.exists():
        config_changed = sync_scores_into_config(cfg, args.sync_scores, allowed, metrics["prs_by_key"])
    impact_map = validate_impact_tiers(cfg, allowed, metrics["prs_by_key"])
    highlights = _validate_highlights(cfg, allowed, metrics["prs_by_key"], impact_map)
    highlighted_keys = {(h["pr"]["repo"].lower(), int(h["pr"]["number"])) for h in highlights}
    _validate_pillars(cfg, allowed, impact_map, highlighted_keys)
    repo_highlights = _validate_repo_highlights(cfg, allowed, metrics["prs_by_key"])
    flagship_count = len(impact_map)
    if config_changed:
        _write_json_atomic(args.config, cfg, indent=2)

    sig = compute_data_signature(cfg, metrics, impact_map, flagship_count)
    target_state = args.write_state_file or args.state_file
    expected_outputs = (
        README_PATH,
        ASSETS_DIR / "impact-overview-dark.svg",
        ASSETS_DIR / "impact-overview-light.svg",
        ASSETS_DIR / "impact-story-dark.svg",
        ASSETS_DIR / "impact-story-light.svg",
    )
    if args.state_file and args.state_file.exists() and all(p.exists() for p in expected_outputs):
        try:
            prev_sig = json.loads(args.state_file.read_text(encoding="utf-8")).get("signature")
        except (OSError, json.JSONDecodeError):
            prev_sig = None
        if prev_sig == sig:
            print("No profile data changes; skipping regeneration.")
            return

    type_engine = SvgTypeEngine(FONT_ROOT)
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    for theme in ("dark", "light"):
        ov_svg = render_overview_svg(metrics, cfg, flagship_count, type_engine, theme, updated_date)
        (ASSETS_DIR / f"impact-overview-{theme}.svg").write_text(ov_svg, encoding="utf-8")
        st_svg = render_story_svg(metrics, cfg, type_engine, theme, updated_date)
        (ASSETS_DIR / f"impact-story-{theme}.svg").write_text(st_svg, encoding="utf-8")

    README_PATH.write_text(
        render_readme(cfg, metrics, highlights, repo_highlights, impact_map, flagship_count, updated_date),
        encoding="utf-8",
    )
    if target_state is not None:
        _write_state_atomic(target_state, sig)
    print(
        f"Generated Kuroform v0.4.0 profile: {metrics['total_merged']} merged PRs across "
        f"{metrics['total_repos']} repos ({fmt_k(metrics['combined_stars'])} stars, "
        f"+{fmt_k(metrics['total_additions'])} lines, {metrics['total_files']} files, "
        f"{flagship_count} flagship PRs)."
    )


if __name__ == "__main__":
    main()
