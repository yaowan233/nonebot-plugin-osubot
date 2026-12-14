"""Native SVG renderer for PP and global-rank history."""

# SVG geometry is materially clearer when markup remains on one line.
# ruff: noqa: E501

from __future__ import annotations

from io import BytesIO

from . import card_page as page
from .player_card import headline
from .svg_components import text
from .svg_render import render_svg_jpeg_async


WIDTH = page.WIDTH
PINK = page.ACCENT
TEAL = page.TEAL
PLOT_LEFT = 170.0
PLOT_RIGHT = WIDTH - 162.0
CHART_TOP = page.CONTENT_TOP + 114 + page.GAP
PLOT_TOP = CHART_TOP + 106.0
PLOT_BOTTOM = PLOT_TOP + 374.0
HEIGHT = int(PLOT_BOTTOM) + 76 + page.MARGIN


def _number(value: object, digits: int = 0) -> str:
    return f"{float(value or 0):,.{digits}f}"


def _signed(value: object, suffix: str = "", digits: int = 0) -> str:
    number = float(value or 0)
    sign = "+" if number >= 0 else "−"
    return f"{sign}{_number(abs(number), digits)}{suffix}"


def _date_label(value: object) -> str:
    parts = str(value).split("-")
    return f"{parts[1]}.{parts[2]}" if len(parts) == 3 else str(value)


def _bounds(values: list[float]) -> tuple[float, float]:
    lower = min(values)
    upper = max(values)
    if lower == upper:
        padding = max(abs(lower) * 0.05, 1)
    else:
        padding = (upper - lower) * 0.08
    return lower - padding, upper + padding


def _x(index: int, count: int) -> float:
    if count <= 1:
        return (PLOT_LEFT + PLOT_RIGHT) / 2
    return PLOT_LEFT + index * (PLOT_RIGHT - PLOT_LEFT) / (count - 1)


def _y(value: float, lower: float, upper: float, *, inverse: bool = False) -> float:
    ratio = (value - lower) / max(upper - lower, 1e-9)
    if not inverse:
        ratio = 1 - ratio
    return PLOT_TOP + ratio * (PLOT_BOTTOM - PLOT_TOP)


def _points(
    values: list[float | int | None], lower: float, upper: float, *, inverse: bool = False
) -> list[tuple[float, float]]:
    count = len(values)
    return [
        (_x(index, count), _y(float(value), lower, upper, inverse=inverse))
        for index, value in enumerate(values)
        if value is not None
    ]


def _point_string(points: list[tuple[float, float]]) -> str:
    return " ".join(f"{x:.2f},{y:.2f}" for x, y in points)


def _axis_labels(pp_bounds: tuple[float, float], rank_bounds: tuple[float, float]) -> str:
    parts: list[str] = []
    for index in range(5):
        ratio = index / 4
        y = PLOT_TOP + ratio * (PLOT_BOTTOM - PLOT_TOP)
        pp_value = pp_bounds[1] - ratio * (pp_bounds[1] - pp_bounds[0])
        rank_value = rank_bounds[0] + ratio * (rank_bounds[1] - rank_bounds[0])
        parts.extend(
            [
                f'<line x1="{PLOT_LEFT}" y1="{y:.2f}" x2="{PLOT_RIGHT}" y2="{y:.2f}" stroke="#e8e4eb" stroke-width="1.5"/>',
                text(PLOT_LEFT - 13, y + 6, _number(pp_value), 17, fill=PINK, role="pp-tick", anchor="end"),
                text(PLOT_RIGHT + 13, y + 6, f"#{_number(rank_value)}", 17, fill=TEAL, role="rank-tick"),
            ]
        )
    return "".join(parts)


def _date_labels(dates: list[str]) -> str:
    if not dates:
        return ""
    label_count = min(6, len(dates))
    if label_count == 1:
        indices = [0]
    else:
        indices = sorted({round(index * (len(dates) - 1) / (label_count - 1)) for index in range(label_count)})
    return "".join(
        text(_x(index, len(dates)), PLOT_BOTTOM + 41, _date_label(dates[index]), 17, fill=page.SUBTLE, anchor="middle")
        for index in indices
    )


def _chart(data: dict) -> str:
    dates = [str(value) for value in data.get("dates") or []]
    pp_values = [float(value) for value in data.get("pp_values") or []]
    rank_values = [value if value is None else int(value) for value in data.get("rank_display_values") or []]
    visible_ranks = [float(value) for value in rank_values if value is not None]
    if not pp_values or not visible_ranks:
        return page.panel(page.MARGIN, CHART_TOP, page.CONTENT_WIDTH, HEIGHT - CHART_TOP - page.MARGIN) + text(
            WIDTH / 2, (CHART_TOP + HEIGHT) / 2, "暂无数据", 20, anchor="middle", fill=page.SUBTLE
        )
    pp_bounds = _bounds(pp_values)
    rank_bounds = _bounds(visible_ranks)
    pp_points = _points(pp_values, *pp_bounds)
    rank_points = _points(rank_values, *rank_bounds, inverse=True)
    pp_line = _point_string(pp_points)
    rank_line = _point_string(rank_points)
    area = ""
    if pp_points:
        area_path = " ".join(f"L{x:.2f},{y:.2f}" for x, y in pp_points)
        area = (
            f'<path d="M{pp_points[0][0]:.2f},{PLOT_BOTTOM:.2f} {area_path} '
            f'L{pp_points[-1][0]:.2f},{PLOT_BOTTOM:.2f} Z" fill="url(#history-pp-area)" clip-path="url(#history-plot-clip)"/>'
        )
    limited = bool(data.get("rank_window_limited"))
    rank_start_index = int(data.get("rank_start_index") or 0)
    rank_marker = ""
    if limited:
        marker_x = _x(rank_start_index, len(dates))
        rank_marker = (
            f'<line data-role="rank-window-start" x1="{marker_x:.2f}" y1="{PLOT_TOP}" x2="{marker_x:.2f}" y2="{PLOT_BOTTOM}" '
            f'stroke="{TEAL}" stroke-opacity=".55" stroke-dasharray="6 6"/>'
            + text(
                marker_x,
                PLOT_TOP - 16,
                _date_label(data.get("rank_window_start") or dates[rank_start_index]),
                16,
                fill=TEAL,
                anchor="middle",
                role="rank-window-label",
            )
        )
    title_y = CHART_TOP + 51
    parts = [
        f"""<defs>
<linearGradient id="history-pp-area" x1="0" y1="0" x2="0" y2="1">
<stop stop-color="{PINK}" stop-opacity=".18"/><stop offset="1" stop-color="{PINK}" stop-opacity=".01"/>
</linearGradient>
<clipPath id="history-plot-clip">
<rect x="{PLOT_LEFT}" y="{PLOT_TOP}" width="{PLOT_RIGHT - PLOT_LEFT}" height="{PLOT_BOTTOM - PLOT_TOP}"/>
</clipPath></defs>""",
        page.panel(page.MARGIN, CHART_TOP, page.CONTENT_WIDTH, HEIGHT - CHART_TOP - page.MARGIN),
        headline(page.MARGIN + 32, title_y, "PP 与全球排名变化", 24, fill=page.INK),
        f'<path d="M1390 {title_y - 7}h32" stroke="{PINK}" stroke-width="5" stroke-linecap="round"/>',
        text(1435, title_y, "表现分数  PP", 18, fill=page.DIM),
        f'<path d="M1578 {title_y - 7}h32" stroke="{TEAL}" stroke-width="5" stroke-linecap="round"/>',
        text(1623, title_y, "全球排名", 18, fill=page.DIM),
        _axis_labels(pp_bounds, rank_bounds),
        _date_labels(dates),
        area,
        rank_marker,
        f'<polyline data-role="pp-line" points="{pp_line}" fill="none" stroke="{PINK}" stroke-width="5" stroke-linecap="round" stroke-linejoin="round" clip-path="url(#history-plot-clip)"/>',
        f'<polyline data-role="rank-line" data-start-index="{rank_start_index}" points="{rank_line}" fill="none" stroke="{TEAL}" stroke-width="4" stroke-linecap="round" stroke-linejoin="round" clip-path="url(#history-plot-clip)"/>',
    ]
    if pp_points:
        parts.append(
            f'<circle cx="{pp_points[-1][0]:.2f}" cy="{pp_points[-1][1]:.2f}" r="8" fill="#fff" stroke="{PINK}" stroke-width="3"/>'
        )
    if rank_points:
        parts.append(
            f'<circle cx="{rank_points[-1][0]:.2f}" cy="{rank_points[-1][1]:.2f}" r="5" fill="#fff" stroke="{TEAL}" stroke-width="2.5"/>'
        )
    return "".join(parts)


def build_history_svg(data: dict) -> str:
    uid = data.get("user_id")
    detail = "   ·   ".join(filter(None, (f"UID {uid}" if uid else "", data.get("source_label"))))
    rank_gain = float(data.get("rank_gain") or 0)
    rank_label = "窗口排名提升" if data.get("rank_window_limited") else "排名提升"
    facts = [
        ("起始 PP", _number(data.get("start_pp"))),
        ("当前 PP", _number(data.get("current_pp"))),
        ("最近 30 天", _signed(data.get("recent_pp_gain"), " pp")),
    ]
    metrics = [
        ("PP 净增长", _signed(data.get("pp_gain")), PINK),
        ("当前全球排名", f"#{_number(data.get('current_rank'))}", page.INK),
        (rank_label, f"{'↑' if rank_gain >= 0 else '↓'} {_number(abs(rank_gain))}", TEAL),
        ("排名变化幅度", f"{_number(data.get('rank_gain_rate'), 1)}%", page.INK),
    ]
    header = page.header(
        data.get("username") or "osu! 玩家",
        detail,
        data.get("avatar_data"),
        mode=data.get("mode") or "osu! 模式",
        stamp="OSUBOT HISTORY   ·   /history",
    )
    summary = page.summary(
        f"表现趋势   ·   最近 {int(data.get('period_days') or 1)} 天", data.get("period") or "", facts
    )
    return page.compose(HEIGHT, header + summary + page.metrics(metrics) + _chart(data))


async def render_history_svg(data: dict) -> BytesIO:
    return await render_svg_jpeg_async(build_history_svg(data), width=WIDTH, height=HEIGHT, quality=92)
