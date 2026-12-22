from __future__ import annotations

import os
import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = REPO_ROOT / "data"
ASSETS_DIR = REPO_ROOT / "assets"

CODE_LINES_CACHE_PATH = DATA_DIR / "code_lines_cache.json"
VIBE_USAGE_CACHE_PATH = DATA_DIR / "vibe_usage_cache.json"
GITHUB_STATS_CACHE_PATH = DATA_DIR / "github_stats.json"

GITHUB_USERNAME = os.getenv("GITHUB_USERNAME", "entr0pia").strip() or "entr0pia"
_raw_authors = os.getenv("AUTHOR_PATTERNS", "entr0pia,u0jglqhh@duck.com,风沐白")
AUTHOR_PATTERNS = [p.strip() for p in _raw_authors.split(",") if p.strip()]
TIMEZONE_NAME = os.getenv("STATS_TIMEZONE", "Asia/Shanghai").strip() or "Asia/Shanghai"
INCREMENTAL_DAYS = max(1, int(os.getenv("INCREMENTAL_DAYS", "3")))

VIBE_USAGE_START_DATE = "2026-01-01"
VIBE_USAGE_API_URL = "https://vibefriends.com/api/usage"

CODE_LINES_SCHEMA_VERSION = 2

LANGUAGE_ALIASES: dict[str, str] = {
    "Batch": "Shell",
}
EXCLUDED_LANGUAGES: frozenset[str] = frozenset({
    "HTML",
    "CSS",
})

DEMO_LANGUAGE_TOTALS: dict[str, list[int]] = {
    "Python": [48210, 19420],
    "TypeScript": [36540, 14110],
    "Kotlin": [22890, 8340],
    "Java": [16420, 6210],
    "Go": [11380, 4120],
    "JavaScript": [8950, 3890],
    "Rust": [6410, 2150],
    "C++": [4230, 1680],
    "Shell": [2870, 940],
    "CSS": [2190, 760],
}

EXTENSION_TO_LANGUAGE: dict[str, str] = {
    ".py": "Python",
    ".pyi": "Python",
    ".pyw": "Python",
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
    ".mts": "TypeScript",
    ".cts": "TypeScript",
    ".js": "JavaScript",
    ".jsx": "JavaScript",
    ".mjs": "JavaScript",
    ".cjs": "JavaScript",
    ".java": "Java",
    ".kt": "Kotlin",
    ".kts": "Kotlin",
    ".go": "Go",
    ".rs": "Rust",
    ".c": "C",
    ".h": "C",
    ".cc": "C++",
    ".cpp": "C++",
    ".cxx": "C++",
    ".hpp": "C++",
    ".hxx": "C++",
    ".hh": "C++",
    ".cs": "C#",
    ".swift": "Swift",
    ".m": "Objective-C",
    ".mm": "Objective-C++",
    ".rb": "Ruby",
    ".php": "PHP",
    ".lua": "Lua",
    ".sh": "Shell",
    ".bash": "Shell",
    ".zsh": "Shell",
    ".ps1": "PowerShell",
    ".psm1": "PowerShell",
    ".bat": "Shell",
    ".cmd": "Shell",
    ".sql": "SQL",
    ".scss": "SCSS",
    ".sass": "SCSS",
    ".less": "Less",
    ".vue": "Vue",
    ".svelte": "Svelte",
    ".dart": "Dart",
    ".scala": "Scala",
    ".r": "R",
    ".zig": "Zig",
    ".nim": "Nim",
    ".ex": "Elixir",
    ".exs": "Elixir",
    ".erl": "Erlang",
    ".hs": "Haskell",
    ".ml": "OCaml",
    ".clj": "Clojure",
    ".groovy": "Groovy",
    ".gradle": "Groovy",
    ".proto": "Protobuf",
    ".graphql": "GraphQL",
    ".gql": "GraphQL",
    ".tf": "Terraform",
    ".sol": "Solidity",
    ".glsl": "GLSL",
    ".hlsl": "HLSL",
    ".smali": "Smali",
    ".nix": "Nix",
}

FILENAME_TO_LANGUAGE: dict[str, str] = {
    "dockerfile": "Dockerfile",
    "makefile": "Makefile",
    "gnumakefile": "Makefile",
    "cmakelists.txt": "CMake",
}

LANGUAGE_COLORS: dict[str, str] = {
    "Python": "#3572A5",
    "TypeScript": "#3178C6",
    "JavaScript": "#F1E05A",
    "Kotlin": "#A97BFF",
    "Java": "#B07219",
    "Go": "#00ADD8",
    "Rust": "#DEA584",
    "C": "#555555",
    "C++": "#F34B7D",
    "C#": "#178600",
    "Swift": "#F05138",
    "Objective-C": "#438EFF",
    "Objective-C++": "#6866FB",
    "Ruby": "#701516",
    "PHP": "#4F5D95",
    "Lua": "#000080",
    "Shell": "#89E051",
    "PowerShell": "#012456",
    "SQL": "#E38C00",
    "SCSS": "#C6538C",
    "Less": "#1D365D",
    "Vue": "#41B883",
    "Svelte": "#FF3E00",
    "Dart": "#00B4AB",
    "Scala": "#C22D40",
    "R": "#198CE7",
    "Zig": "#EC915C",
    "Dockerfile": "#384D54",
    "Makefile": "#427819",
    "CMake": "#DA3434",
    "Smali": "#2F6F4E",
    "Protobuf": "#5B7083",
    "GraphQL": "#E10098",
    "Other": "#8B949E",
}

IGNORED_FILENAMES: frozenset[str] = frozenset({
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "bun.lock",
    "bun.lockb",
    "poetry.lock",
    "uv.lock",
    "pdm.lock",
    "pipfile.lock",
    "cargo.lock",
    "composer.lock",
    "gemfile.lock",
    "go.sum",
    "flake.lock",
    "gradle.lockfile",
    "podfile.lock",
    "pubspec.lock",
})

IGNORED_SUFFIXES: tuple[str, ...] = (
    ".min.js",
    ".min.css",
    ".bundle.js",
    ".d.ts",
    ".pb.go",
    ".g.dart",
    ".freezed.dart",
    ".generated.ts",
    ".generated.cs",
    ".designer.cs",
)

IGNORED_EXTENSIONS: frozenset[str] = frozenset({
    ".json",
    ".jsonc",
    ".json5",
    ".yaml",
    ".yml",
    ".toml",
    ".lock",
    ".xml",
    ".csv",
    ".tsv",
    ".svg",
    ".md",
    ".mdx",
    ".txt",
    ".rst",
    ".log",
    ".ini",
    ".cfg",
    ".conf",
    ".env",
    ".properties",
    ".map",
    ".snap",
    ".ipynb",
})

IGNORED_DIR_SEGMENTS: frozenset[str] = frozenset({
    "node_modules",
    "dist",
    "build",
    "out",
    "target",
    "bin",
    "obj",
    "vendor",
    "third_party",
    "3rdparty",
    "extern",
    "external",
    ".next",
    ".nuxt",
    ".output",
    ".svelte-kit",
    ".astro",
    ".vite",
    ".turbo",
    ".cache",
    ".gradle",
    ".idea",
    ".vscode",
    ".git",
    "__pycache__",
    ".venv",
    "venv",
    "env",
    "site-packages",
    "coverage",
    "htmlcov",
    "storybook-static",
    "generated",
    "gen",
    "auto-generated",
    "migrations",
    "bower_components",
    "jspm_packages",
    "pods",
    "carthage",
    "deriveddata",
    "cmake-build-debug",
    "cmake-build-release",
})

_BRACE_RENAME_RE = re.compile(r"\{[^{}]*=>\s*([^{}]*)\}")


def normalize_numstat_path(raw_path: str) -> str:
    """Resolve git numstat rename notation to the destination path."""
    path = raw_path.strip()
    if "{" in path and "=>" in path and "}" in path:
        path = _BRACE_RENAME_RE.sub(lambda m: m.group(1).strip(), path)
        path = re.sub(r"/+", "/", path)
    elif " => " in path:
        path = path.split(" => ")[-1].strip()
    return path.replace("\\", "/").strip("/")


def classify_file(raw_path: str) -> str | None:
    """Map a repository-relative path to a language name, or None if excluded."""
    normalized = normalize_numstat_path(raw_path)
    if not normalized:
        return None

    parts = [p.lower() for p in normalized.split("/") if p]
    if not parts:
        return None

    # Check parent directory segments against ignored build/vendor directories.
    if any(seg in IGNORED_DIR_SEGMENTS for seg in parts[:-1]):
        return None

    filename = parts[-1]
    if filename in IGNORED_FILENAMES:
        return None
    if filename.endswith(IGNORED_SUFFIXES):
        return None

    special_lang = FILENAME_TO_LANGUAGE.get(filename)
    if special_lang:
        return special_lang

    dot_idx = filename.rfind(".")
    if dot_idx <= 0:
        return None
    ext = filename[dot_idx:]
    if ext in IGNORED_EXTENSIONS:
        return None

    return EXTENSION_TO_LANGUAGE.get(ext)
