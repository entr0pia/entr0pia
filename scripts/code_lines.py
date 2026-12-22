from __future__ import annotations

import base64
import hashlib
import json
import os
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from .config import (
    AUTHOR_PATTERNS,
    CODE_LINES_CACHE_PATH,
    CODE_LINES_SCHEMA_VERSION,
    EXCLUDED_LANGUAGES,
    INCREMENTAL_DAYS,
    LANGUAGE_ALIASES,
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


def _build_git_env(token: str | None) -> dict[str, str]:
    """Pass Git auth via GIT_CONFIG_* env vars so tokens never appear in argv/logs."""
    env = os.environ.copy()
    env["GIT_TERMINAL_PROMPT"] = "0"
    configs = [
        ("credential.helper", ""),
        ("core.quotepath", "false"),
    ]
    if token:
        configs.append(("http.https://github.com/.extraHeader", _build_auth_header(token)))
    env["GIT_CONFIG_COUNT"] = str(len(configs))
    for idx, (key, value) in enumerate(configs):
        env[f"GIT_CONFIG_KEY_{idx}"] = key
        env[f"GIT_CONFIG_VALUE_{idx}"] = value
    return env


def _run_git_text(
    cmd: list[str],
    env: dict[str, str],
    timeout: int,
    label: str,
    stdin_text: str | None = None,
) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            cmd,
            input=stdin_text,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"{label} timed out after {timeout}s") from exc


def _accumulate_numstat_line(line: str, langs_map: dict[str, list[int]]) -> None:
    parts = line.split("\t", 2)
    if len(parts) != 3:
        return
    added_str, deleted_str, raw_path = parts
    if added_str == "-" or deleted_str == "-":
        return
    lang = classify_file(raw_path)
    if not lang:
        return
    try:
        added = int(added_str)
        deleted = int(deleted_str)
    except ValueError:
        return
    bucket = langs_map.get(lang)
    if bucket is None:
        langs_map[lang] = [added, deleted]
    else:
        bucket[0] += added
        bucket[1] += deleted


def clone_bare_blobless(
    repo_url: str,
    dest_dir: Path,
    token: str | None = None,
    timeout: int = 120,
) -> None:
    cmd = ["git", "clone", "--bare", "--filter=blob:none", "--quiet", repo_url, str(dest_dir)]
    result = _run_git_text(cmd, env=_build_git_env(token), timeout=timeout, label="git clone")
    if result.returncode != 0:
        raise RuntimeError(f"git clone failed with exit code {result.returncode}")


def scan_git_dir(
    git_dir: Path,
    author_patterns: list[str],
    tz_name: str,
    since_ts: int | None = None,
    min_date: str | None = None,
    token: str | None = None,
    timeout: int = 180,
) -> dict[str, dict[str, Any]]:
    """Two-pass scan: filter code paths via --name-only, then fetch numstat only for matches."""
    env = _build_git_env(token)
    list_cmd = [
        "git",
        "--git-dir",
        str(git_dir),
        "log",
        "--all",
        "--root",
        "--no-merges",
        "--regexp-ignore-case",
    ]
    if since_ts is not None:
        list_cmd.append(f"--since=@{since_ts}")
    for pattern in author_patterns:
        list_cmd.append(f"--author={pattern}")
    list_cmd.extend(["--name-only", "--pretty=tformat:COMMIT\t%H\t%at\t%ct"])

    list_res = _run_git_text(list_cmd, env=env, timeout=timeout, label="git log")
    if list_res.returncode != 0:
        stderr = (list_res.stderr or "").strip()
        if "does not have any commits yet" in stderr.lower():
            return {}
        raise RuntimeError(f"git log failed with exit code {list_res.returncode}: {stderr[:200]}")

    tz = ZoneInfo(tz_name)
    seen_shas: set[str] = set()
    # sha -> (cid, commit_date, at_ts, all_paths, matched_paths)
    candidates: dict[str, tuple[str, str, int, list[str], list[str]]] = {}
    current_sha: str | None = None
    skip_commit = False

    for line in list_res.stdout.splitlines():
        if not line:
            continue
        if line.startswith("COMMIT\t"):
            parts = line.split("\t")
            if len(parts) < 4:
                skip_commit = True
                current_sha = None
                continue
            sha, at_str, ct_str = parts[1], parts[2], parts[3]
            if sha in seen_shas:
                skip_commit = True
                current_sha = None
                continue
            seen_shas.add(sha)
            try:
                at_ts = int(at_str)
                commit_date = datetime.fromtimestamp(int(ct_str), tz=tz).strftime("%Y-%m-%d")
            except ValueError:
                skip_commit = True
                current_sha = None
                continue
            if min_date and commit_date < min_date:
                skip_commit = True
                current_sha = None
            else:
                skip_commit = False
                current_sha = sha
                cid = hashlib.sha256(sha.encode("utf-8")).hexdigest()[:16]
                candidates[sha] = (cid, commit_date, at_ts, [], [])
            continue

        if skip_commit or current_sha is None:
            continue
        _, _, _, all_paths, matched_paths = candidates[current_sha]
        all_paths.append(line)
        if classify_file(line) is not None:
            matched_paths.append(line)

    commits: dict[str, dict[str, Any]] = {}
    sha_to_langs: dict[str, dict[str, list[int]]] = {}
    pure_shas: list[str] = []
    mixed_commits: list[tuple[str, list[str]]] = []

    for sha, (cid, commit_date, at_ts, all_paths, matched_paths) in candidates.items():
        if not matched_paths:
            continue
        langs_map: dict[str, list[int]] = {}
        commits[cid] = {"date": commit_date, "at": at_ts, "langs": langs_map}
        sha_to_langs[sha] = langs_map
        if len(matched_paths) == len(all_paths):
            pure_shas.append(sha)
        else:
            mixed_commits.append((sha, matched_paths))

    if pure_shas:
        dt_cmd = [
            "git",
            "--git-dir",
            str(git_dir),
            "diff-tree",
            "--no-commit-id",
            "--numstat",
            "-r",
            "--root",
            "--pretty=tformat:COMMIT\t%H",
            "--stdin",
        ]
        dt_res = _run_git_text(
            dt_cmd,
            env=env,
            timeout=timeout,
            label="git diff-tree",
            stdin_text="\n".join(pure_shas) + "\n",
        )
        if dt_res.returncode != 0:
            stderr = (dt_res.stderr or "").strip()
            raise RuntimeError(f"git diff-tree failed with exit code {dt_res.returncode}: {stderr[:200]}")
        cur_langs: dict[str, list[int]] | None = None
        for line in dt_res.stdout.splitlines():
            if not line:
                continue
            if line.startswith("COMMIT\t"):
                cur_langs = sha_to_langs.get(line.split("\t", 1)[1])
                continue
            if cur_langs is not None:
                _accumulate_numstat_line(line, cur_langs)

    chunk_size = 64
    for sha, paths in mixed_commits:
        langs_map = sha_to_langs[sha]
        for start in range(0, len(paths), chunk_size):
            chunk = paths[start : start + chunk_size]
            dt_cmd = [
                "git",
                "--git-dir",
                str(git_dir),
                "diff-tree",
                "--no-commit-id",
                "--numstat",
                "-r",
                "--root",
                sha,
                "--",
                *[f":(literal){p}" for p in chunk],
            ]
            dt_res = _run_git_text(dt_cmd, env=env, timeout=timeout, label="git diff-tree")
            if dt_res.returncode != 0:
                stderr = (dt_res.stderr or "").strip()
                raise RuntimeError(
                    f"git diff-tree failed with exit code {dt_res.returncode}: {stderr[:200]}"
                )
            for line in dt_res.stdout.splitlines():
                if line:
                    _accumulate_numstat_line(line, langs_map)

    filtered = {cid: info for cid, info in commits.items() if info["langs"]}
    return dict(sorted(filtered.items(), key=lambda item: (item[1]["date"], item[0])))


def _aggregate_totals(repos_cache: dict[str, Any]) -> tuple[dict[str, list[int]], int, int]:
    """Aggregate [added, deleted] per language with cross-repo commit deduplication."""
    totals: dict[str, list[int]] = {}
    seen_cids: set[str] = set()
    other_repo_fps: set[tuple[int, tuple[tuple[str, int, int], ...]]] = set()
    unique_commits = 0
    deduped_commits = 0

    ordered_repos = sorted(
        repos_cache.items(),
        key=lambda item: (item[0].startswith("private:"), item[0].lower()),
    )
    for _, entry in ordered_repos:
        repo_fps: list[tuple[int, tuple[tuple[str, int, int], ...]]] = []
        for cid, info in (entry.get("commits") or {}).items():
            langs = info.get("langs") or {}
            if not langs:
                continue
            at_ts = int(info.get("at", 0) or 0)
            fp = (
                at_ts,
                tuple(sorted((lang, int(c[0]), int(c[1])) for lang, c in langs.items())),
            )
            if cid in seen_cids or (at_ts > 0 and fp in other_repo_fps):
                deduped_commits += 1
                continue
            seen_cids.add(cid)
            if at_ts > 0:
                repo_fps.append(fp)
            unique_commits += 1
            for lang, counts in langs.items():
                canonical = LANGUAGE_ALIASES.get(lang, lang)
                if canonical in EXCLUDED_LANGUAGES:
                    continue
                if canonical not in totals:
                    totals[canonical] = [int(counts[0]), int(counts[1])]
                else:
                    totals[canonical][0] += int(counts[0])
                    totals[canonical][1] += int(counts[1])
        other_repo_fps.update(repo_fps)

    sorted_totals = dict(sorted(totals.items(), key=lambda item: (-item[1][0], item[0])))
    return sorted_totals, unique_commits, deduped_commits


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
        fresh_commits = scan_git_dir(
            local_repo_path,
            author_patterns=author_patterns,
            tz_name=tz_name,
            since_ts=since_ts if is_incremental else None,
            min_date=window_start_str if is_incremental else None,
        )
    else:
        url = f"https://github.com/{repo.full_name}.git"
        with tempfile.TemporaryDirectory(
            prefix="entr0pia_stats_",
            ignore_cleanup_errors=True,
        ) as tmp:
            bare_dir = Path(tmp) / "repo.git"
            clone_bare_blobless(url, bare_dir, token=token)
            fresh_commits = scan_git_dir(
                bare_dir,
                author_patterns=author_patterns,
                tz_name=tz_name,
                since_ts=since_ts if is_incremental else None,
                min_date=window_start_str if is_incremental else None,
                token=token,
            )

    if is_incremental and existing_entry is not None:
        merged_commits = {
            cid: info
            for cid, info in (existing_entry.get("commits") or {}).items()
            if (info.get("date") or "") < window_start_str
        }
        merged_commits.update(fresh_commits)
        mode = "incremental"
    else:
        merged_commits = fresh_commits
        mode = "full"

    entry = {
        "pushed_at": repo.pushed_at,
        "scanned_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "commits": dict(sorted(merged_commits.items(), key=lambda item: (item[1]["date"], item[0]))),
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
    totals, unique_commits, deduped_commits = _aggregate_totals(repos_cache)
    cache["totals"] = totals

    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(
        json.dumps(cache, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(
        f"[code_lines] done: full={full_count}, incremental={inc_count}, "
        f"skipped={skipped}, failed={failed_count}, "
        f"unique_commits={unique_commits}, deduped_commits={deduped_commits}"
    )
    return cache
