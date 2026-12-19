#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = [
#   "fonttools==4.60.1",
#   "brotli==1.1.0",
#   "uharfbuzz==0.57.0",
# ]
# ///
"""Render the GitHub profile: README.md, UPSTREAM.md and four dashboard SVGs.

Data comes from public merged pull requests by the configured user in allowlisted
repositories (live `gh api graphql`, or fixtures for offline runs). Text is outlined
with Kurofoam Sans so the SVGs render identically through GitHub's image proxy.
Outputs carry no timestamps, so a run with unchanged data writes nothing.

Run with: uv run scripts/render_dashboard.py [--out-dir DIR] [--check]
"""

from __future__ import annotations

import argparse
import html
import json
import pathlib
import re
import subprocess
import sys
import tempfile

SCRIPTS = pathlib.Path(__file__).resolve().parent
ROOT = SCRIPTS.parent
sys.path.insert(0, str(SCRIPTS))

import update_profile as up  # noqa: E402
from profile_svgs import DARK, DESKTOP, LIGHT, MOBILE, breadth_alt, render_breadth, render_results, results_alt  # noqa: E402

MOBILE_QUERY = "(max-width: 640px)"
PR_KEY_RE = re.compile(r"^([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)#([1-9][0-9]*)$")


# ---------------------------------------------------------------- data


def fetch_stars(slugs: list[str]) -> dict[str, int]:
    fields = []
    for idx, slug in enumerate(slugs):
        owner, name = slug.split("/", 1)
        fields.append(f'r{idx}: repository(owner: {json.dumps(owner)}, name: {json.dumps(name)}) {{ stargazerCount isPrivate }}')
    query = "{ " + " ".join(fields) + " }"
    proc = subprocess.run(["gh", "api", "graphql", "-f", f"query={query}"], check=True, capture_output=True, text=True)
    data = json.loads(proc.stdout)
    if data.get("errors"):
        raise RuntimeError(f"GitHub GraphQL errors while reading stars: {data['errors']}")
    out: dict[str, int] = {}
    for idx, slug in enumerate(slugs):
        node = (data.get("data") or {}).get(f"r{idx}")
        if not isinstance(node, dict) or node.get("isPrivate") is not False:
            raise RuntimeError(f"Repository is missing or not public: {slug}")
        count = node.get("stargazerCount")
        if not isinstance(count, int) or isinstance(count, bool) or count < 0:
            raise RuntimeError(f"Invalid star count for {slug}")
        out[slug.lower()] = count
    return out


def _require_pr(by_key: dict, repo: str, number: object, where: str) -> dict:
    if not isinstance(number, int) or isinstance(number, bool) or number <= 0:
        raise ValueError(f"{where}: invalid PR number {number!r}")
    pr = by_key.get((str(repo).lower(), number))
    if pr is None:
        raise ValueError(f"{where}: {repo}#{number} is not a verified public merged PR")
    return pr


def _clean_text(value: object, where: str) -> str:
    text = str(value or "").strip()
    if not text:
        raise ValueError(f"{where}: empty text")
    if "\u2014" in text or " \u2013 " in text:
        raise ValueError(f"{where}: em dash or spaced en dash in {text!r}")
    return text


def _bar_label(headline: str, value: float, unit: object, where: str) -> str:
    """Numeric results print their own numbers; only a qualitative 0 result takes words."""
    if headline == "0":
        return _clean_text(unit, where)
    number = f"{value:,.1f}".removesuffix(".0")
    return f"{number} {str(unit or '').strip()}".strip()


TILE_MIN = 8  # projects below this many merged PRs share one "more projects" tile


def _treemap_tiles(groups: list[dict]) -> tuple[list[dict], list[dict]]:
    repos = [r for g in groups for r in g["repos"]]
    big = [r for r in repos if r["merged"] >= TILE_MIN]
    tail = [r for r in repos if r["merged"] < TILE_MIN]
    tiles = list(big)
    if len(tail) == 1:
        tiles.append(tail[0])
        tail = []
    elif tail:
        tiles.append(
            {
                "label": f"{len(tail)} more projects",
                "merged": sum(r["merged"] for r in tail),
                "flagship": sum(r["flagship"] for r in tail),
                "group": None,
            }
        )
    tiles.sort(key=lambda r: (-r["merged"], r["label"].lower()))
    return tiles, sorted(tail, key=lambda r: (-r["stars"], r["label"].lower()))


def build_model(cfg: dict, groups: list[dict], by_key: dict, by_repo: dict, stars: dict[str, int]) -> dict:
    flagship: set[tuple[str, int]] = set()
    for raw in cfg.get("flagship") or []:
        match = PR_KEY_RE.match(str(raw))
        if not match:
            raise ValueError(f"flagship: invalid entry {raw!r}")
        pr = _require_pr(by_key, match.group(1), int(match.group(2)), "flagship")
        flagship.add((pr["repo"].lower(), pr["number"]))
    if not flagship:
        raise ValueError("flagship: list is empty")

    labels = {e["slug"].lower(): e["label"] for g in groups for e in g["repos"]}
    model_groups = []
    for gi, grp in enumerate(groups):
        repos = []
        for entry in grp["repos"]:
            key = entry["slug"].lower()
            repos.append(
                {
                    "slug": entry["slug"],
                    "label": entry["label"],
                    "merged": len(by_repo[key]),
                    "flagship": sum(1 for r, _n in flagship if r == key),
                    "stars": stars[key],
                    "group": gi,
                }
            )
        repos.sort(key=lambda r: (-r["merged"], r["label"].lower()))
        model_groups.append(
            {
                "name": grp["name"],
                "index": gi,
                "repos": repos,
                "merged": sum(r["merged"] for r in repos),
            }
        )

    results = []
    seen_results: set[tuple[str, int]] = set()
    for idx, item in enumerate(cfg.get("results") or []):
        where = f"results[{idx}]"
        pr = _require_pr(by_key, item.get("repo"), item.get("number"), where)
        key = (pr["repo"].lower(), pr["number"])
        if key in seen_results:
            raise ValueError(f"{where}: duplicate result for {pr['repo']}#{pr['number']}")
        if key not in flagship:
            raise ValueError(f"{where}: {pr['repo']}#{pr['number']} is not in the flagship list")
        seen_results.add(key)
        before, after = item.get("before"), item.get("after")
        if not (isinstance(before, list) and isinstance(after, list) and len(before) == 2 and len(after) == 2):
            raise ValueError(f"{where}: before/after must be [value, label]")
        b_val, a_val = float(before[0]), float(after[0])
        if b_val <= 0 or a_val < 0 or a_val > b_val:
            raise ValueError(f"{where}: before must be positive and at least after")
        value = _clean_text(item.get("value"), where)
        if value.endswith("\u00d7"):
            if a_val <= 0 or not value[:-1].isdigit() or round(b_val / a_val) != int(value[:-1]):
                raise ValueError(f"{where}: {value} does not match {b_val} to {a_val}")
        elif value == "0":
            if a_val != 0:
                raise ValueError(f"{where}: a 0 headline needs an after value of 0")
        else:
            raise ValueError(f"{where}: headline must be N\u00d7 or 0, got {value!r}")
        results.append(
            {
                "repo": pr["repo"],
                "label": labels[pr["repo"].lower()],
                "number": pr["number"],
                "value": value,
                "unit": _clean_text(item.get("unit"), where),
                "text": _clean_text(item.get("text"), where),
                "note": _clean_text(item.get("note"), where),
                "before": (b_val, _bar_label(value, b_val, before[1], where)),
                "after": (a_val, _bar_label(value, a_val, after[1], where)),
                "group": next(g["index"] for g in model_groups if any(r["slug"] == pr["repo"] for r in g["repos"])),
            }
        )
    if len(results) != 4:
        raise ValueError("results: exactly 4 entries are required for the 2 by 2 layout")

    highlights = []
    for idx, item in enumerate(cfg.get("flagship_highlights") or []):
        where = f"flagship_highlights[{idx}]"
        pr = _require_pr(by_key, item.get("repo"), item.get("number"), where)
        if (pr["repo"].lower(), pr["number"]) not in flagship:
            raise ValueError(f"{where}: {pr['repo']}#{pr['number']} is not in the flagship list")
        highlights.append({"repo": pr["repo"], "label": labels[pr["repo"].lower()], "number": pr["number"], "summary": _clean_text(item.get("summary"), where)})

    repo_hl_cfg = cfg.get("repo_highlights") or {}
    repo_hl = {}
    cfg_keys = {str(k).lower() for k in repo_hl_cfg}
    if cfg_keys != set(labels):
        raise ValueError(f"repo_highlights must cover exactly the allowlisted repos; diff={sorted(cfg_keys ^ set(labels))}")
    for slug, item in repo_hl_cfg.items():
        pr = _require_pr(by_key, slug, (item or {}).get("number"), f"repo_highlights[{slug}]")
        repo_hl[pr["repo"].lower()] = {"number": pr["number"], "summary": _clean_text(item.get("summary"), f"repo_highlights[{slug}]")}

    return {
        "user": cfg["user"],
        "intro": [_clean_text(p, "intro") for p in cfg.get("intro") or []],
        "definition": _clean_text(cfg.get("flagship_definition"), "flagship_definition"),
        "total": len(by_key),
        "repos": len(labels),
        "stars": sum(stars.values()),
        "flagship": len(flagship),
        "groups": model_groups,
        "tiles": _treemap_tiles(model_groups)[0],
        "tail": _treemap_tiles(model_groups)[1],
        "results": results,
        "highlights": highlights,
        "repo_highlights": repo_hl,
    }


# ---------------------------------------------------------------- README


def _md(text: str) -> str:
    return text.replace("|", "\\|")


def picture(name: str, alt: str) -> list[str]:
    src = lambda size, theme: f"assets/profile-{name}-{size}{theme}.svg"  # noqa: E731
    return [
        "<picture>",
        f'  <source media="{MOBILE_QUERY} and (prefers-color-scheme: dark)" srcset="{src("mobile-", "dark")}">',
        f'  <source media="{MOBILE_QUERY} and (prefers-color-scheme: light)" srcset="{src("mobile-", "light")}">',
        f'  <source media="(prefers-color-scheme: dark)" srcset="{src("", "dark")}">',
        f'  <source media="(prefers-color-scheme: light)" srcset="{src("", "light")}">',
        f'  <img alt="{html.escape(alt, quote=True)}" src="{src("", "light")}" width="{DESKTOP}">',
        "</picture>",
    ]


def render_readme(m: dict) -> str:
    pr = lambda repo, num: f"https://github.com/{repo}/pull/{num}"  # noqa: E731
    lines: list[str] = []
    for para in m["intro"]:
        lines.extend([para, ""])
    lines.extend(picture("breadth", breadth_alt(m)) + [""])
    lines.extend(picture("results", results_alt(m)) + [""])
    lines.extend([f"{m['definition']} {m['flagship']} of my merged pull requests meet that bar.", ""])

    lines.extend(["<details>", "<summary><strong>Flagship highlights</strong></summary>", ""])
    lines.extend(["| Project | Pull request | What changed |", "| --- | --- | --- |"])
    for h in m["highlights"]:
        lines.append(f"| {h['label']} | [#{h['number']}]({pr(h['repo'], h['number'])}) | {_md(h['summary'])} |")
    lines.extend(["", "</details>", ""])

    lines.extend(["<details>", "<summary><strong>Every project</strong>, with its most significant merged pull request</summary>", ""])
    lines.extend(["| Project | Merged | Highlight |", "| --- | ---: | --- |"])
    repos = sorted((r for g in m["groups"] for r in g["repos"]), key=lambda r: (-r["merged"], r["label"].lower()))
    for r in repos:
        hl = m["repo_highlights"][r["slug"].lower()]
        lines.append(
            f"| [{r['label']}](https://github.com/{r['slug']}) | {r['merged']} | "
            f"[#{hl['number']}]({pr(r['slug'], hl['number'])}) {_md(hl['summary'])} |"
        )
    lines.extend(["", "</details>", ""])
    lines.extend(["[Browse my merged pull requests by project](https://github.com/greglum/greglum/blob/main/UPSTREAM.md)", ""])
    return "\n".join(lines)


# ---------------------------------------------------------------- main


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--config", type=pathlib.Path, default=up.DEFAULT_CONFIG)
    parser.add_argument("--out-dir", type=pathlib.Path, default=ROOT)
    parser.add_argument("--fixture", type=pathlib.Path, default=None, help="JSON list of PR nodes (offline).")
    parser.add_argument("--stars-fixture", type=pathlib.Path, default=None, help="JSON {slug: stars} (offline).")
    parser.add_argument("--check", action="store_true", help="Exit 1 if any output would change.")
    parser.add_argument("--dry-run", action="store_true", help="Report changes without writing.")
    args = parser.parse_args()

    cfg = json.loads(args.config.read_text(encoding="utf-8"))
    user, groups, repos_by_lower, selected = up.load_and_validate_config(args.config)
    nodes = up.load_fixture_nodes(args.fixture) if args.fixture else up.fetch_live_nodes(user)
    by_key, by_repo = up.verify_and_index_prs(nodes, user, repos_by_lower)
    slugs = [e["slug"] for g in groups for e in g["repos"]]
    if args.stars_fixture:
        raw = json.loads(args.stars_fixture.read_text(encoding="utf-8"))
        stars = {s.lower(): int(raw[s]) for s in slugs}
    else:
        stars = fetch_stars(slugs)

    model = build_model(cfg, groups, by_key, by_repo, stars)
    readme = render_readme(model)
    with tempfile.TemporaryDirectory(prefix="greglum-readme-") as td:
        tmp_readme = pathlib.Path(td) / "README.md"
        tmp_readme.write_text(readme, encoding="utf-8")
        up.validate_references(user, groups, selected, by_key, by_repo, tmp_readme)

    outputs: dict[str, bytes] = {
        "README.md": readme.encode("utf-8"),
        "UPSTREAM.md": up.render_upstream_md(user, groups, by_repo).encode("utf-8"),
    }
    for theme in (DARK, LIGHT):
        for prefix, width in (("", DESKTOP), ("mobile-", MOBILE)):
            outputs[f"assets/profile-breadth-{prefix}{theme.name}.svg"] = render_breadth(model, theme, width).encode("utf-8")
            outputs[f"assets/profile-results-{prefix}{theme.name}.svg"] = render_results(model, theme, width).encode("utf-8")

    changed = [rel for rel, data in outputs.items() if not (args.out_dir / rel).exists() or (args.out_dir / rel).read_bytes() != data]
    if not changed:
        print("Profile is up to date.")
        return 0
    if args.check:
        print("Out of date: " + ", ".join(changed), file=sys.stderr)
        return 1
    if args.dry_run:
        print("Dry run: would update " + ", ".join(changed))
        return 0
    for rel in changed:
        up.write_atomic(args.out_dir / rel, outputs[rel])
    print(f"Updated {len(changed)} file(s): " + ", ".join(changed))
    return 0


if __name__ == "__main__":
    sys.exit(main())
