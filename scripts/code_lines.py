from __future__ import annotations

import base64
import hashlib
import json
import subprocess
import tempfile
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from .config import (
    AUTHOR_PATTERNS,
    CODE_LINES_CACHE_PATH,
    CODE_LINES_SCHEMA_VERSION,
    INCREMENTAL_DAYS,
    TIMEZONE_NAME,
    classify_file,
)
from .github_stats import RepoInfo


def make_repo_key(repo: RepoInfo) -> str:
    """Redact private repository names using a stable SHA-256 digest."""
    if repo.is_private:
        digest = hashlib.sha256(repo.full_name.encode("utf-8")).hexdigest()[:16]
        return f"private:{digest}"
    return repo.full_name


def _parse_iso_utc(ts: str) -> datetime | None:
    if not ts:
        return None
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(timezone.utc)
    except ValueError:
        return None


def _build_auth_header(token: str) -> str:
    raw = f"x-access-token:{token}".encode("utf-8")
    encoded = base64.b64encode(raw).decode("ascii")
    return f"AUTHORIZATION: basic {encoded}"


def clone_bare_blobless(
    repo_url: str,
    dest_dir: Path,
    token: str | None = None,
    timeout: int = 120,
) -> None:
    cmd = ["git", "-c", "credential.helper="]
    if token:
        header = _build_auth_header(token)
        cmd.extend(["-c", f"http.https://github.com/.extraHeader={header}"])
    cmd.extend(["clone", "--bare", "--filter=blob:none", "--quiet", repo_url, str(dest_dir)])

    result = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )
    if result.returncode != 0:
        raise RuntimeError(f"git clone failed with exit code {result.returncode}")


def scan_git_dir(
    git_dir: Path,
    author_patterns: list[str],
    tz_name: str,
    since_ts: int | None = None,
    min_date: str | None = None,
    timeout: int = 180,
) -> dict[str, dict[str, list[int]]]:
    """Run git log --numstat on a git/bare repo and aggregate [added, deleted] by date/lang."""
    cmd = [
        "git",
        "--git-dir",
        str(git_dir),
        "log",
        "--all",
        "--no-merges",
        "--regexp-ignore-case",
    ]
    if since_ts is not None:
        cmd.append(f"--since=@{since_ts}")
    for pattern in author_patterns:
        cmd.append(f"--author={pattern}")
    cmd.extend(["--numstat", "--pretty=tformat:COMMIT\t%H\t%ct"])

    result = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )
    if result.returncode != 0:
        stderr = (result.stderr or "").strip()
        if "does not have any commits yet" in stderr.lower():
            return {}
        raise RuntimeError(f"git log failed with exit code {result.returncode}: {stderr[:200]}")

    tz = ZoneInfo(tz_name)
    daily: dict[str, dict[str, list[int]]] = defaultdict(dict)
    seen_shas: set[str] = set()
    current_date: str | None = None
    skip_commit = False

    for line in result.stdout.splitlines():
        if not line:
            continue
        if line.startswith("COMMIT\t"):
            parts = line.split("\t")
            if len(parts) < 3:
                skip_commit = True
                current_date = None
                continue
            sha, ct_str = parts[1], parts[2]
            if sha in seen_shas:
                skip_commit = True
                current_date = None
                continue
            seen_shas.add(sha)
            try:
                commit_date = datetime.fromtimestamp(int(ct_str), tz=tz).strftime("%Y-%m-%d")
            except ValueError:
                skip_commit = True
                current_date = None
                continue
            if min_date and commit_date < min_date:
                skip_commit = True
                current_date = None
            else:
                skip_commit = False
                current_date = commit_date
            continue

        if skip_commit or current_date is None:
            continue

        parts = line.split("\t", 2)
        if len(parts) != 3:
            continue
        added_str, deleted_str, raw_path = parts
        if added_str == "-" or deleted_str == "-":
            continue
        lang = classify_file(raw_path)
        if not lang:
            continue
        try:
            added = int(added_str)
            deleted = int(deleted_str)
        except ValueError:
            continue
        bucket = daily[current_date].get(lang)
        if bucket is None:
            daily[current_date][lang] = [added, deleted]
        else:
            bucket[0] += added
            bucket[1] += deleted

    return {date_str: dict(langs) for date_str, langs in sorted(daily.items())}


def _aggregate_totals(repos_cache: dict[str, Any]) -> dict[str, list[int]]:
    totals: dict[str, list[int]] = {}
    for entry in repos_cache.values():
        for langs in (entry.get("daily") or {}).values():
            for lang, counts in langs.items():
                if lang not in totals:
                    totals[lang] = [int(counts[0]), int(counts[1])]
                else:
                    totals[lang][0] += int(counts[0])
                    totals[lang][1] += int(counts[1])
    return dict(sorted(totals.items(), key=lambda item: (-item[1][0], item[0])))


def _load_existing_cache(
    cache_path: Path,
    author_patterns: list[str],
    force_full: bool,
) -> dict[str, Any]:
    if force_full or not cache_path.exists():
        return {
            "schema_version": CODE_LINES_SCHEMA_VERSION,
            "author_patterns": author_patterns,
            "timezone": TIMEZONE_NAME,
            "updated_at": "",
            "repos": {},
            "totals": {},
        }
    try:
        data = json.loads(cache_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {
            "schema_version": CODE_LINES_SCHEMA_VERSION,
            "author_patterns": author_patterns,
            "timezone": TIMEZONE_NAME,
            "updated_at": "",
            "repos": {},
            "totals": {},
        }
    if (
        data.get("schema_version") != CODE_LINES_SCHEMA_VERSION
        or data.get("author_patterns") != author_patterns
    ):
        return {
            "schema_version": CODE_LINES_SCHEMA_VERSION,
            "author_patterns": author_patterns,
            "timezone": TIMEZONE_NAME,
            "updated_at": "",
            "repos": {},
            "totals": {},
        }
    return data


def _process_single_repo(
    repo: RepoInfo,
    repo_key: str,
    existing_entry: dict[str, Any] | None,
    token: str | None,
    author_patterns: list[str],
    tz_name: str,
    window_start_str: str,
    since_ts: int,
    force_full: bool,
    local_repo_path: Path | None = None,
) -> tuple[str, dict[str, Any], str]:
    is_incremental = existing_entry is not None and not force_full
    if local_repo_path is not None:
        fresh_daily = scan_git_dir(
            local_repo_path,
            author_patterns=author_patterns,
            tz_name=tz_name,
            since_ts=since_ts if is_incremental else None,
            min_date=window_start_str if is_incremental else None,
        )
    else:
        url = f"https://github.com/{repo.full_name}.git"
        with tempfile.TemporaryDirectory(prefix="entr0pia_stats_") as tmp:
            bare_dir = Path(tmp) / "repo.git"
            clone_bare_blobless(url, bare_dir, token=token)
            fresh_daily = scan_git_dir(
                bare_dir,
                author_patterns=author_patterns,
                tz_name=tz_name,
                since_ts=since_ts if is_incremental else None,
                min_date=window_start_str if is_incremental else None,
            )

    if is_incremental and existing_entry is not None:
        merged_daily = {
            date_str: langs
            for date_str, langs in (existing_entry.get("daily") or {}).items()
            if date_str < window_start_str
        }
        merged_daily.update(fresh_daily)
        mode = "incremental"
    else:
        merged_daily = fresh_daily
        mode = "full"

    entry = {
        "pushed_at": repo.pushed_at,
        "scanned_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "daily": dict(sorted(merged_daily.items())),
    }
    return repo_key, entry, mode


def update_code_lines_cache(
    repos: list[RepoInfo],
    token: str | None,
    cache_path: Path = CODE_LINES_CACHE_PATH,
    author_patterns: list[str] | None = None,
    force_full: bool = False,
    incremental_days: int = INCREMENTAL_DAYS,
    tz_name: str = TIMEZONE_NAME,
    max_workers: int = 4,
    local_paths: dict[str, Path] | None = None,
    now_dt: datetime | None = None,
) -> dict[str, Any]:
    """Update per-repo daily code line cache and recompute totals idempotently."""
    patterns = author_patterns or AUTHOR_PATTERNS
    cache = _load_existing_cache(cache_path, patterns, force_full=force_full)
    repos_cache: dict[str, Any] = cache.setdefault("repos", {})

    tz = ZoneInfo(tz_name)
    current_local = now_dt.astimezone(tz) if now_dt else datetime.now(tz)
    window_start_date = current_local.date() - timedelta(days=incremental_days)
    window_start_str = window_start_date.isoformat()
    window_start_local = datetime(
        window_start_date.year,
        window_start_date.month,
        window_start_date.day,
        tzinfo=tz,
    )
    push_cutoff_utc = (window_start_local - timedelta(days=1)).astimezone(timezone.utc)
    since_ts = int((window_start_local - timedelta(days=1)).timestamp())

    tasks: list[tuple[RepoInfo, str, dict[str, Any] | None]] = []
    skipped = 0

    for repo in repos:
        repo_key = make_repo_key(repo)
        existing = repos_cache.get(repo_key)
        if existing is not None and not force_full:
            pushed_dt = _parse_iso_utc(repo.pushed_at)
            if (
                repo.pushed_at == existing.get("pushed_at")
                and pushed_dt is not None
                and pushed_dt < push_cutoff_utc
            ):
                skipped += 1
                continue
        tasks.append((repo, repo_key, existing))

    full_count = 0
    inc_count = 0
    failed_count = 0

    with ThreadPoolExecutor(max_workers=max(1, max_workers)) as pool:
        future_map = {
            pool.submit(
                _process_single_repo,
                repo,
                repo_key,
                existing,
                token,
                patterns,
                tz_name,
                window_start_str,
                since_ts,
                force_full,
                (local_paths or {}).get(repo.full_name),
            ): repo_key
            for repo, repo_key, existing in tasks
        }
        for future in as_completed(future_map):
            repo_key = future_map[future]
            try:
                key, entry, mode = future.result()
                repos_cache[key] = entry
                if mode == "full":
                    full_count += 1
                else:
                    inc_count += 1
            except Exception as exc:
                failed_count += 1
                print(f"[code_lines] skipped {repo_key}: {exc}")

    cache["schema_version"] = CODE_LINES_SCHEMA_VERSION
    cache["author_patterns"] = patterns
    cache["timezone"] = tz_name
    cache["updated_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    cache["totals"] = _aggregate_totals(repos_cache)

    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(
        json.dumps(cache, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(
        f"[code_lines] done: full={full_count}, incremental={inc_count}, "
        f"skipped={skipped}, failed={failed_count}"
    )
    return cache
