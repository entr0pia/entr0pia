# AGENTS.md

## Project Overview

GitHub Profile repository for `entr0pia`. A scheduled GitHub Action runs a Python pipeline managed by `uv` to fetch profile metrics, compute per-language added/deleted code lines from the user's own Git commits, pull daily token usage from `vibefriends.com`, render light/dark transparent SVGs, and update marker-delimited sections in `README.md`.

### Architecture

- `scripts/config.py`: Paths, env-driven constants, language extension/filename maps, Linguist colors, ignored file/dir rules, numstat rename normalization, and `DEMO_LANGUAGE_TOTALS`.
- `scripts/github_stats.py`: GitHub GraphQL queries for all-time commit counts (year-by-year), owned repo stars, issues, PRs, contributed repos, and candidate repo discovery.
- `scripts/code_lines.py`: Bare blobless cloning (`git clone --bare --filter=blob:none`), `git log --all --no-merges --regexp-ignore-case --author=... --numstat`, private repo name redaction (`private:<sha256[:16]>`), per-repo daily cache, and idempotent rolling-window updates.
- `scripts/vibe_usage.py`: `vibefriends.com/api/usage` client with retry/backoff, `Asia/Shanghai` day bucketing, cached + non-cached token aggregation (`all_tokens`), and incremental cache updates starting from `2026-01-01`.
- `scripts/render_svg.py`: Pure-SVG generator for the rolling 53-week `Vibe Usage` dot-matrix heatmap (`assets/vibe-usage-{light,dark}.svg`) and `get_rolling_year_bounds()`.
- `scripts/render_pie.py`: `matplotlib` (`Agg`, `svg.fonttype="none"`) transparent donut chart panel generator (top 4 languages + `Other`).
- `scripts/render_overview.py`: Composite single-row SVG generator combining vertical GitHub activities and language breakdown with a light divider (`assets/overview-{light,dark}.svg`).
- `scripts/main.py`: CLI entrypoint coordinating API fetches, cache updates, SVG rendering, and `README.md` marker replacements.
- `.github/workflows/update-stats.yml`: Daily cron (`17 16 * * *`, 00:17 Asia/Shanghai) and manual `workflow_dispatch` with optional `force_full` boolean input.
- `data/`: Committed JSON caches (`github_stats.json`, `vibe_usage_cache.json`, and `code_lines_cache.json` once first real scan runs on CI).
- `assets/`: Committed theme-aware transparent SVGs (`overview-{light,dark}.svg`, `vibe-usage-{light,dark}.svg`).

## Setup Commands

- Install dependencies: `uv sync`
- Python requirement: `>=3.11` with `matplotlib`, `requests`, and `tzdata` (needed on Windows for `ZoneInfo("Asia/Shanghai")`).

## Common Commands

On Windows PowerShell, prefix with `$env:PYTHONUTF8=1;` to avoid encoding issues.

- Full local run with sample code lines (does not clone repos or write `data/code_lines_cache.json`):
  `uv run python -m scripts.main --force-full --demo-code-lines`
- Incremental run reusing existing caches where possible:
  `uv run python -m scripts.main`
- Re-render SVGs and update `README.md` from existing JSON caches only:
  `uv run python -m scripts.main --render-only`
- Re-render with sample language chart:
  `uv run python -m scripts.main --render-only --demo-code-lines`
- Skip specific stages: `--skip-code-lines`, `--skip-vibe`
- Rebuild all caches from scratch: `--force-full`

## Environment Variables & Secrets

- `STATS_TOKEN`: GitHub PAT with `repo` and `read:org` scopes for private repos and full contribution counts. Local fallback order in `scripts/main.py`: `STATS_TOKEN` → `GH_TOKEN` → `GITHUB_TOKEN` → `gh auth token`.
- `VIBE_USAGE_TOKEN`: Bearer token for `https://vibefriends.com/api/usage`.
- `GITHUB_USERNAME`: Defaults to `entr0pia`.
- `AUTHOR_PATTERNS`: Comma-separated git `--author` patterns. Defaults to `entr0pia,u0jglqhh@duck.com,风沐白`.
- `STATS_TIMEZONE`: Defaults to `Asia/Shanghai`.
- `INCREMENTAL_DAYS`: Rolling recompute window in days. Defaults to `3`.

## Caching & Idempotency Rules

- `code_lines_cache.json` (schema v2) stores per-repo commits keyed by hashed SHA-256 commit ID with `date`, `at` (author timestamp), and `langs`, deduplicating across repositories by commit ID and `(at, langs)` fingerprint during total aggregation. `vibe_usage_cache.json` stores daily buckets keyed by `YYYY-MM-DD` in `STATS_TIMEZONE`.
- First run scans full history (`vibe_usage` starts at `2026-01-01`). Subsequent runs overwrite only the last `INCREMENTAL_DAYS` days and recompute totals from daily buckets so re-runs never double-count.
- `code_lines.py` skips cloning already-cached repos whose `pushed_at` is unchanged and older than the cutoff.
- Never write fake or sample data into `data/code_lines_cache.json`. `--demo-code-lines` must leave that file untouched so the first CI run executes a real full scan.

## README & Visualization Conventions

- `README.md` must stay in English with no CJK characters.
- Prefer GitHub-sanitized HTML for structured text (`<table>`, `<sub>`, `<h3>`, `<kbd>`, `<b>`, `<picture>`). Do not use `style=`, `class=`, `<style>`, or `<script>`.
- Keep the auto-updated comment markers intact in `README.md`:
  - `<!-- OVERVIEW:START -->` … `<!-- OVERVIEW:END -->`
  - `<!-- VIBE_SUMMARY:START -->` … `<!-- VIBE_SUMMARY:END -->`
- Keep SVGs transparent with matching light and dark variants, no outer card borders, and English labels only.
- `Vibe Usage` is a rolling 53-week grid ending today with `Mon` / `Wed` / `Fri` on the left, dynamic `Dec`–`Dec` month labels on top, `Less` … `More` at bottom-right, and blank bottom-left.
- `VIBE_SUMMARY` displays `Total` without a hardcoded year, `Active Days`, and `Daily Avg` calculated over active days only (`all_tokens > 0`).

## Verification Checks

Run before submitting changes (no pytest suite is configured yet):

- Verify generated SVGs are valid XML and contain no CJK text:
  `uv run python -c "import pathlib, re, xml.etree.ElementTree as ET; svgs=sorted(pathlib.Path('assets').glob('*.svg')); [ET.parse(s) for s in svgs]; cjk=re.compile(r'[\u4e00-\u9fff]'); assert not any(cjk.search(s.read_text(encoding='utf-8')) for s in svgs); print('OK:', [s.name for s in svgs])"`
- Verify `README.md` has no CJK text and no stripped CSS attributes:
  `uv run python -c "import pathlib, re; rd=pathlib.Path('README.md').read_text(encoding='utf-8'); assert not re.search(r'[\u4e00-\u9fff]', rd); assert not re.search(r'\b(style|class)\s*=|<\s*style\b', rd, re.I); print('README OK')"`
- Confirm no secrets were committed: `rg 'vbu_' .` should return no matches.

## Code Style & Constraints

- Keep every Python file under 600 lines.
- Use `from __future__ import annotations`, type hints, and `pathlib.Path`.
- Keep `plt.rcParams["svg.fonttype"] = "none"` in `scripts/render_pie.py` so text remains crisp in SVG outputs across Linux CI and local Windows.
- Never log or write raw tokens or private repository names. Private repos must always use `make_repo_key()` hashes in logs and cache files.

## CI/CD & Git

- `.github/workflows/update-stats.yml` commits only `README.md`, `data/`, and `assets/` when `git diff --cached` is non-empty.
- Dependencies in `pyproject.toml` use upper bounds (`<4`, `<3`); `uv.lock` is intentionally not tracked so CI resolves from official PyPI.
- Do not run `git add`, `git commit`, `git push`, or `gh secret set` without explicit user approval.
