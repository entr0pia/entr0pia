from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests

GRAPHQL_ENDPOINT = "https://api.github.com/graphql"


@dataclass(frozen=True)
class RepoInfo:
    full_name: str
    is_private: bool
    is_fork: bool
    is_empty: bool
    created_at: str
    pushed_at: str
    stars: int
    owner_login: str


@dataclass(frozen=True)
class GitHubStats:
    username: str
    display_name: str
    total_commits: int
    total_stars: int
    total_issues: int
    total_prs: int
    contributed_repos: int
    updated_at: str


def _graphql_request(
    session: requests.Session,
    token: str,
    query: str,
    variables: dict[str, Any] | None = None,
) -> dict[str, Any]:
    resp = session.post(
        GRAPHQL_ENDPOINT,
        json={"query": query, "variables": variables or {}},
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
        },
        timeout=30,
    )
    resp.raise_for_status()
    payload = resp.json()
    if payload.get("errors"):
        messages = "; ".join(err.get("message", str(err)) for err in payload["errors"])
        raise RuntimeError(f"GitHub GraphQL error: {messages}")
    return payload["data"]


def _fetch_all_time_commits(
    session: requests.Session,
    token: str,
    start_year: int,
    end_year: int,
) -> int:
    fragments = []
    for year in range(start_year, end_year + 1):
        fragments.append(
            f'y{year}: contributionsCollection('
            f'from: "{year}-01-01T00:00:00Z", to: "{year}-12-31T23:59:59Z") '
            f"{{ totalCommitContributions restrictedContributionsCount }}"
        )
    query = "query { viewer { " + " ".join(fragments) + " } }"
    data = _graphql_request(session, token, query)["viewer"]
    total = 0
    for year in range(start_year, end_year + 1):
        bucket = data.get(f"y{year}") or {}
        total += int(bucket.get("totalCommitContributions", 0))
        total += int(bucket.get("restrictedContributionsCount", 0))
    return total


def _node_to_repo_info(node: dict[str, Any]) -> RepoInfo:
    return RepoInfo(
        full_name=node["nameWithOwner"],
        is_private=bool(node["isPrivate"]),
        is_fork=bool(node["isFork"]),
        is_empty=bool(node.get("isEmpty", False)),
        created_at=node.get("createdAt") or "",
        pushed_at=node.get("pushedAt") or "",
        stars=int(node.get("stargazerCount", 0)),
        owner_login=(node.get("owner") or {}).get("login", ""),
    )


def _fetch_paginated_repos(
    session: requests.Session,
    token: str,
    mode: str,
) -> list[RepoInfo]:
    if mode == "affiliated":
        query = """
        query($cursor: String) {
          viewer {
            repositories(
              first: 100
              after: $cursor
              affiliations: [OWNER, COLLABORATOR, ORGANIZATION_MEMBER]
              orderBy: {field: PUSHED_AT, direction: DESC}
            ) {
              pageInfo { hasNextPage endCursor }
              nodes {
                nameWithOwner
                isPrivate
                isFork
                isEmpty
                createdAt
                pushedAt
                stargazerCount
                owner { login }
              }
            }
          }
        }
        """
        field_name = "repositories"
    elif mode == "contributed":
        query = """
        query($cursor: String) {
          viewer {
            repositoriesContributedTo(
              first: 100
              after: $cursor
              contributionTypes: [COMMIT, PULL_REQUEST]
              includeUserRepositories: false
            ) {
              pageInfo { hasNextPage endCursor }
              nodes {
                nameWithOwner
                isPrivate
                isFork
                isEmpty
                createdAt
                pushedAt
                stargazerCount
                owner { login }
              }
            }
          }
        }
        """
        field_name = "repositoriesContributedTo"
    else:
        raise ValueError(f"Unknown mode: {mode}")

    results: list[RepoInfo] = []
    cursor: str | None = None
    while True:
        data = _graphql_request(session, token, query, {"cursor": cursor})
        conn = data["viewer"][field_name]
        for node in conn.get("nodes") or []:
            if node:
                results.append(_node_to_repo_info(node))
        page_info = conn["pageInfo"]
        if not page_info.get("hasNextPage"):
            break
        cursor = page_info.get("endCursor")
    return results


def fetch_github_stats_and_repos(
    token: str,
    username: str,
    include_repos: bool = True,
) -> tuple[GitHubStats, list[RepoInfo]]:
    """Fetch aggregate GitHub profile stats and optionally the candidate repo list."""
    with requests.Session() as session:
        profile_query = """
        query {
          viewer {
            login
            name
            createdAt
            issues { totalCount }
            pullRequests { totalCount }
            repositoriesContributedTo(
              contributionTypes: [COMMIT, ISSUE, PULL_REQUEST, REPOSITORY]
              includeUserRepositories: true
            ) {
              totalCount
            }
          }
        }
        """
        viewer = _graphql_request(session, token, profile_query)["viewer"]
        login = viewer.get("login") or username
        display_name = viewer.get("name") or login
        created_at_str = viewer.get("createdAt") or "2020-01-01T00:00:00Z"
        start_year = datetime.fromisoformat(created_at_str.replace("Z", "+00:00")).year
        end_year = datetime.now(timezone.utc).year

        total_commits = _fetch_all_time_commits(session, token, start_year, end_year)
        affiliated = _fetch_paginated_repos(session, token, "affiliated")

        total_stars = sum(
            repo.stars for repo in affiliated if repo.owner_login.lower() == login.lower()
        )

        scan_repos: list[RepoInfo] = []
        if include_repos:
            contributed = _fetch_paginated_repos(session, token, "contributed")
            merged: dict[str, RepoInfo] = {}
            for repo in affiliated + contributed:
                merged[repo.full_name] = repo
            for repo in merged.values():
                if repo.is_empty:
                    continue
                if repo.is_fork and repo.pushed_at and repo.created_at:
                    if repo.pushed_at <= repo.created_at:
                        continue
                scan_repos.append(repo)

        stats = GitHubStats(
            username=login,
            display_name=display_name,
            total_commits=total_commits,
            total_stars=total_stars,
            total_issues=int((viewer.get("issues") or {}).get("totalCount", 0)),
            total_prs=int((viewer.get("pullRequests") or {}).get("totalCount", 0)),
            contributed_repos=int(
                (viewer.get("repositoriesContributedTo") or {}).get("totalCount", 0)
            ),
            updated_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        )
        return stats, scan_repos


def save_github_stats(stats: GitHubStats, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(asdict(stats), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def load_github_stats(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))
