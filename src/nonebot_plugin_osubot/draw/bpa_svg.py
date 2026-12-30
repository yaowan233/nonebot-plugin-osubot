"""Native SVG renderer for the best-performance analysis report."""

# The fixed-layout SVG is easier to audit when its markup stays on one line.
# ruff: noqa: E501

from __future__ import annotations

import datetime
import math
from collections import defaultdict
from collections.abc import Iterable
from io import BytesIO
from typing import Any

from . import card_page as page
from .player_card import fitted_text, grade as grade_icon, headline, fit_text, metric
from .svg_components import text
from .svg_render import render_svg_jpeg_async


WIDTH = page.WIDTH
_COL = (page.CONTENT_WIDTH - 2 * page.GAP) // 3
_LEFT = page.MARGIN
_MIDDLE = _LEFT + _COL + page.GAP
_RIGHT = _MIDDLE + _COL + page.GAP
_CURVE_Y, _CURVE_HEIGHT = page.CONTENT_TOP + 194, 436
_BARS_Y, _BARS_HEIGHT = _CURVE_Y + _CURVE_HEIGHT + page.GAP, 398
_HIST_Y, _HIST_HEIGHT = _BARS_Y + _BARS_HEIGHT + page.GAP, 317
HEIGHT = _HIST_Y + _HIST_HEIGHT + page.MARGIN
INK = page.INK
MUTED = page.DIM
GRID = "#eae6ed"
INDIGO = "#7062ce"
ROSE = "#dd5781"
AMBER = "#d58526"
TEAL = page.TEAL
VIOLET = "#9364c9"
SKY = "#4592cb"
EMERALD = "#199978"
PINK = page.ACCENT
GRADE_COLORS = {
    "XH": "#9edcec",
    "X": "#ffc83a",
    "SH": "#9edcec",
    "S": "#ffc83a",
    "A": "#84d61c",
    "B": "#e9b941",
    "C": "#fa8a59",
    "D": "#f55757",
}
GRADE_ORDER = ["XH", "X", "SH", "S", "A", "B", "C", "D"]


def _value(value: object, default: float = 0.0) -> float:
    try:
        result = float(value or 0)
    except (TypeError, ValueError):
        return default
    return result if math.isfinite(result) else default


def _number(value: object, digits: int = 1) -> str:
    return f"{_value(value):,.{digits}f}"


def _pp_tick(value: float) -> str:
    return _number(value, 2).rstrip("0").rstrip(".")


def _percent(value: float) -> str:
    return f"{value * 100:.1f}%"


def _duration(seconds: float) -> str:
    rounded = max(0, round(seconds))
    return f"{rounded // 60}:{rounded % 60:02d}"


def _nice_step(value: float) -> float:
    if value <= 0:
        return 1
    magnitude = 10 ** math.floor(math.log10(value))
    normalized = value / magnitude
    if normalized <= 1.5:
        step = 1
    elif normalized <= 3:
        step = 2
    elif normalized <= 7:
        step = 5
    else:
        step = 10
    return step * magnitude


def _axis_scale(values: list[float], target_intervals: int = 5) -> tuple[float, float, list[float]]:
    minimum, maximum = min(values), max(values)
    if minimum == maximum:
        padding = max(abs(minimum) * 0.1, 1)
        minimum -= padding
        maximum += padding
    step = max(0.01, _nice_step((maximum - minimum) / target_intervals))
    lower = math.floor(minimum / step) * step
    upper = math.ceil(maximum / step) * step
    ticks = [lower + index * step for index in range(round((upper - lower) / step) + 1)]
    return lower, upper, ticks


def _count_scale(maximum: float, target_intervals: int = 4) -> tuple[float, list[float]]:
    step = max(1, _nice_step(maximum / target_intervals))
    upper = max(step, math.ceil(maximum / step) * step)
    ticks = [index * step for index in range(round(upper / step) + 1)]
    return upper, ticks


def _sample_indices(count: int, maximum: int) -> set[int]:
    if count <= maximum:
        return set(range(count))
    step = math.ceil(count / maximum)
    return set(range(0, count, step))


def _category_label(value: object) -> str:
    if isinstance(value, (list, tuple)):
        return ",".join(str(item) for item in value)
    return str(value or "-")


def _polyline(points: Iterable[tuple[float, float]]) -> str:
    return " ".join(f"{x:.2f},{y:.2f}" for x, y in points)


def _card(x: float, y: float, width: float, height: float, number: str, title: str, color: str, hint: str = "") -> str:
    parts = [
        page.panel(x, y, width, height),
        f'<rect x="{x + 24}" y="{y + 20}" width="36" height="30" rx="10" fill="{color}" fill-opacity=".13"/>',
        headline(x + 42, y + 41, number, 16, anchor="middle", fill=color),
        headline(x + 74, y + 43, title, 22, fill=INK),
    ]
    if hint:
        parts.append(fitted_text(x + width - 24, y + 41, hint, 16, width * 0.5, fill=MUTED, anchor="end"))
    return "".join(parts)


def _empty(x: float, y: float, width: float, height: float) -> str:
    return text(x + width / 2, y + height / 2 + 6, "暂无数据", 18, fill=MUTED, anchor="middle")


def _header(data: dict[str, Any]) -> str:
    stats = data.get("stats") or {}
    user_id = data.get("user_id")
    meta = "   ·   ".join(filter(None, (f"UID {user_id}" if user_id else "", data.get("source_label"))))
    banner = page.header(
        data.get("username") or data.get("name") or "osu! 玩家",
        meta,
        data.get("avatar_data"),
        mode=data.get("mode_label") or "osu! 模式",
        mode_icon=data.get("mode_icon") or "",
        stamp=data.get("generated_on") or datetime.date.today().isoformat(),
    )
    count = int(_value(stats.get("bp_count")))
    facts = [
        ("主页总 PP", metric(stats.get("profile_pp"), 2)),
        ("本次加权 PP", _number(stats.get("weighted_pp"), 2)),
        ("单曲 PP 合计", _number(stats.get("total_pp"), 2)),
    ]
    summary = page.summary("BP 分析", f"最佳成绩   ·   共 {count} 项", facts)
    return f'<g data-role="bpa-header">{banner}{summary}</g>'


def _kpis(data: dict[str, Any]) -> str:
    stats = data.get("stats") or {}
    lengths = [
        _value(item.get("value")) if isinstance(item, dict) else _value(item) for item in data.get("length_ls") or []
    ]
    average_length = sum(lengths) / len(lengths) if lengths else 0
    values = [
        ("平均准确率", _number(stats.get("avg_acc"), 2) + "%", TEAL),
        ("平均星数", "★ " + _number(stats.get("avg_stars"), 2), AMBER),
        ("平均 BPM", _number(stats.get("avg_bpm"), 1), PINK),
        ("平均时长", _duration(average_length), INDIGO),
        ("主力 Mod", _category_label(stats.get("top_mod")), INK),
    ]
    return f'<g data-role="bpa-kpis">{page.metrics(values)}</g>'


def _star_points(data: dict[str, Any]) -> list[tuple[float, float]]:
    points: list[tuple[float, float]] = []
    for series in data.get("star_scatter") or []:
        if not isinstance(series, dict):
            continue
        for point in series.get("data") or []:
            if isinstance(point, (list, tuple)) and len(point) >= 2:
                points.append((_value(point[0]), _value(point[1])))
    return points


def _insights(data: dict[str, Any]) -> str:
    pp_values = [_value(value) for value in data.get("pp_ls") or []]
    weighted = [value * 0.95**index for index, value in enumerate(pp_values)]
    weighted_total = sum(weighted)
    top_ten = sum(weighted[:10])
    decay = 1 - pp_values[-1] / pp_values[0] if len(pp_values) > 1 and pp_values[0] else 0
    stars = [star for star, _pp in _star_points(data)]
    star_range = f"{min(stars):.1f}★ ~ {max(stars):.1f}★" if stars else "暂无"
    items = [
        (
            INDIGO,
            f"Top 10 占加权 PP  {_percent(top_ten / weighted_total if weighted_total else 0)}（{_number(round(top_ten), 0)} pp）",
        ),
        (ROSE, f"BP#1 → #{len(pp_values)} 单图 PP 衰减  {_percent(decay)}"),
        (AMBER, f"难度区间  {star_range}"),
    ]
    parts = ['<g data-role="bpa-insights">']
    baseline = _CURVE_Y - 33
    for x, (color, label) in zip((_LEFT, _MIDDLE, _RIGHT), items):
        parts.append(f'<circle cx="{x + 27}" cy="{baseline - 6}" r="6" fill="{color}"/>')
        parts.append(fitted_text(x + 44, baseline, label, 18, _COL - 48, fill=MUTED))
    parts.append("</g>")
    return "".join(parts)


def _curve(data: dict[str, Any]) -> str:
    x, y, width, height = _LEFT, _CURVE_Y, 2 * _COL + page.GAP, _CURVE_HEIGHT
    parts = [
        '<g data-role="bpa-pp-curve">',
        _card(x, y, width, height, "01", "PP 价值曲线", INDIGO, "阴影为 Top 10 区间"),
    ]
    values = [_value(value) for value in data.get("pp_ls") or []]
    if not values:
        parts.extend([_empty(x, y + 40, width, height - 40), "</g>"])
        return "".join(parts)

    left, right, top, bottom = x + 78, x + width - 126, y + 100, y + height - 55
    lower, upper, ticks = _axis_scale(values)
    count = len(values)

    def px(index: int) -> float:
        return (left + right) / 2 if count <= 1 else left + index * (right - left) / (count - 1)

    def py(value: float) -> float:
        return bottom - (value - lower) / max(upper - lower, 1e-9) * (bottom - top)

    top_ten_end = px(min(9, count - 1))
    parts.append(
        f'<rect x="{left}" y="{top}" width="{max(0, top_ten_end - left):.2f}" height="{bottom - top}" fill="{INDIGO}" opacity=".08"/>'
    )
    for tick in reversed(ticks):
        row_y = py(tick)
        parts.extend(
            [
                f'<line x1="{left}" y1="{row_y:.2f}" x2="{right}" y2="{row_y:.2f}" stroke="{GRID}"/>',
                text(left - 13, row_y + 5, _pp_tick(tick), 16, role="pp-tick", fill=MUTED, anchor="end"),
            ]
        )
    points = [(px(index), py(value)) for index, value in enumerate(values)]
    point_string = _polyline(points)
    parts.extend(
        [
            f'<defs><linearGradient id="bpa-curve-area" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{INDIGO}" stop-opacity=".22"/><stop offset="1" stop-color="{INDIGO}" stop-opacity=".01"/></linearGradient></defs>',
            f'<path d="M{points[0][0]:.2f},{bottom:.2f} L{point_string.replace(" ", " L")} L{points[-1][0]:.2f},{bottom:.2f} Z" fill="url(#bpa-curve-area)"/>',
            f'<polyline points="{point_string}" fill="none" stroke="{INDIGO}" stroke-width="4" stroke-linecap="round" stroke-linejoin="round"/>',
        ]
    )
    average = sum(values) / count
    average_y = py(average)
    parts.extend(
        [
            f'<line x1="{left}" y1="{average_y:.2f}" x2="{right}" y2="{average_y:.2f}" stroke="#b8b5bd" stroke-dasharray="5 4"/>',
            text(right + 13, average_y + 6, f"均 {_number(average, 2)}", 16, fill=MUTED),
        ]
    )
    label_indices = _sample_indices(count, 10)
    for index in sorted(label_indices):
        parts.append(text(px(index), bottom + 32, index + 1, 16, fill=MUTED, anchor="middle"))
    anchors = sorted({0, count // 4, count // 2, count - 1})
    for index in anchors:
        point_x, point_y = points[index]
        # BP is ordered by descending PP. Keep labels above the outgoing segment.
        label = f"#{index + 1} · {_number(values[index], 2)}"
        label_y = point_y - 12
        if abs(label_y - (average_y + 6)) < 22:
            label_y = average_y - 18
        parts.extend(
            [
                f'<circle cx="{point_x:.2f}" cy="{point_y:.2f}" r="6" fill="{INDIGO}" stroke="#fff" stroke-width="2"/>',
                text(point_x + 8, label_y, label, fit_text(label, 102, 16, 12), fill=INK, role="bp-value"),
            ]
        )
    parts.append("</g>")
    return "".join(parts)


def _grade(data: dict[str, Any]) -> str:
    x, y, width, height = _RIGHT, _CURVE_Y, _COL, _CURVE_HEIGHT
    counts = dict.fromkeys(GRADE_ORDER, 0)
    for series in data.get("star_scatter") or []:
        if isinstance(series, dict) and str(series.get("name")) in counts:
            counts[str(series["name"])] = len(series.get("data") or [])
    total = sum(counts.values())
    s_count = sum(counts[grade] for grade in ("XH", "X", "SH", "S"))
    parts = [
        '<g data-role="bpa-grade">',
        _card(x, y, width, height, "02", "评级构成", ROSE, f"S/SS {_percent(s_count / total if total else 0)}"),
    ]
    bar_x, bar_y, bar_width, bar_height = x + 25, y + 76, width - 50, 21
    parts.append(f'<rect x="{bar_x}" y="{bar_y}" width="{bar_width}" height="{bar_height}" rx="7" fill="#f0edf3"/>')
    cursor = bar_x
    for grade in GRADE_ORDER:
        count = counts[grade]
        segment = bar_width * count / total if total else 0
        if segment > 0:
            parts.append(
                f'<rect x="{cursor:.2f}" y="{bar_y}" width="{segment:.2f}" height="{bar_height}" fill="{GRADE_COLORS[grade]}"/>'
            )
            cursor += segment
    row_y = y + 139
    for index, grade in enumerate(GRADE_ORDER):
        baseline = row_y + index * 38
        opacity = 1 if counts[grade] else 0.42
        parts.extend(
            [
                f'<line x1="{x + 25}" y1="{baseline + 12}" x2="{x + width - 25}" y2="{baseline + 12}" stroke="#f0edf3"/>'
                if index < 7
                else "",
                f'<g data-grade="{grade}" opacity="{opacity}">{grade_icon(grade, x + 25, baseline - 17, 43)}</g>',
                text(x + 199, baseline, f"{counts[grade]} 张", 18, fill=INK, anchor="end", opacity=opacity),
                text(
                    x + width - 25,
                    baseline,
                    _percent(counts[grade] / total if total else 0),
                    18,
                    fill=MUTED,
                    anchor="end",
                    opacity=opacity,
                ),
            ]
        )
    parts.append("</g>")
    return "".join(parts)


def _star_efficiency(data: dict[str, Any]) -> str:
    x, y, width, height = _LEFT, _BARS_Y, _COL, _BARS_HEIGHT
    parts = ['<g data-role="bpa-star-efficiency">', _card(x, y, width, height, "03", "星数效率", AMBER, "0.5★ 分桶")]
    buckets: defaultdict[float, list[float]] = defaultdict(list)
    for star, pp in _star_points(data):
        buckets[math.floor(star * 2) / 2].append(pp)
    if not buckets:
        parts.extend([_empty(x, y + 38, width, height - 38), "</g>"])
        return "".join(parts)
    keys = sorted(buckets)
    counts = [len(buckets[key]) for key in keys]
    averages = [sum(buckets[key]) / len(buckets[key]) for key in keys]
    left, right, top, bottom = x + 60, x + width - 72, y + 124, y + height - 54
    count_max, count_ticks = _count_scale(max(counts))
    pp_low, pp_high, pp_ticks = _axis_scale(averages, 4)
    slot = (right - left) / len(keys)
    max_count_index = counts.index(max(counts))
    line_points: list[tuple[float, float]] = []
    for tick in count_ticks:
        row_y = bottom - tick / count_max * (bottom - top)
        parts.extend(
            [
                f'<line x1="{left}" y1="{row_y:.2f}" x2="{right}" y2="{row_y:.2f}" stroke="{GRID}"/>',
                text(left - 11, row_y + 5, _number(tick, 0), 15, role="count-tick", fill=MUTED, anchor="end"),
            ]
        )
    for tick in pp_ticks:
        row_y = bottom - (tick - pp_low) / max(pp_high - pp_low, 1e-9) * (bottom - top)
        parts.append(text(right + 10, row_y + 5, _pp_tick(tick), 15, role="pp-tick", fill=MUTED))
    for index, (key, count, average) in enumerate(zip(keys, counts, averages)):
        center = left + slot * (index + 0.5)
        bar_height = (bottom - top) * count / count_max
        color = AMBER if index == max_count_index else "#f2d5a7"
        parts.append(
            f'<rect x="{center - slot * 0.27:.2f}" y="{bottom - bar_height:.2f}" width="{slot * 0.54:.2f}" height="{bar_height:.2f}" rx="4" fill="{color}"/>'
        )
        if index in _sample_indices(len(keys), 8):
            parts.append(text(center, bottom + 33, f"{key:.1f}★", 15, fill=MUTED, anchor="middle"))
        ratio = (average - pp_low) / max(pp_high - pp_low, 1e-9)
        line_points.append((center, bottom - ratio * (bottom - top)))
    parts.append(
        f'<polyline points="{_polyline(line_points)}" fill="none" stroke="{INK}" stroke-width="2.5" stroke-linejoin="round"/>'
    )
    for point_x, point_y in line_points:
        parts.append(
            f'<circle cx="{point_x:.2f}" cy="{point_y:.2f}" r="3.5" fill="{INK}" stroke="#fff" stroke-width="1.5"/>'
        )
    max_pp_index = averages.index(max(averages))
    parts.extend(
        [
            text(left, y + 84, "数量", 16, fill=MUTED),
            text(right, y + 84, "平均 PP", 16, fill=MUTED, anchor="end"),
            text(
                line_points[max_pp_index][0],
                line_points[max_pp_index][1] - 13,
                _number(averages[max_pp_index], 1),
                16,
                fill=INK,
                anchor="middle",
            ),
            "</g>",
        ]
    )
    return "".join(parts)


def _horizontal_bars(
    data: dict[str, Any],
    *,
    role: str,
    x: float,
    number: str,
    title: str,
    color: str,
    soft: str,
    key: str,
    percentage: bool,
    labels_left_aligned: bool = False,
    adaptive_bar_max_height: float | None = None,
) -> str:
    y, width, height = _BARS_Y, _COL, _BARS_HEIGHT
    parts = [f'<g data-role="{role}">', _card(x, y, width, height, number, title, color)]
    rows = [
        row
        for row in data.get(key) or []
        if isinstance(row, dict) and math.floor(_value(row.get("value")) * 10 + 0.5) > 0
    ]
    rows = sorted(rows, key=lambda row: _value(row.get("value")), reverse=True)[:9]
    if not rows:
        parts.extend([_empty(x, y + 38, width, height - 38), "</g>"])
        return "".join(parts)
    total = sum(_value(row.get("value")) for row in rows)
    maximum = max(_value(row.get("value")) for row in rows)
    row_height = (height - 92) / len(rows)
    bar_height = min(adaptive_bar_max_height or 21, max(15, row_height * 0.55))
    top = y + 69 + row_height / 2
    label_x = x + 24 if labels_left_aligned else x + 173
    bar_left = x + 113 if labels_left_aligned else x + 188
    bar_max_width = width - (bar_left - x) - (179 if percentage else 111)
    for index, row in enumerate(rows):
        baseline = top + index * row_height
        value = _value(row.get("value"))
        fill = color if index == 0 else soft
        bar_width = bar_max_width * value / maximum if maximum else 0
        label = f"{_number(value, 1)} · {_percent(value / total if total else 0)}" if percentage else _number(value, 1)
        name = _category_label(row.get("name"))
        available = 78 if labels_left_aligned else 154
        parts.extend(
            [
                fitted_text(
                    label_x,
                    baseline + 5,
                    name,
                    fit_text(name, available, 17, 13),
                    available,
                    fill=INK,
                    anchor="start" if labels_left_aligned else "end",
                ),
                f'<rect data-role="contribution-bar" x="{bar_left}" y="{baseline - bar_height / 2 - 1:.2f}" width="{bar_width:.2f}" height="{bar_height:.2f}" rx="5" fill="{fill}"/>',
                text(x + width - 24, baseline + 5, label, 16, fill=MUTED, anchor="end"),
            ]
        )
    parts.append("</g>")
    return "".join(parts)


def _quarter_histogram(dates: list[object]) -> tuple[list[str], list[int]]:
    buckets: defaultdict[int, int] = defaultdict(int)
    for raw in dates:
        value = str(raw)
        try:
            year = int(value[:4])
            month = int(value[5:7])
        except (TypeError, ValueError):
            continue
        if 1 <= month <= 12:
            quarter_index = year * 4 + (month - 1) // 3
            buckets[quarter_index] += 1
    if not buckets:
        return [], []
    quarter_indices = list(range(min(buckets), max(buckets) + 1))
    labels = [f"{index // 4}Q{index % 4 + 1}" for index in quarter_indices]
    return labels, [buckets[index] for index in quarter_indices]


def _acc_histogram(values: list[object]) -> tuple[list[str], list[int], int]:
    numbers = [_value(value) for value in values]
    if not numbers:
        return [], [], -1
    minimum = min(99.5, math.floor(min(numbers) * 2) / 2)
    bins = [round(minimum + index * 0.5, 1) for index in range(max(1, round((100 - minimum) / 0.5)))]
    counts = [0] * len(bins)
    for value in numbers:
        index = min(len(bins) - 1, max(0, math.floor((value - minimum) / 0.5 + 1e-6)))
        counts[index] += 1
    average = sum(numbers) / len(numbers)
    highlight = min(len(bins) - 1, max(0, math.floor((average - minimum) / 0.5 + 1e-6)))
    return [f"{value:.1f}%" for value in bins], counts, highlight


def _bpm_histogram(values: list[object]) -> tuple[list[str], list[int], int, str]:
    numbers = [_value(value) for value in values if _value(value) > 0]
    if not numbers:
        return [], [], -1, "10 BPM 分桶"
    minimum = math.floor(min(numbers) / 10) * 10
    maximum = math.floor(max(numbers) / 10) * 10
    bins = list(range(minimum, maximum + 1, 10))
    counts = [0] * len(bins)
    for value in numbers:
        index = min(len(bins) - 1, max(0, math.floor((value - minimum) / 10)))
        counts[index] += 1
    peak = counts.index(max(counts))
    return [str(value) for value in bins], counts, peak, f"峰值 {bins[peak]}–{bins[peak] + 9} BPM · {counts[peak]} 张"


def _mini_histogram(
    *,
    role: str,
    x: float,
    number: str,
    title: str,
    color: str,
    soft: str,
    hint: str,
    labels: list[str],
    counts: list[int],
    highlight: int,
) -> str:
    y, width, height = _HIST_Y, _COL, _HIST_HEIGHT
    parts = [f'<g data-role="{role}">', _card(x, y, width, height, number, title, color, hint)]
    if not labels:
        parts.extend([_empty(x, y + 38, width, height - 38), "</g>"])
        return "".join(parts)
    left, right, top, bottom = x + 62, x + width - 29, y + 85, y + height - 54
    maximum, ticks = _count_scale(max(counts))
    slot = (right - left) / len(labels)
    for tick in reversed(ticks):
        row_y = bottom - tick / maximum * (bottom - top)
        parts.extend(
            [
                f'<line x1="{left}" y1="{row_y:.2f}" x2="{right}" y2="{row_y:.2f}" stroke="{GRID}"/>',
                text(left - 11, row_y + 5, _number(tick, 0), 15, role="count-tick", fill=MUTED, anchor="end"),
            ]
        )
    label_indices = _sample_indices(len(labels), 7 if len(labels[0]) > 4 else 10)
    for index, (label, count) in enumerate(zip(labels, counts)):
        center = left + slot * (index + 0.5)
        bar_height = (bottom - top) * count / maximum
        fill = color if index == highlight else soft
        bar_width = min(85, slot * 0.58)
        parts.append(
            f'<rect x="{center - bar_width / 2:.2f}" y="{bottom - bar_height:.2f}" width="{bar_width:.2f}" height="{bar_height:.2f}" rx="3" fill="{fill}"/>'
        )
        if index in label_indices:
            parts.append(text(center, bottom + 33, label, 15, fill=MUTED, anchor="middle"))
    parts.append("</g>")
    return "".join(parts)


def build_bpa_svg(data: dict[str, Any]) -> str:
    """Build the complete fixed-layout BPA report as SVG markup."""
    dates = list(data.get("date_ls") or [])
    time_labels, time_counts = _quarter_histogram(dates)
    time_highlight = time_counts.index(max(time_counts)) if time_counts else -1
    acc_labels, acc_counts, acc_highlight = _acc_histogram(list(data.get("acc_ls") or []))
    bpm_labels, bpm_counts, bpm_highlight, bpm_hint = _bpm_histogram(list(data.get("bpm_ls") or []))
    body = f"""{_header(data)}{_kpis(data)}{_insights(data)}{_curve(data)}{_grade(data)}{_star_efficiency(data)}
{_horizontal_bars(data, role="bpa-mod-contribution", x=_MIDDLE, number="04", title="Mod 贡献", color=TEAL, soft="#a7dcd7", key="mod_pp_ls", percentage=True, labels_left_aligned=True, adaptive_bar_max_height=32)}
{_horizontal_bars(data, role="bpa-mapper-preference", x=_RIGHT, number="05", title="Mapper 偏好", color=VIOLET, soft="#d3c3f0", key="mapper_pp_ls", percentage=False)}
{_mini_histogram(role="bpa-time-distribution", x=_LEFT, number="06", title="BP 时间分布", color=SKY, soft="#b3d9ef", hint="按季度统计", labels=time_labels, counts=time_counts, highlight=time_highlight)}
{_mini_histogram(role="bpa-acc-distribution", x=_MIDDLE, number="07", title="ACC 分布", color=EMERALD, soft="#a9dcc7", hint="0.5% 分桶", labels=acc_labels, counts=acc_counts, highlight=acc_highlight)}
{_mini_histogram(role="bpa-bpm-distribution", x=_RIGHT, number="08", title="BPM 分布", color=PINK, soft="#f0b8d2", hint=bpm_hint, labels=bpm_labels, counts=bpm_counts, highlight=bpm_highlight)}
"""
    return page.compose(HEIGHT, body)


async def render_bpa_svg(data: dict[str, Any]) -> BytesIO:
    """Rasterize the native BPA report without launching a browser."""
    return await render_svg_jpeg_async(build_bpa_svg(data), width=WIDTH, height=HEIGHT, quality=92)
