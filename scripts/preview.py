#!/usr/bin/env python3
"""Screenshot a rendered profile the way GitHub shows it: dark and light, desktop and phone.

Usage: uv run scripts/render_dashboard.py --out-dir /tmp/profile && \\
       python3 scripts/preview.py /tmp/profile

Sends README.md through GitHub's Markdown API (`gh`), styles it with github-markdown-css
and saves page-{dark,light}-{desktop,mobile}.png next to it. Needs CHROME_PATH (any
Chromium). It strips <source> tags, so check <picture> selection on the live page.
"""

from __future__ import annotations

import json
import os
import pathlib
import re
import subprocess
import sys

CSS = "https://cdn.jsdelivr.net/npm/github-markdown-css@5.8.1/github-markdown-{theme}.css"
STYLE = "body{{margin:0;background:{bg}}} .wrap{{max-width:878px;margin:0 auto;padding:16px}} .box{{border:1px solid #3d444d55;border-radius:6px;padding:24px}}"


def main() -> int:
    out = pathlib.Path(sys.argv[1]).resolve()
    payload = json.dumps({"text": (out / "README.md").read_text(encoding="utf-8"), "mode": "markdown"})
    body = subprocess.run(["gh", "api", "-X", "POST", "/markdown", "--input", "-"], input=payload, capture_output=True, text=True, check=True).stdout
    body = re.sub(r"<source[^>]*>", "", body)
    for theme, bg in (("dark", "#0d1117"), ("light", "#ffffff")):
        for view, prefix, window in (("desktop", "", "920,2400"), ("mobile", "mobile-", "390,3600")):
            html = re.sub(r"assets/profile-([a-z]+)-light\.svg", rf"assets/profile-\1-{prefix}{theme}.svg", body)
            page = out / f"page-{theme}-{view}.html"
            page.write_text(
                f'<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Profile preview</title>'
                f'<meta name="viewport" content="width=device-width"><link rel="stylesheet" href="{CSS.format(theme=theme)}">'
                f"<style>{STYLE.format(bg=bg)}</style></head><body><main class=\"wrap\"><div class=\"box markdown-body\">{html}</div></main></body></html>",
                encoding="utf-8",
            )
            shot = page.with_suffix(".png")
            subprocess.run(
                [os.environ["CHROME_PATH"], "--headless", "--disable-gpu", "--hide-scrollbars", f"--window-size={window}", f"--screenshot={shot}", f"file://{page}"],
                capture_output=True,
                check=True,
            )
            print(shot)
    return 0


if __name__ == "__main__":
    sys.exit(main())
