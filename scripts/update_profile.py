#!/usr/bin/env python3
"""Generate UPSTREAM.md with merged public pull request links grouped by project.

Uses Python 3.9+ standard library only and reads live data through `gh api graphql`
(or an offline fixture JSON file for tests). Never modifies README.md or config.
"""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile
from datetime import date, datetime, timedelta, timezone
from urllib.parse import quote

ROOT = pathlib.Path(__file__).resolve().parent.parent
DEFAULT_CONFIG = ROOT / "profile_config.json"
DEFAULT_README = ROOT / "README.md"
DEFAULT_OUTPUT = ROOT / "UPSTREAM.md"

USER_RE = re.compile(r"^[A-Za-z0-9-]+$")
SLUG_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")

MERGED_GQL = """query($q: String!, $cursor: String) {
  search(query: $q, type: ISSUE, first: 100, after: $cursor) {
    issueCount
    pageInfo { hasNextPage endCursor }
    nodes {
      ... on PullRequest {
        number
        url
        mergedAt
        author { login }
        repository { nameWithOwner isPrivate }
      }
    }
  }
}"""


def parse_iso_utc(raw: str) -> datetime:
    cleaned = raw.strip()
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    dt = datetime.fromisoformat(cleaned)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def load_and_validate_config(config_path: pathlib.Path) -> tuple[str, list[dict], dict[str, dict], list[dict]]:
    cfg = json.loads(config_path.read_text(encoding="utf-8"))
    user = str(cfg.get("user") or "").strip()
    if not USER_RE.match(user):
        raise ValueError(f"Invalid GitHub username: {user!r}")

    groups = cfg.get("groups")
    if not isinstance(groups, list) or not groups:
        raise ValueError("Config 'groups' must be a non-empty list.")

    repos_by_lower: dict[str, dict] = {}
    validated_groups: list[dict] = []
    for grp in groups:
        name = str((grp or {}).get("name") or "").strip()
        items = (grp or {}).get("repos")
        if not name or not isinstance(items, list) or not items:
            raise ValueError(f"Invalid group entry in config: {grp!r}")
        validated_repos: list[dict] = []
        for item in items:
            slug = str((item or {}).get("slug") or "").strip()
            label = str((item or {}).get("label") or "").strip()
            if not SLUG_RE.match(slug) or not label:
                raise ValueError(f"Invalid repo entry in group {name!r}: {item!r}")
            owner = slug.split("/", 1)[0]
            if owner.lower() == user.lower():
                raise ValueError(f"Self-owned repository not allowed in upstream groups: {slug}")
            key = slug.lower()
            if key in repos_by_lower:
                raise ValueError(f"Duplicate repository slug in config: {slug}")
            entry = {"slug": slug, "label": label}
            repos_by_lower[key] = entry
            validated_repos.append(entry)
        validated_groups.append({"name": name, "repos": validated_repos})

    selected = cfg.get("selected_prs")
    if not isinstance(selected, list) or not selected:
        raise ValueError("Config 'selected_prs' must be a non-empty list.")
    validated_selected: list[dict] = []
    for item in selected:
        repo = str((item or {}).get("repo") or "").strip()
        num = (item or {}).get("number")
        if repo.lower() not in repos_by_lower:
            raise ValueError(f"selected_prs repo not in configured groups: {repo!r}")
        if not isinstance(num, int) or isinstance(num, bool) or num <= 0:
            raise ValueError(f"selected_prs number must be a positive integer: {item!r}")
        validated_selected.append({"repo": repos_by_lower[repo.lower()]["slug"], "number": num})

    return user, validated_groups, repos_by_lower, validated_selected


def _gh_search_page(query: str, cursor: str | None = None) -> dict:
    cmd = ["gh", "api", "graphql", "-f", f"query={MERGED_GQL}", "-f", f"q={query}"]
    if cursor:
        cmd.extend(["-f", f"cursor={cursor}"])
    proc = subprocess.run(cmd, check=True, capture_output=True, text=True)
    data = json.loads(proc.stdout)
    if data.get("errors"):
        raise RuntimeError(f"GitHub GraphQL errors for {query!r}: {data['errors']}")
    search = (data.get("data") or {}).get("search")
    if not isinstance(search, dict):
        raise RuntimeError(f"Unexpected GitHub GraphQL response for {query!r}")
    return search


def _drain_pages(query: str, first: dict, raw_nodes: list[dict]) -> None:
    expected_count = first.get("issueCount")
    if not isinstance(expected_count, int) or isinstance(expected_count, bool) or expected_count < 0:
        raise RuntimeError(f"GraphQL search missing valid issueCount for {query!r}")
    window_seen: set[tuple[str, int]] = set()
    seen_cursors: set[str] = set()
    page = first
    while True:
        page_count = page.get("issueCount")
        if not isinstance(page_count, int) or isinstance(page_count, bool) or page_count != expected_count:
            raise RuntimeError(
                f"GraphQL search issueCount changed for {query!r}: expected {expected_count}, got {page_count!r}"
            )
        nodes = page.get("nodes")
        if not isinstance(nodes, list):
            raise RuntimeError(f"GraphQL search missing nodes list for {query!r}")
        for node in nodes:
            if not isinstance(node, dict):
                continue
            raw_nodes.append(node)
            repo = str((node.get("repository") or {}).get("nameWithOwner") or "").strip().lower()
            num = node.get("number")
            if repo and isinstance(num, int) and not isinstance(num, bool) and num > 0:
                window_seen.add((repo, num))
        info = page.get("pageInfo")
        if not isinstance(info, dict) or not isinstance(info.get("hasNextPage"), bool):
            raise RuntimeError(f"GraphQL search missing valid pageInfo for {query!r}")
        if not info["hasNextPage"]:
            break
        cursor = info.get("endCursor")
        if not cursor or not isinstance(cursor, str):
            raise RuntimeError(f"GraphQL pageInfo missing endCursor for {query!r}")
        if cursor in seen_cursors:
            raise RuntimeError(f"GraphQL pagination repeated cursor for {query!r}: {cursor!r}")
        seen_cursors.add(cursor)
        page = _gh_search_page(query, cursor=cursor)
    if len(window_seen) < expected_count:
        raise RuntimeError(
            f"Incomplete search results for {query!r}: expected {expected_count}, got {len(window_seen)}"
        )


def _fetch_window(base_q: str, start: date, end: date, raw_nodes: list[dict]) -> None:
    window_q = f"{base_q} merged:{start.isoformat()}..{end.isoformat()}"
    first = _gh_search_page(window_q)
    if int(first.get("issueCount") or 0) > 900:
        if start >= end:
            raise RuntimeError(f"More than 900 merged PRs on {start.isoformat()}; refine query.")
        mid = start + timedelta(days=(end - start).days // 2)
        _fetch_window(base_q, start, mid, raw_nodes)
        _fetch_window(base_q, mid + timedelta(days=1), end, raw_nodes)
        return
    _drain_pages(window_q, first, raw_nodes)


def fetch_live_nodes(user: str) -> list[dict]:
    base_q = f"is:pr is:merged is:public author:{user} -user:{user}"
    raw_nodes: list[dict] = []
    first = _gh_search_page(base_q)
    if int(first.get("issueCount") or 0) <= 900:
        _drain_pages(base_q, first, raw_nodes)
    else:
        end = datetime.now(timezone.utc).date() + timedelta(days=1)
        _fetch_window(base_q, date(2015, 1, 1), end, raw_nodes)
    return raw_nodes


def load_fixture_nodes(fixture_path: pathlib.Path) -> list[dict]:
    raw = json.loads(fixture_path.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise ValueError("Fixture file must contain a JSON list of pull request nodes.")
    return [n for n in raw if isinstance(n, dict)]


def verify_and_index_prs(
    nodes: list[dict],
    user: str,
    repos_by_lower: dict[str, dict],
) -> tuple[dict[tuple[str, int], dict], dict[str, list[dict]]]:
    user_l = user.lower()
    by_key: dict[tuple[str, int], dict] = {}
    for node in nodes:
        repo_obj = node.get("repository") or {}
        if repo_obj.get("isPrivate") is not False:
            continue
        repo = str(repo_obj.get("nameWithOwner") or "").strip()
        repo_l = repo.lower()
        if repo_l not in repos_by_lower:
            continue
        author = str((node.get("author") or {}).get("login") or "").strip()
        if author.lower() != user_l:
            continue
        merged_at = str(node.get("mergedAt") or "").strip()
        num = node.get("number")
        if not merged_at or not isinstance(num, int) or isinstance(num, bool) or num <= 0:
            continue
        merged_dt = parse_iso_utc(merged_at)
        canonical_slug = repos_by_lower[repo_l]["slug"]
        by_key[(repo_l, num)] = {
            "repo": canonical_slug,
            "number": num,
            "merged_dt": merged_dt,
        }

    by_repo: dict[str, list[dict]] = {key: [] for key in repos_by_lower}
    for pr in by_key.values():
        by_repo[pr["repo"].lower()].append(pr)
    return by_key, by_repo


def validate_references(
    user: str,
    groups: list[dict],
    selected: list[dict],
    by_key: dict[tuple[str, int], dict],
    by_repo: dict[str, list[dict]],
    readme_path: pathlib.Path,
) -> None:
    missing_repos = [
        entry["slug"]
        for grp in groups
        for entry in grp["repos"]
        if not by_repo.get(entry["slug"].lower())
    ]
    if missing_repos:
        raise ValueError(f"Incomplete results: no verified merged PRs for {missing_repos}")

    readme_text = readme_path.read_text(encoding="utf-8")
    for item in selected:
        key = (item["repo"].lower(), item["number"])
        if key not in by_key:
            raise ValueError(f"Selected PR not verified as public merged by {user}: {item['repo']}#{item['number']}")
        pr_url = f"https://github.com/{by_key[key]['repo']}/pull/{item['number']}"
        if pr_url not in readme_text:
            raise ValueError(f"Selected PR URL missing from README.md: {pr_url}")

    if "UPSTREAM.md" not in readme_text:
        raise ValueError("README.md must link to UPSTREAM.md.")


def render_upstream_md(
    user: str,
    groups: list[dict],
    by_repo: dict[str, list[dict]],
) -> str:
    author_q = quote(f"is:pr is:merged author:{user}", safe=":")
    lines = [
        "# Merged pull requests",
        "",
        "Each project links to my merged pull requests. The second link opens the most recent one.",
    ]
    for grp in groups:
        lines.extend(["", f"## {grp['name']}", ""])
        for entry in grp["repos"]:
            slug = entry["slug"]
            label = entry["label"]
            latest = max(by_repo[slug.lower()], key=lambda p: (p["merged_dt"], p["number"]))
            search_url = f"https://github.com/{slug}/pulls?q={author_q}"
            pr_url = f"https://github.com/{slug}/pull/{latest['number']}"
            lines.append(f"- [{label}]({search_url}) \u00b7 [Latest merge #{latest['number']}]({pr_url})")
    lines.append("")
    return "\n".join(lines)


def write_atomic(path: pathlib.Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=".upstream-", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        os.replace(tmp_name, path)
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=pathlib.Path, default=DEFAULT_CONFIG)
    parser.add_argument("--readme", type=pathlib.Path, default=DEFAULT_README)
    parser.add_argument("--output", type=pathlib.Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--fixture", type=pathlib.Path, default=None)
    parser.add_argument("--check", action="store_true", help="Exit 1 if output would change.")
    parser.add_argument("--dry-run", action="store_true", help="Print status without writing.")
    args = parser.parse_args()

    user, groups, repos_by_lower, selected = load_and_validate_config(args.config)
    nodes = load_fixture_nodes(args.fixture) if args.fixture else fetch_live_nodes(user)
    by_key, by_repo = verify_and_index_prs(nodes, user, repos_by_lower)
    validate_references(user, groups, selected, by_key, by_repo, args.readme)

    rendered = render_upstream_md(user, groups, by_repo).encode("utf-8")
    current = args.output.read_bytes() if args.output.exists() else None
    if current == rendered:
        print("UPSTREAM.md is up to date.")
        return 0

    if args.check:
        print("UPSTREAM.md is out of date.", file=sys.stderr)
        return 1
    if args.dry_run:
        print("Dry run: UPSTREAM.md would be updated.")
        return 0

    write_atomic(args.output, rendered)
    print(f"Updated {args.output.name} ({len(repos_by_lower)} projects).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
