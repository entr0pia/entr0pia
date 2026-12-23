from __future__ import annotations

from pathlib import Path
from typing import Any

from .render_pie import build_language_pie_panel
from .render_stats import build_github_stats_group
from .render_svg import DIVIDER_COLORS


def build_overview_svg(
    stats_dict: dict[str, Any],
    language_totals: dict[str, list[int]],
    theme_name: str,
) -> str:
    """Combine vertical GitHub activities and language breakdown in one row."""
    width, height = 840, 192
    divider_x = 246.0
    right_x_offset = 266.0
    panel_w = width - int(right_x_offset)
    divider_color = DIVIDER_COLORS[theme_name]

    stats_group = build_github_stats_group(
        stats_dict,
        theme_name,
        x_left=2.0,
        x_right=216.0,
        header_y=19.0,
        first_row_y=50.0,
        row_step=29.0,
    )
    defs_block, lang_group = build_language_pie_panel(
        language_totals,
        theme_name,
        panel_w=panel_w,
        chart_h=156,
        header_y=19.0,
        top_offset=30,
        right_pad=10.0,
    )

    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" '
        f'xmlns:xlink="http://www.w3.org/1999/xlink" '
        f'width="{width}" height="{height}" viewBox="0 0 {width} {height}" '
        f'role="img" aria-label="GitHub Activities and Code Lines by Language">\n'
        f"{defs_block}\n"
        f"{stats_group}\n"
        f'<line x1="{divider_x:.1f}" y1="10" x2="{divider_x:.1f}" y2="{height - 14}" '
        f'stroke="{divider_color}" stroke-width="1" />\n'
        f'<g transform="translate({right_x_offset:.1f}, 0)">\n'
        f"{lang_group}\n"
        f"</g>\n"
        f"</svg>\n"
    )


def render_overview_svgs(
    stats_dict: dict[str, Any],
    language_totals: dict[str, list[int]],
    assets_dir: Path,
) -> list[Path]:
    assets_dir.mkdir(parents=True, exist_ok=True)
    outputs: list[Path] = []
    for theme_name in ("light", "dark"):
        out_path = assets_dir / f"overview-{theme_name}.svg"
        out_path.write_text(
            build_overview_svg(stats_dict, language_totals, theme_name),
            encoding="utf-8",
        )
        outputs.append(out_path)
    return outputs
