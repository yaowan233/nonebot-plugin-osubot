"""Medal collection and achievement suggestions on the player card grid."""

# ruff: noqa: E501

from __future__ import annotations

from . import card_page as page
from .player_card import headline
from .svg_components import image, text
from .svg_render import render_svg_jpeg_async


_ICON_SIZE = 84
_TEXT_LEFT = 104
_TEXT_WIDTH = page.CARD_WIDTH - _TEXT_LEFT - 14
_ROW_GAP = 14


def _icon(uri: str | None, x: float, cy: float) -> str:
    if uri:
        return image(uri, x + 10, cy - _ICON_SIZE / 2, _ICON_SIZE, _ICON_SIZE, contain=True)
    cx = x + 10 + _ICON_SIZE / 2
    return f'<circle cx="{cx}" cy="{cy}" r="31" fill="#fff5d5" stroke="#ffcf70" stroke-width="4"/>' + headline(
        cx, cy + 11, "★", 32, fill="#d98926", anchor="middle"
    )


def _labels(item: dict) -> list[tuple[str, int, str, str]]:
    lines = []
    for label, size, minimum, fill, role in (
        (item.get("name") or "未命名成就", 20, 18, page.INK, "medal-name"),
        (item.get("grouping") or "成就", 16, 14, page.ACCENT, "medal-group"),
        (item.get("achieved_at"), 15, 15, page.DIM, "achieved-at"),
    ):
        if not label:
            continue
        font = "torus" if role == "achieved-at" else page.SEMIBOLD
        size, wrapped = page.wrap(label, _TEXT_WIDTH, size, minimum, font)
        lines.extend((line, size, fill, role) for line in wrapped)
    return lines


def build_achievement_svg(payload: dict) -> tuple[str, int]:
    items = payload.get("achievements") or []
    total = payload.get("total", len(items))
    interval = f"{payload.get('start', 1)}–{payload.get('end', len(items))}"
    detail = "   ·   ".join(filter(None, (payload.get("me_name"), payload.get("subtitle"))))
    body = [
        page.header(
            payload.get("title") or "成就列表",
            detail,
            payload.get("me_avatar_data"),
            mode="MEDALS",
            section="成就",
            stamp="OSUBOT ACHIEVEMENTS   ·   /ma   /ar",
        ),
        headline(page.WIDTH - page.MARGIN, 146, f"{interval}   /   {total}", 26, anchor="end"),
    ]
    y = page.BANNER + 32
    for row in page.rows(items):
        labels = [_labels(items[i]) for i, _ in row]
        heights = [sum(size + 6 for _, size, _, _ in lines) for lines in labels]
        row_height = max(_ICON_SIZE + 16, max(heights) + 42)
        cy = y + row_height / 2
        for (i, x), lines, height in zip(row, labels, heights):
            body.append('<g data-role="achievement-card">')
            body.append(page.panel(x, y, page.CARD_WIDTH, row_height))
            body.append(_icon(items[i].get("icon_data"), x, cy))
            baseline = cy - height / 2 - 2
            for line, size, fill, role in lines:
                baseline += size + 6
                font = "torus" if role == "achieved-at" else page.SEMIBOLD
                body.append(text(x + _TEXT_LEFT, baseline, line, size, fill=fill, role=role, font_kind=font))
            body.append("</g>")
        y += row_height + _ROW_GAP
    height = y + page.MARGIN - _ROW_GAP
    return page.compose(height, "".join(body)), height


async def render_achievement_svg(payload: dict) -> bytes:
    svg, height = build_achievement_svg(payload)
    result = await render_svg_jpeg_async(svg, width=page.WIDTH, height=height)
    return result.getvalue()
