from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
from pathlib import Path
from typing import Any

from .code_lines import update_code_lines_cache
from .config import (
    ASSETS_DIR,
    CODE_LINES_CACHE_PATH,
    DEMO_LANGUAGE_TOTALS,
    GITHUB_STATS_CACHE_PATH,
    GITHUB_USERNAME,
    REPO_ROOT,
    TIMEZONE_NAME,
    VIBE_USAGE_CACHE_PATH,
)
from .github_stats import (
    fetch_github_stats_and_repos,
    load_github_stats,
    save_github_stats,
)
from .render_pie import render_language_pie_svgs
from .render_svg import format_compact, get_rolling_year_bounds, render_vibe_usage_svgs
from .vibe_usage import update_vibe_usage_cache

README_PATH = REPO_ROOT / "README.md"


def _resolve_github_token() -> str | None:
    for env_key in ("STATS_TOKEN", "GH_TOKEN", "GITHUB_TOKEN"):
        val = os.getenv(env_key, "").strip()
        if val:
            return val
    try:
        res = subprocess.run(
            ["gh", "auth", "token"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        if res.returncode == 0 and res.stdout.strip():
            return res.stdout.strip()
    except OSError:
        pass
    return None


def _load_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _replace_section(content: str, marker: str, body: str) -> str:
    pattern = re.compile(
        rf"(<!--\s*{re.escape(marker)}:START\s*-->)(.*?)(<!--\s*{re.escape(marker)}:END\s*-->)",
        re.DOTALL,
    )
    if not pattern.search(content):
        raise RuntimeError(f"Marker {marker} not found in {README_PATH}")
    return pattern.sub(rf"\1\n{body}\n\3", content, count=1)


def update_readme(
    stats_dict: dict[str, Any],
    language_totals: dict[str, list[int]],
    vibe_data: dict[str, Any],
    readme_path: Path = README_PATH,
) -> None:
    commits = int(stats_dict.get("total_commits", 0))
    stars = int(stats_dict.get("total_stars", 0))
    issues = int(stats_dict.get("total_issues", 0))
    prs = int(stats_dict.get("total_prs", 0))
    repos = int(stats_dict.get("contributed_repos", 0))
    stats_table = (
        "<table>\n"
        "  <tr>\n"
        f'    <td width="168" align="center"><sub>COMMITS</sub><br/><h3>{commits:,}</h3></td>\n'
        f'    <td width="168" align="center"><sub>STARS</sub><br/><h3>{stars:,}</h3></td>\n'
        f'    <td width="168" align="center"><sub>ISSUES</sub><br/><h3>{issues:,}</h3></td>\n'
        f'    <td width="168" align="center"><sub>PULL REQUESTS</sub><br/><h3>{prs:,}</h3></td>\n'
        f'    <td width="168" align="center"><sub>CONTRIBUTED</sub><br/><h3>{repos:,}</h3></td>\n'
        "  </tr>\n"
        "</table>"
    )

    total_added = 0
    lang_count = 0
    for counts in language_totals.values():
        added = int(counts[0]) if isinstance(counts, (list, tuple)) else int(counts)
        if added > 0:
            total_added += added
            lang_count += 1

    code_summary = (
        f"<p><kbd>Added</kbd>&nbsp;&nbsp;<b>{total_added:,}</b> lines"
        f"&nbsp;&nbsp;·&nbsp;&nbsp;<kbd>Languages</kbd>&nbsp;&nbsp;<b>{lang_count}</b></p>"
    )

    grid_start, today = get_rolling_year_bounds(TIMEZONE_NAME)
    start_str = grid_start.isoformat()
    today_str = today.isoformat()
    daily = vibe_data.get("daily") or {}
    total_tokens = 0
    active_days = 0
    for date_str, entry in daily.items():
        if not (start_str <= date_str <= today_str):
            continue
        val = int(entry.get("all_tokens", 0) or 0)
        total_tokens += val
        if val > 0:
            active_days += 1
    daily_avg = round(total_tokens / active_days) if active_days > 0 else 0
    vibe_summary = (
        f"<p><kbd>Total</kbd>&nbsp;&nbsp;<b>{format_compact(total_tokens)}</b> tokens"
        f"&nbsp;&nbsp;·&nbsp;&nbsp;<kbd>Active Days</kbd>&nbsp;&nbsp;<b>{active_days}</b>"
        f"&nbsp;&nbsp;·&nbsp;&nbsp;<kbd>Daily Avg</kbd>&nbsp;&nbsp;<b>{format_compact(daily_avg)}</b></p>"
    )

    content = readme_path.read_text(encoding="utf-8")
    content = _replace_section(content, "GITHUB_STATS", stats_table)
    content = _replace_section(content, "CODE_LINES_SUMMARY", code_summary)
    content = _replace_section(content, "VIBE_SUMMARY", vibe_summary)
    readme_path.write_text(content, encoding="utf-8")
    print(f"[readme] updated {readme_path}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Update GitHub profile stats, README, and SVGs.")
    parser.add_argument(
        "--force-full",
        action="store_true",
        help="Ignore incremental window and rebuild caches from scratch.",
    )
    parser.add_argument(
        "--skip-code-lines",
        action="store_true",
        help="Skip cloning/scanning repos and reuse existing code lines cache.",
    )
    parser.add_argument(
        "--demo-code-lines",
        action="store_true",
        help="Render sample language chart without scanning repos or writing code_lines_cache.json.",
    )
    parser.add_argument(
        "--skip-vibe",
        action="store_true",
        help="Skip Vibe Usage API fetch and reuse existing cache.",
    )
    parser.add_argument(
        "--render-only",
        action="store_true",
        help="Only regenerate SVGs and README text from existing cached JSON files.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    stats_dict: dict[str, Any]
    language_totals: dict[str, list[int]]
    vibe_data: dict[str, Any]

    if args.render_only:
        stats_dict = load_github_stats(GITHUB_STATS_CACHE_PATH) or {}
        if args.demo_code_lines:
            language_totals = DEMO_LANGUAGE_TOTALS
        else:
            language_totals = (_load_json(CODE_LINES_CACHE_PATH)).get("totals") or {}
        vibe_data = _load_json(VIBE_USAGE_CACHE_PATH)
    else:
        gh_token = _resolve_github_token()
        if not gh_token:
            raise RuntimeError("No GitHub token found (set STATS_TOKEN or login via gh CLI).")

        need_repos = not args.skip_code_lines and not args.demo_code_lines
        stats, repos = fetch_github_stats_and_repos(
            gh_token,
            GITHUB_USERNAME,
            include_repos=need_repos,
        )
        save_github_stats(stats, GITHUB_STATS_CACHE_PATH)
        stats_dict = load_github_stats(GITHUB_STATS_CACHE_PATH) or {}
        print(
            f"[github_stats] user={stats.username}, commits={stats.total_commits}, "
            f"stars={stats.total_stars}, issues={stats.total_issues}, "
            f"prs={stats.total_prs}, contributed_repos={stats.contributed_repos}"
        )

        if args.demo_code_lines:
            # Intentionally do NOT write data/code_lines_cache.json in demo mode.
            language_totals = DEMO_LANGUAGE_TOTALS
            print("[code_lines] demo mode: using sample totals (cache untouched)")
        elif args.skip_code_lines:
            language_totals = (_load_json(CODE_LINES_CACHE_PATH)).get("totals") or {}
            print("[code_lines] skipped: reusing existing cache")
        else:
            print(f"[code_lines] scanning {len(repos)} candidate repositories...")
            code_cache = update_code_lines_cache(
                repos=repos,
                token=gh_token,
                cache_path=CODE_LINES_CACHE_PATH,
                force_full=args.force_full,
            )
            language_totals = code_cache.get("totals") or {}

        if args.skip_vibe:
            vibe_data = _load_json(VIBE_USAGE_CACHE_PATH)
            print("[vibe_usage] skipped: reusing existing cache")
        else:
            vibe_token = os.getenv("VIBE_USAGE_TOKEN", "").strip() or None
            vibe_data = update_vibe_usage_cache(
                token=vibe_token,
                cache_path=VIBE_USAGE_CACHE_PATH,
                force_full=args.force_full,
            )

    rendered = []
    rendered.extend(render_language_pie_svgs(language_totals, ASSETS_DIR))
    rendered.extend(render_vibe_usage_svgs(vibe_data, ASSETS_DIR, tz_name=TIMEZONE_NAME))
    update_readme(stats_dict, language_totals, vibe_data)
    print(f"[render] generated {len(rendered)} SVG files in {ASSETS_DIR}")


if __name__ == "__main__":
    main()
