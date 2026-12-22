from __future__ import annotations

import io
import re
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from .config import LANGUAGE_COLORS
from .render_svg import THEMES, build_inline_summary_svg, format_compact

TOP_N_LANGUAGES = 8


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
    slices, total_lines = _prepare_slices(totals)
    values = [item[1] for item in slices]
    colors = [item[2] for item in slices]

    plt.rcParams["svg.fonttype"] = "none"
    plt.rcParams["font.family"] = "DejaVu Sans"

    fig_w, fig_h = 8.4, 2.95
    fig = plt.figure(figsize=(fig_w, fig_h), dpi=100, facecolor="none")

    bg_ax = fig.add_axes([0.0, 0.0, 1.0, 1.0], frameon=False)
    bg_ax.set_xlim(0, 840)
    bg_ax.set_ylim(0, 295)
    bg_ax.axis("off")

    mono_props = {"family": "DejaVu Sans Mono"}

    pie_ax = fig.add_axes([0.03, 0.04, 0.34, 0.92], frameon=False)
    pie_ax.pie(
        values,
        colors=colors,
        startangle=90,
        counterclock=False,
        radius=1.0,
        wedgeprops={"width": 0.36, "edgecolor": t["page_bg"], "linewidth": 2.2},
    )
    pie_ax.set_aspect("equal")

    center_value = format_compact(total_lines) if total_lines > 0 else "0"
    pie_ax.text(
        0,
        0.07,
        center_value,
        ha="center",
        va="center",
        fontsize=16.0,
        fontweight="bold",
        color=t["title"],
        **mono_props,
    )
    pie_ax.text(
        0,
        -0.17,
        "lines",
        ha="center",
        va="center",
        fontsize=8.8,
        color=t["muted"],
    )

    n_rows = len(slices)
    top_y = 258.0
    bottom_y = 37.0
    step = (top_y - bottom_y) / max(1, n_rows - 1) if n_rows > 1 else 0.0
    if n_rows <= 5:
        step = min(step, 34.0)
        start_y = 147.5 + step * (n_rows - 1) / 2.0
    else:
        start_y = top_y

    for idx, (lang, val, color) in enumerate(slices):
        y = start_y - idx * step
        pct = (val / total_lines * 100.0) if total_lines > 0 else 0.0
        bg_ax.scatter([392], [y], s=70, color=color, edgecolors="none", zorder=3)
        bg_ax.text(
            412,
            y,
            lang,
            fontsize=10.2,
            fontweight="bold",
            color=t["text"],
            va="center",
            ha="left",
        )
        bg_ax.text(
            728,
            y,
            f"{val:,}" if total_lines > 0 else "-",
            fontsize=9.8,
            color=t["muted"],
            va="center",
            ha="right",
            **mono_props,
        )
        bg_ax.text(
            822,
            y,
            f"{pct:.1f}%" if total_lines > 0 else "-",
            fontsize=9.8,
            fontweight="bold",
            color=t["text"],
            va="center",
            ha="right",
            **mono_props,
        )

    total_added = 0
    lang_count = 0
    for counts in totals.values():
        added = int(counts[0]) if isinstance(counts, (list, tuple)) else int(counts)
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
    top_offset = 38
    scale = out_w / vb_w
    out_h = round(vb_h * scale) + top_offset

    summary_svg = build_inline_summary_svg(
        [
            ("ADDED", f"{total_added:,}", "lines"),
            ("LANGUAGES", str(lang_count), ""),
        ],
        theme_name,
        x=2.0,
        y=22.0,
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
