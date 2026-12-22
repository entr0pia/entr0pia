from __future__ import annotations

import io
import re
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from .config import EXCLUDED_LANGUAGES, LANGUAGE_ALIASES, LANGUAGE_COLORS
from .render_svg import DIVIDER_COLORS, THEMES, build_inline_summary_svg, format_compact

TOP_N_LANGUAGES = 7


def _normalize_totals(totals: dict[str, list[int]]) -> dict[str, list[int]]:
    normalized: dict[str, list[int]] = {}
    for lang, counts in totals.items():
        canonical = LANGUAGE_ALIASES.get(lang, lang)
        if canonical in EXCLUDED_LANGUAGES:
            continue
        added = int(counts[0]) if isinstance(counts, (list, tuple)) else int(counts)
        deleted = int(counts[1]) if isinstance(counts, (list, tuple)) and len(counts) > 1 else 0
        if canonical not in normalized:
            normalized[canonical] = [added, deleted]
        else:
            normalized[canonical][0] += added
            normalized[canonical][1] += deleted
    return normalized


def _prepare_slices(totals: dict[str, list[int]]) -> tuple[list[tuple[str, int, str]], int]:
    rows: list[tuple[str, int]] = []
    for lang, counts in totals.items():
        added = int(counts[0]) if isinstance(counts, (list, tuple)) else int(counts)
        if added > 0:
            rows.append((lang, added))

    rows.sort(key=lambda item: (-item[1], item[0]))
    total_lines = sum(val for _, val in rows)
    if total_lines <= 0:
        return [("No Data", 1, LANGUAGE_COLORS["Other"])], 0

    top = rows[:TOP_N_LANGUAGES]
    rest_sum = sum(val for _, val in rows[TOP_N_LANGUAGES:])
    slices = [(lang, val, LANGUAGE_COLORS.get(lang, "#8B949E")) for lang, val in top]
    if rest_sum > 0:
        slices.append(("Other", rest_sum, LANGUAGE_COLORS["Other"]))
    return slices, total_lines


def _render_single_theme(
    totals: dict[str, list[int]],
    theme_name: str,
    out_path: Path,
) -> None:
    t = THEMES[theme_name]
    normalized = _normalize_totals(totals)
    slices, total_lines = _prepare_slices(normalized)
    values = [item[1] for item in slices]
    colors = [item[2] for item in slices]

    plt.rcParams["svg.fonttype"] = "none"
    plt.rcParams["font.family"] = "DejaVu Sans"

    fig_w, fig_h = 8.4, 1.72
    fig = plt.figure(figsize=(fig_w, fig_h), dpi=100, facecolor="none")

    bg_ax = fig.add_axes([0.0, 0.0, 1.0, 1.0], frameon=False)
    bg_ax.set_xlim(0, 840)
    bg_ax.set_ylim(0, 172)
    bg_ax.axis("off")

    mono_props = {"family": "DejaVu Sans Mono"}

    pie_ax = fig.add_axes([0.01, 0.04, 0.24, 0.92], frameon=False)
    pie_ax.pie(
        values,
        colors=colors,
        startangle=90,
        counterclock=False,
        radius=1.0,
        wedgeprops={"width": 0.36, "edgecolor": t["page_bg"], "linewidth": 2.0},
    )
    pie_ax.set_aspect("equal")

    center_value = format_compact(total_lines) if total_lines > 0 else "0"
    pie_ax.text(
        0,
        0.08,
        center_value,
        ha="center",
        va="center",
        fontsize=13.0,
        fontweight="bold",
        color=t["title"],
        **mono_props,
    )
    pie_ax.text(
        0,
        -0.19,
        "lines",
        ha="center",
        va="center",
        fontsize=7.8,
        color=t["muted"],
    )

    # Single right-aligned column for <= 4 items; two columns with divider for 5..8 items.
    n_items = len(slices)
    two_cols = n_items > 4
    rows_per_col = (n_items + 1) // 2 if two_cols else max(1, n_items)
    top_y = 134.0
    bottom_y = 38.0
    step = (top_y - bottom_y) / max(1, rows_per_col - 1) if rows_per_col > 1 else 0.0
    if rows_per_col <= 3:
        step = min(step, 32.0)
        start_y = 86.0 + step * (rows_per_col - 1) / 2.0
    else:
        start_y = top_y

    if two_cols:
        col_layouts = [
            (256, 274, 456, 524),  # (dot_x, lang_x, lines_x, pct_x)
            (564, 582, 764, 832),
        ]
        line_top = start_y + 8.0
        line_bottom = start_y - (rows_per_col - 1) * step - 8.0
        bg_ax.plot(
            [544, 544],
            [line_bottom, line_top],
            color=DIVIDER_COLORS[theme_name],
            linewidth=0.9,
            solid_capstyle="butt",
        )
    else:
        col_layouts = [(508, 528, 754, 832)]

    for idx, (lang, val, color) in enumerate(slices):
        col_idx = 0 if (not two_cols or idx < rows_per_col) else 1
        row_idx = idx if col_idx == 0 else idx - rows_per_col
        dot_x, lang_x, lines_x, pct_x = col_layouts[col_idx]
        y = start_y - row_idx * step
        pct = (val / total_lines * 100.0) if total_lines > 0 else 0.0
        bg_ax.scatter([dot_x], [y], s=58, color=color, edgecolors="none", zorder=3)
        bg_ax.text(
            lang_x,
            y,
            lang,
            fontsize=9.6,
            fontweight="bold",
            color=t["text"],
            va="center",
            ha="left",
        )
        bg_ax.text(
            lines_x,
            y,
            f"{val:,}" if total_lines > 0 else "-",
            fontsize=9.2,
            color=t["muted"],
            va="center",
            ha="right",
            **mono_props,
        )
        bg_ax.text(
            pct_x,
            y,
            f"{pct:.1f}%" if total_lines > 0 else "-",
            fontsize=9.2,
            fontweight="bold",
            color=t["text"],
            va="center",
            ha="right",
            **mono_props,
        )

    total_added = 0
    lang_count = 0
    for counts in normalized.values():
        added = int(counts[0])
        if added > 0:
            total_added += added
            lang_count += 1

    buf = io.StringIO()
    fig.savefig(buf, format="svg", transparent=True, pad_inches=0)
    plt.close(fig)

    raw_svg = buf.getvalue()
    vb_match = re.search(r'viewBox="0 0 ([\d.]+) ([\d.]+)"', raw_svg)
    defs_match = re.search(r"(<defs>.*?</defs>)", raw_svg, re.DOTALL)
    body_match = re.search(r"(<g id=\"figure_1\">.*)</svg>", raw_svg, re.DOTALL)
    if not (vb_match and body_match):
        raise RuntimeError("Failed to wrap matplotlib SVG output with summary header.")

    vb_w = float(vb_match.group(1))
    vb_h = float(vb_match.group(2))
    out_w = 840
    top_offset = 30
    scale = out_w / vb_w
    out_h = round(vb_h * scale) + top_offset

    summary_svg = build_inline_summary_svg(
        [
            ("ADDED", f"{total_added:,}", "lines"),
            ("LANGUAGES", str(lang_count), ""),
        ],
        theme_name,
        x=2.0,
        y=19.0,
    )
    defs_block = defs_match.group(1) if defs_match else ""
    wrapped_svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" '
        f'xmlns:xlink="http://www.w3.org/1999/xlink" '
        f'width="{out_w}" height="{out_h}" viewBox="0 0 {out_w} {out_h}" '
        f'role="img" aria-label="Code Lines by Language">\n'
        f"{defs_block}\n"
        f"{summary_svg}\n"
        f'<g transform="translate(0, {top_offset}) scale({scale:.6f})">\n'
        f"{body_match.group(1)}\n"
        f"</g>\n"
        f"</svg>\n"
    )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(wrapped_svg, encoding="utf-8")


def render_language_pie_svgs(totals: dict[str, list[int]], assets_dir: Path) -> list[Path]:
    assets_dir.mkdir(parents=True, exist_ok=True)
    outputs: list[Path] = []
    for theme_name in ("light", "dark"):
        out_path = assets_dir / f"languages-{theme_name}.svg"
        _render_single_theme(totals, theme_name, out_path)
        outputs.append(out_path)
    return outputs
