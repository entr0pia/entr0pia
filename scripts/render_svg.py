from __future__ import annotations

import math
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from .config import TIMEZONE_NAME

THEMES: dict[str, dict[str, Any]] = {
    "light": {
        "page_bg": "#FFFFFF",
        "title": "#1F2328",
        "text": "#24292F",
        "muted": "#59636E",
        "dot_empty": "#E4E7EB",
        "dot_levels": [
            "#D3F9E7",
            "#96ECC8",
            "#52DDA6",
            "#15CC85",
            "#00B06D",
            "#008D58",
            "#006B45",
        ],
    },
    "dark": {
        "page_bg": "#0D1117",
        "title": "#F0F6FC",
        "text": "#E6EDF3",
        "muted": "#8B949E",
        "dot_empty": "#21262D",
        "dot_levels": [
            "#0E442F",
            "#0C5D3E",
            "#007A4D",
            "#009D64",
            "#16C482",
            "#39DC9F",
            "#6EF2C0",
        ],
    },
}

MONTH_ABBRS = (
    "Jan", "Feb", "Mar", "Apr", "May", "Jun",
    "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
)

FONT_SANS = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"


def format_compact(value: int) -> str:
    if value >= 1_000_000_000:
        return f"{value / 1_000_000_000:.2f}B"
    if value >= 1_000_000:
        return f"{value / 1_000_000:.1f}M"
    if value >= 1_000:
        return f"{value / 1_000:.1f}K"
    return str(value)


def _compute_level_thresholds(values: list[int]) -> list[float]:
    positives = sorted(v for v in values if v > 0)
    if not positives:
        return []
    logs = [math.log1p(v) for v in positives]
    low, high = logs[0], logs[-1]
    if high <= low:
        return [high] * 6
    thresholds: list[float] = []
    for k in range(1, 7):
        pos = (len(logs) - 1) * (k / 7.0)
        lo_idx = int(math.floor(pos))
        hi_idx = min(len(logs) - 1, lo_idx + 1)
        frac = pos - lo_idx
        q_val = logs[lo_idx] * (1 - frac) + logs[hi_idx] * frac
        l_val = low + (high - low) * (k / 7.0)
        thresholds.append(0.65 * q_val + 0.35 * l_val)
    return thresholds


def _token_to_level(value: int, thresholds: list[float]) -> int:
    if value <= 0 or not thresholds:
        return 0
    lv = math.log1p(value)
    for idx, th in enumerate(thresholds):
        if lv <= th:
            return idx + 1
    return 7


def get_rolling_year_bounds(tz_name: str = TIMEZONE_NAME) -> tuple[date, date]:
    """Return (first_sunday, today) for a GitHub-style 53-week rolling year grid."""
    today = datetime.now(ZoneInfo(tz_name)).date()
    end_sunday = today - timedelta(days=(today.weekday() + 1) % 7)
    grid_start = end_sunday - timedelta(weeks=52)
    return grid_start, today


def build_vibe_usage_svg(
    vibe_data: dict[str, Any],
    theme_name: str,
    tz_name: str = TIMEZONE_NAME,
) -> str:
    t = THEMES[theme_name]
    width, height = 840, 158

    daily: dict[str, dict[str, Any]] = vibe_data.get("daily") or {}
    grid_start, today = get_rolling_year_bounds(tz_name)
    start_str = grid_start.isoformat()
    today_str = today.isoformat()

    day_values: dict[str, int] = {}
    for date_str, entry in daily.items():
        if start_str <= date_str <= today_str:
            day_values[date_str] = int(entry.get("all_tokens", 0) or 0)

    thresholds = _compute_level_thresholds(list(day_values.values()))

    # Grid geometry: weekday labels on left + 53 week columns x 7 rows (Sun=0..Sat=6).
    total_cols = 53
    pitch_x = 15.1
    pitch_y = 15.0
    radius = 5.2
    grid_width = (total_cols - 1) * pitch_x
    grid_x0 = 40.0
    grid_y0 = 34.0

    weekday_labels = [
        f'<text x="2" y="{grid_y0 + row * pitch_y + 4:.2f}" text-anchor="start" '
        f'font-family="{FONT_SANS}" font-size="11.5" font-weight="500" '
        f'fill="{t["muted"]}">{label}</text>'
        for row, label in ((1, "Mon"), (3, "Wed"), (5, "Fri"))
    ]

    raw_months: list[tuple[int, str]] = []
    prev_month: int | None = None
    for col in range(total_cols):
        col_sun = grid_start + timedelta(weeks=col)
        if col == 0 or col_sun.month != prev_month:
            raw_months.append((col, MONTH_ABBRS[col_sun.month - 1]))
            prev_month = col_sun.month
    if len(raw_months) >= 2 and (raw_months[1][0] - raw_months[0][0]) < 2:
        raw_months.pop(0)

    month_labels = [
        f'<text x="{grid_x0 + col * pitch_x - radius:.2f}" y="18" text-anchor="start" '
        f'font-family="{FONT_SANS}" font-size="11.5" font-weight="500" '
        f'fill="{t["muted"]}">{label}</text>'
        for col, label in raw_months
    ]

    circles: list[str] = []
    cursor = grid_start
    while cursor <= today:
        delta = (cursor - grid_start).days
        col = delta // 7
        row = delta % 7
        cx = grid_x0 + col * pitch_x
        cy = grid_y0 + row * pitch_y
        val = day_values.get(cursor.isoformat(), 0)
        level = _token_to_level(val, thresholds)
        fill = t["dot_empty"] if level == 0 else t["dot_levels"][level - 1]
        circles.append(
            f'<circle cx="{cx:.2f}" cy="{cy:.2f}" r="{radius}" fill="{fill}"/>'
        )
        cursor += timedelta(days=1)

    legend_y = 146.0
    legend_step = 13.8
    legend_r = 4.6
    right_edge = grid_x0 + grid_width + radius
    more_x = right_edge
    dots_end_x = more_x - 36.0
    dots_start_x = dots_end_x - (len(t["dot_levels"]) - 1) * legend_step
    less_x = dots_start_x - 10.0

    legend_parts = [
        f'<text x="{less_x:.2f}" y="{legend_y + 4:.2f}" text-anchor="end" '
        f'font-family="{FONT_SANS}" font-size="11.5" fill="{t["muted"]}">Less</text>'
    ]
    for idx, color in enumerate(t["dot_levels"]):
        lx = dots_start_x + idx * legend_step
        legend_parts.append(
            f'<circle cx="{lx:.2f}" cy="{legend_y:.2f}" r="{legend_r}" fill="{color}"/>'
        )
    legend_parts.append(
        f'<text x="{more_x:.2f}" y="{legend_y + 4:.2f}" text-anchor="end" '
        f'font-family="{FONT_SANS}" font-size="11.5" fill="{t["muted"]}">More</text>'
    )

    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img" aria-label="Vibe Usage Heatmap">\n'
        + "\n".join(month_labels)
        + "\n"
        + "\n".join(weekday_labels)
        + "\n"
        + "\n".join(circles)
        + "\n"
        + "\n".join(legend_parts)
        + "\n</svg>\n"
    )


def render_vibe_usage_svgs(
    vibe_data: dict[str, Any],
    assets_dir: Path,
    tz_name: str = TIMEZONE_NAME,
) -> list[Path]:
    assets_dir.mkdir(parents=True, exist_ok=True)
    outputs: list[Path] = []
    for theme_name in ("light", "dark"):
        out_path = assets_dir / f"vibe-usage-{theme_name}.svg"
        out_path.write_text(
            build_vibe_usage_svg(vibe_data, theme_name, tz_name=tz_name),
            encoding="utf-8",
        )
        outputs.append(out_path)
    return outputs
