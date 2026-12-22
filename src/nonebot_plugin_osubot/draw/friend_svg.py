"""Compact two-column friend directory with presence, country and relationship indicators."""

# ruff: noqa: E501

from __future__ import annotations

from . import card_page as page
from .player_card import fit_text, fitted_text, flag_uri, headline, supporter_hearts
from .svg_components import image, text
from .svg_render import render_svg_jpeg_async


_ROW_HEIGHT = 66
_COLUMN_WIDTH = page.CONTENT_WIDTH / 2


def _friend(friend: dict, index: int, x: float, y: int) -> str:
    country = (friend.get("country") or "").upper()
    flag = flag_uri(country)
    name = friend.get("name") or "—"
    presence = "#16b984" if friend.get("online") else "#c0bac7"
    size = fit_text(name, 295, 22, 16, font_kind=page.SEMIBOLD)
    hearts, _ = supporter_hearts(x + 784, y + 21, 1 if friend.get("supporter") else 0, 24)
    mutual = ""
    if friend.get("mutual"):
        mutual = f'<rect x="{x + 704}" y="{y + 19}" width="61" height="28" rx="14" fill="#ffe8f3"/>' + headline(
            x + 734, y + 39, "互关", 16, fill=page.ACCENT, anchor="middle", role="mutual"
        )
    return f"""<g data-role="friend-row">
{page.avatar(friend.get("avatar"), name, x + 56, y + 33, 46, f"friend-{index}")}
<circle data-role="presence" cx="{x + 73}" cy="{y + 49}" r="7.5" stroke="white" stroke-width="3" fill="{presence}"/>
{fitted_text(x + 101, y + 41, name, size, 295, font_kind=page.SEMIBOLD, fill=page.INK)}
{image(flag, x + 413, y + 22, 28, 21, contain=True)}
{text(x + (451 if flag else 413), y + 39, country, 17, fill=page.DIM)}
{text(x + 517, y + 39, f"UID {friend['uid']}", 17, fill=page.SUBTLE)}
{mutual}{hearts}
</g>"""


def build_friend_svg(payload: dict) -> tuple[str, int]:
    friends = payload.get("friends") or []
    total = payload.get("total", len(friends))
    detail = f"UID {payload['me_uid']}" if payload.get("me_uid") else "osu! 玩家"
    range_text = f"{payload.get('start', 1)}–{payload.get('end', len(friends))}"
    body = [
        page.header(
            payload.get("me_name") or "osu! 玩家",
            detail,
            payload.get("me_avatar"),
            mode="FRIENDS",
            section="好友",
            stamp="OSUBOT FRIENDS   ·   /friend",
        ),
        page.summary(
            "好友列表",
            f"{range_text}   ·   排序  {payload.get('sort_label') or '默认'}",
            [
                ("好友总数", str(total)),
                ("互关", str(payload.get("mutual_count", 0))),
                ("在线", str(payload.get("online_count", 0))),
            ],
        ),
    ]
    top = page.CONTENT_TOP
    row_count = (len(friends) + 1) // 2
    bottom = top + row_count * _ROW_HEIGHT + 24
    if friends:
        body.append(page.panel(page.MARGIN, top, page.CONTENT_WIDTH, bottom - top))
        if len(friends) > 1:
            body.append(f'<path d="M{page.WIDTH / 2} {top + 22}V{bottom - 22}" stroke="#e8e4eb" stroke-width="2"/>')
        for i, friend in enumerate(friends):
            row, column = divmod(i, 2)
            x = page.MARGIN + column * _COLUMN_WIDTH
            y = top + 12 + row * _ROW_HEIGHT
            if row:
                body.append(f'<path d="M{x + 33} {y}h{_COLUMN_WIDTH - 66}" stroke="#eeeaf0"/>')
            body.append(_friend(friend, i, x, y))
    height = bottom + page.MARGIN
    return page.compose(height, "".join(body)), height


async def render_friend_svg(payload: dict) -> bytes:
    svg, height = build_friend_svg(payload)
    result = await render_svg_jpeg_async(svg, width=page.WIDTH, height=height)
    return result.getvalue()
