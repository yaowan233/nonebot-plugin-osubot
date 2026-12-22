"""Native resvg renderer for the group PP leaderboard."""

# SVG geometry is materially clearer when markup remains on one line.
# ruff: noqa: E501

from __future__ import annotations

from io import BytesIO

from . import card_page as page
from .player_card import MUTED, fitted_text, headline, truncate_text, text_width
from .svg_components import text
from .svg_render import render_svg_jpeg_async

_ROW_HEIGHT = 80
_PODIUM = {
    1: ("#ebad32", "#ffebbb", "#965600"),
    2: ("#98a5bb", "#f5f8ff", "#50617d"),
    3: ("#df916a", "#fff2ec", "#a35031"),
}


def _format_global_rank(value: object) -> str:
    try:
        rank = int(value or 0)
    except (TypeError, ValueError):
        rank = 0
    return f"#{rank:,}" if rank > 0 else "—"


def _change(player: dict) -> tuple[str, str]:
    value = player.get("delta")
    if value is None:
        return "暂无历史变化", page.SUBTLE
    delta = float(value)
    if not delta:
        return "较上次无变化", page.SUBTLE
    return f"{delta:+,.1f} pp", page.TEAL if delta > 0 else page.ACCENT


def _self_tag(x: float, y: int) -> str:
    return f'<rect x="{x}" y="{y}" width="38" height="26" rx="13" fill="#e44787"/>' + headline(
        x + 19, y + 19, "你", 16, anchor="middle"
    )


def _podium(player: dict, x: float, width: int, bottom: int) -> str:
    place = player["place"]
    first = place == 1
    top = bottom - (357 if first else 302)
    cx = x + width / 2
    radius = 66 if first else 52
    cy = top + radius + (38 if first else 26)
    name = player.get("osu_name") or "未知玩家"
    name_size = 32 if first else 27
    stroke, tint, ink = _PODIUM[place]
    pp = f"{float(player.get('pp') or 0):,.1f} pp"
    rank = "全球 " + _format_global_rank(player.get("global_rank"))
    change, color = _change(player)
    crown = ""
    if first:
        crown = f'<path d="M{cx - 23} {top + 20}l12 5 11 -14 11 14 12 -5 -6 15h-34z" fill="{stroke}" stroke="white" stroke-width="2"/>'
    return f"""<g data-role="rank-podium" data-place="{place}">
{page.panel(x, top + 6, width, bottom - top, "#e5dfe8")}
{page.panel(x, top, width, bottom - top, "#fffaf1" if first else page.CARD)}
<rect x="{x + 22}" y="{top + 22}" width="62" height="40" rx="20" fill="{tint}"/>
{headline(x + 53, top + 51, f"#{place}", 25, fill=ink, anchor="middle")}
{_self_tag(x + width - 62, top + 28) if player.get("is_self") else ""}
<circle cx="{cx}" cy="{cy}" r="{radius + 5}" fill="white" stroke="{stroke}" stroke-width="5"/>
{page.avatar(player.get("avatar_data"), name, cx, cy, radius * 2, f"podium-{place}")}
{crown}
{fitted_text(cx, bottom - 130, name, name_size, width - 46, anchor="middle", font_kind=page.SEMIBOLD, fill=page.INK)}
{headline(cx, bottom - 78, pp, 41 if first else 35, fill=page.ACCENT, anchor="middle")}
{text(cx - 15, bottom - 36, rank, 19, fill=page.DIM, anchor="end")}
<path d="M{cx} {bottom - 51}v17" stroke="#d7d0db" stroke-width="2"/>
{headline(cx + 15, bottom - 36, change, 19, fill=color)}
<rect x="{cx - 65}" y="{bottom - 6}" width="130" height="6" rx="3" fill="{stroke}"/>
</g>"""


def _row(player: dict, y: int, *, pinned: bool = False) -> str:
    place = player["place"]
    name = player.get("osu_name") or "未知玩家"
    alias = player.get("qq_name")
    has_alias = alias and alias != name
    name_y = y + (35 if has_alias else 48)
    change, color = _change(player)
    pp = f"{float(player.get('pp') or 0):,.1f} pp"
    self_row = bool(player.get("is_self"))
    highlight = ""
    if self_row:
        highlight = (
            f'<rect x="{page.MARGIN}" y="{y}" width="{page.CONTENT_WIDTH}" height="{_ROW_HEIGHT}" fill="#ffedf6"/>'
            f'<rect x="{page.MARGIN}" y="{y}" width="6" height="{_ROW_HEIGHT}" rx="3" fill="#ef69a3"/>'
        )
    name = truncate_text(name, 467, 23, font_kind=page.SEMIBOLD)
    tag_x = 305 + text_width(name, 23, font_kind=page.SEMIBOLD) + 13
    return f"""<g data-role="{"pinned-row" if pinned else "rank-row"}" data-place="{place}">
{highlight}
{headline(96, y + 48, f"#{place}", 23, fill=page.ACCENT if self_row else page.DIM)}
{page.avatar(player.get("avatar_data"), name, 256, y + 40, 54, f"rank-{place}")}
{headline(305, name_y, name, 23, fill=page.INK)}
{_self_tag(tag_x, name_y - 21) if self_row else ""}
{fitted_text(305, y + 62, alias, 16, 530, fill=page.SUBTLE) if has_alias else ""}
{headline(1050, y + 48, pp, 24, fill=page.INK, anchor="end")}
{text(1370, y + 48, _format_global_rank(player.get("global_rank")), 22, fill=page.DIM, anchor="end")}
{headline(1704, y + 48, change, 21, fill=color, anchor="end", role="pp-change")}
</g>"""


def _table(payload: dict, top: int) -> tuple[str, int]:
    rows = payload.get("rows") or []
    pinned = payload.get("pinned")
    y = top + 68
    parts = []
    for x, label in ((96, "名次"), (229, "玩家"), (1050, "表现分"), (1370, "全球排名"), (1704, "PP 变化")):
        parts.append(text(x, top + 44, label, 19, fill=page.SUBTLE, anchor="end" if x >= 1050 else "start"))
    for player in rows:
        parts.append(f'<path d="M80 {y}H1720" stroke="#ede9f0" stroke-width="2"/>')
        parts.append(_row(player, y))
        y += _ROW_HEIGHT
    if pinned:
        start, end = payload["hidden_start"], payload["hidden_end"]
        if start <= end:
            gap_text = f"已省略第 {start}—{end} 名" if start < end else f"已省略第 {start} 名"
            parts.append(text(page.WIDTH / 2, y + 35, gap_text, 17, fill=page.SUBTLE, anchor="middle"))
            y += 56
        parts.append(_row(pinned, y, pinned=True))
        y += _ROW_HEIGHT
    bottom = y + 14
    return page.panel(page.MARGIN, top, page.CONTENT_WIDTH, bottom - top) + "".join(parts), bottom


def build_rank_svg(payload: dict) -> tuple[str, int]:
    podium = payload.get("podium") or []
    total = int(payload.get("total_count") or 0)
    meta = f"参榜 {total} 人" + ("   ·   展示前 20" if total > 20 else "")
    mode = payload.get("mode_name") or "osu! 模式"
    body = [
        page.banner(height=357),
        page.page_title(mode, f"更新于 {payload.get('updated_at', '')}"),
        headline(page.MARGIN, 142, "群内 PP 排名", 45),
        text(page.WIDTH - page.MARGIN, 140, meta, 22, anchor="end", fill=MUTED),
    ]
    bottom = 552
    if podium:
        widths = [520 if player["place"] == 1 else 455 for player in podium]
        x = (page.WIDTH - sum(widths) - 26 * (len(widths) - 1)) / 2
        for player, width in zip(podium, widths):
            body.append(_podium(player, x, width, bottom))
            x += width + 26
        if payload.get("rows") or payload.get("pinned"):
            table, bottom = _table(payload, bottom + 32)
            body.append(table)
    else:
        bottom = 450
        body.append(page.panel(page.MARGIN, 220, page.CONTENT_WIDTH, bottom - 220))
        body.append(text(page.WIDTH / 2, 344, "今天还没有可以进入榜单的玩家数据", 24, fill=page.DIM, anchor="middle"))
    pinned = payload.get("pinned")
    note = f"你当前位于群内第 {pinned['place']} 名" if pinned else "仅统计当前模式 PP ≥ 100 的已绑定玩家"
    body.append(text(page.MARGIN, bottom + 44, "OSUBOT GROUP RANKING", 16, fill=page.SUBTLE))
    body.append(text(page.WIDTH - page.MARGIN, bottom + 44, note, 17, fill=page.SUBTLE, anchor="end"))
    height = bottom + 75
    return page.compose(height, "".join(body)), height


async def render_rank_svg(payload: dict) -> BytesIO:
    svg, height = build_rank_svg(payload)
    return await render_svg_jpeg_async(svg, width=page.WIDTH, height=height)
