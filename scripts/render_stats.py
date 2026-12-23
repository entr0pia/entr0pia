from __future__ import annotations

from html import escape
from pathlib import Path
from typing import Any

from .render_svg import FONT_SANS, THEMES

# Standard 16x16 GitHub Octicon paths (single-color, minimal linework).
ICON_PATHS: dict[str, tuple[str, ...]] = {
    "commits": (
        "M11.93 8.5a4.002 4.002 0 0 1-7.86 0H.75a.75.75 0 0 1 0-1.5h3.32"
        "a4.002 4.002 0 0 1 7.86 0h3.32a.75.75 0 0 1 0 1.5Zm-1.43-.75"
        "a2.5 2.5 0 1 0-5 0 2.5 2.5 0 0 0 5 0Z",
    ),
    "stars": (
        "M8 .25a.75.75 0 0 1 .673.418l1.882 3.815 4.21.612a.75.75 0 0 1 "
        ".416 1.279l-3.046 2.97.719 4.192a.751.751 0 0 1-1.088.791L8 12.347"
        "l-3.766 1.98a.75.75 0 0 1-1.088-.79l.72-4.194L.818 6.374a.75.75 0 0 1 "
        ".416-1.28l4.21-.611L7.327.668A.75.75 0 0 1 8 .25Zm0 2.445L6.615 5.5"
        "a.75.75 0 0 1-.564.41l-3.097.45 2.24 2.184a.75.75 0 0 1 .216.664"
        "l-.528 3.084 2.769-1.456a.75.75 0 0 1 .698 0l2.77 1.456-.53-3.084"
        "a.75.75 0 0 1 .216-.664l2.24-2.183-3.096-.45a.75.75 0 0 1-.564-.41"
        "L8 2.694Z",
    ),
    "issues": (
        "M8 9.5a1.5 1.5 0 1 0 0-3 1.5 1.5 0 0 0 0 3Z",
        "M8 0a8 8 0 1 1 0 16A8 8 0 0 1 8 0ZM1.5 8a6.5 6.5 0 1 0 13 0"
        " 6.5 6.5 0 0 0-13 0Z",
    ),
    "prs": (
        "M1.5 3.25a2.25 2.25 0 1 1 3 2.122v5.256a2.251 2.251 0 1 1-1.5 0"
        "V5.372A2.25 2.25 0 0 1 1.5 3.25Zm5.677-.177L9.573.677A.25.25 0 0 1 "
        "10 .854V2.5h1A2.5 2.5 0 0 1 13.5 5v5.628a2.251 2.251 0 1 1-1.5 0V5"
        "a1 1 0 0 0-1-1h-1v1.646a.25.25 0 0 1-.427.177L7.177 3.427a.25.25 0 0 1 "
        "0-.354ZM3.75 2.5a.75.75 0 1 0 0 1.5.75.75 0 0 0 0-1.5Zm0 9.5"
        "a.75.75 0 1 0 0 1.5.75.75 0 0 0 0-1.5Zm8.25.75a.75.75 0 1 0 1.5 0"
        " .75.75 0 0 0-1.5 0Z",
    ),
    "contributed": (
        "M2 2.5A2.5 2.5 0 0 1 4.5 0h8.75a.75.75 0 0 1 .75.75v12.5"
        "a.75.75 0 0 1-.75.75h-2.5a.75.75 0 0 1 0-1.5h1.75v-2h-8"
        "a1 1 0 0 0-.714 1.7.75.75 0 1 1-1.072 1.05A2.495 2.495 0 0 1 2 11.5Z"
        "m10.5-1h-8a1 1 0 0 0-1 1v6.708A2.486 2.486 0 0 1 4.5 9h8ZM5 12.25"
        "a.25.25 0 0 1 .25-.25h3.5a.25.25 0 0 1 .25.25v3.25a.25.25 0 0 1-.4.2"
        "l-1.45-1.087a.249.249 0 0 0-.3 0L5.4 15.7a.25.25 0 0 1-.4-.2Z",
    ),
}


def build_github_stats_group(
    stats_dict: dict[str, Any],
    theme_name: str,
    x_left: float = 2.0,
    x_right: float = 216.0,
    header_y: float = 19.0,
    first_row_y: float = 50.0,
    row_step: float = 29.0,
) -> str:
    """Build vertical GitHub activity stats SVG fragment with ACTIVITIES heading."""
    t = THEMES[theme_name]
    items = [
        ("commits", "COMMITS", int(stats_dict.get("total_commits", 0))),
        ("stars", "STARS", int(stats_dict.get("total_stars", 0))),
        ("issues", "ISSUES", int(stats_dict.get("total_issues", 0))),
        ("prs", "PULL REQUESTS", int(stats_dict.get("total_prs", 0))),
        ("contributed", "CONTRIBUTED", int(stats_dict.get("contributed_repos", 0))),
    ]

    icon_size = 13.0
    icon_scale = icon_size / 16.0
    label_x = x_left + 22.0

    parts: list[str] = [
        f'<text x="{x_left:.1f}" y="{header_y:.1f}" text-anchor="start" '
        f'font-family="{FONT_SANS}" font-size="11" font-weight="600" '
        f'letter-spacing="0.9" fill="{t["muted"]}">ACTIVITIES</text>'
    ]

    for idx, (icon_key, label, value) in enumerate(items):
        cy = first_row_y + idx * row_step
        icon_y = cy - icon_size / 2.0
        parts.append(
            f'<g transform="translate({x_left:.2f}, {icon_y:.2f}) scale({icon_scale:.4f})" '
            f'fill="{t["muted"]}" opacity="0.85">'
        )
        for d in ICON_PATHS[icon_key]:
            parts.append(f'<path d="{d}"/>')
        parts.append("</g>")

        parts.append(
            f'<text x="{label_x:.1f}" y="{cy + 4.0:.1f}" text-anchor="start" '
            f'font-family="{FONT_SANS}" font-size="10.5" font-weight="600" '
            f'letter-spacing="0.7" fill="{t["muted"]}">{escape(label)}</text>'
        )
        parts.append(
            f'<text x="{x_right:.1f}" y="{cy + 5.0:.1f}" text-anchor="end" '
            f'font-family="{FONT_SANS}" font-size="15.5" font-weight="700" '
            f'letter-spacing="-0.2" fill="{t["title"]}">{escape(f"{value:,}")}</text>'
        )

    return "\n".join(parts)


def build_github_stats_svg(
    stats_dict: dict[str, Any],
    theme_name: str,
) -> str:
    width, height = 228, 192
    body = build_github_stats_group(
        stats_dict,
        theme_name,
        x_left=2.0,
        x_right=216.0,
        header_y=19.0,
        first_row_y=50.0,
        row_step=29.0,
    )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img" aria-label="GitHub Activities">\n'
        f"{body}\n"
        "</svg>\n"
    )


def render_github_stats_svgs(
    stats_dict: dict[str, Any],
    assets_dir: Path,
) -> list[Path]:
    assets_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for theme_name in ("light", "dark"):
        svg_text = build_github_stats_svg(stats_dict, theme_name)
        out_path = assets_dir / f"github-stats-{theme_name}.svg"
        out_path.write_text(svg_text, encoding="utf-8")
        written.append(out_path)
    return written
