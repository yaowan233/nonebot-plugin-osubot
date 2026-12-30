"""Match MVP and individual rating cards, grouped by team or ordered by rank."""

from __future__ import annotations

from io import BytesIO

from . import card_page as page
from . import match_page as match
from .player_card import fit_text, headline, text_width
from .svg_components import number, text
from .svg_render import render_svg_jpeg_async

TOTAL_END = 529
MEAN_END = 685
RATING_END = match.COLUMN - 28


def _percent(value: object) -> str:
    return f"{float(value or 0):.1%}"


def _record(player: dict, team: bool) -> str:
    if team:
        return player.get("record_text") or (
            f"{number(player.get('wins'))}W—{number(player.get('losses'))}L   ·   {_percent(player.get('win_rate'))}"
        )
    return (
        f"TOP 1   {number(player.get('top1_count'))} / {number(player.get('played'))}"
        f"   ·   {_percent(player.get('top1_rate'))}"
    )


def _mvp(data: dict, top: int, team: bool) -> str:
    mvp = data.get("mvp") or {}
    name = match.player_name(mvp)
    cx, cy = page.MARGIN + 92, top + 92
    left = cx + 90
    if team:
        side = mvp.get("team")
        team_name = data.get(f"{side}_name") or {"red": "红队", "blue": "蓝队"}.get(side, "未分队")
        if text_width(team_name, 15) > 500:
            team_name = "红队" if side == "red" else "蓝队"
        subtitle = "   ·   ".join(filter(None, (team_name, f"{number(mvp.get('wins'))}W—{number(mvp.get('losses'))}L")))
        stats = (
            ("评分", number(mvp.get("rating"), 2)),
            ("总分", number(mvp.get("total_score"))),
            ("胜率", _percent(mvp.get("win_rate"))),
        )
    else:
        subtitle = f"{number(mvp.get('top1_count'))} 次第一   ·   {number(mvp.get('played'))} 次出场"
        stats = (
            ("最高评分", number(mvp.get("rating"), 2)),
            ("最多 TOP 1", f"{number(data.get('max_top1_count'))} 次"),
            ("最高总分", number(data.get("max_total_score"))),
            ("平均评分", number(data.get("average_rating"), 2)),
        )
    step = 300 if team else 260
    start = match.RIGHT - len(stats) * step
    name_size = fit_text(name, start - left - 26, 38, 18, font_kind=page.SEMIBOLD)
    sub_size = fit_text(subtitle, start - left - 26, 20, 15)
    parts = [
        '<g data-role="match-mvp">',
        page.panel(page.MARGIN, top, page.CONTENT_WIDTH, 184),
        f'<circle cx="{cx}" cy="{cy}" r="63" fill="none" stroke="#f397be" stroke-width="4"/>',
        page.avatar(mvp.get("avatar_data"), name, cx, cy, 114, "mvp-avatar"),
        f'<path transform="translate({left} {top + 35})" d="M0 0L7 6L13 -3L19 6L26 0L23 15H3Z" fill="{page.ACCENT}"/>',
        headline(left + 37, top + 50, "本场 MVP", 19, fill=page.ACCENT),
        headline(left, top + 103, name, name_size, fill=page.INK),
        text(left, top + 144, subtitle, sub_size, fill=page.DIM),
    ]
    for i, (label, value) in enumerate(stats):
        x = start + i * step
        if i:
            parts.append(f'<path d="M{x} {cy - 35}v70" stroke="#e6e2ea" stroke-width="2"/>')
        size = fit_text(value, step - 28, 37, 18, font_kind=page.BOLD)
        parts.extend(
            (
                text(x + step / 2, cy - 14, label, 19, fill=page.DIM, anchor="middle"),
                text(
                    x + step / 2,
                    cy + 38,
                    value,
                    size,
                    fill=page.ACCENT if not i else page.INK,
                    font_kind=page.BOLD,
                    anchor="middle",
                ),
            )
        )
    return "".join(parts) + "</g>"


def _columns(data: dict, team: bool, y: int) -> str:
    parts = []
    single = not team and len(data.get("players") or []) == 1
    for i, x in enumerate(((page.WIDTH - match.COLUMN) / 2,) if single else match.LEFTS):
        title = "个人排名"
        color = page.INK
        if team:
            title = data.get(("red_name", "blue_name")[i]) or ("红队", "蓝队")[i]
            if text_width(title, 15, font_kind=page.SEMIBOLD) > 320:
                title = ("红队", "蓝队")[i]
            color = (match.RED, match.BLUE)[i]
        size = fit_text(title, 320, 25, 15, font_kind=page.SEMIBOLD)
        parts.append(headline(x + 28, y, title, size, fill=color))
        for offset, label in ((TOTAL_END, "总分"), (MEAN_END, "均分"), (RATING_END, "评分")):
            parts.append(text(x + offset, y, label, 18, fill=page.SUBTLE, anchor="end"))
    return "".join(parts)


def _player(
    player: dict, x: float, top: int, height: int, rank: int, team: bool, caption: tuple[int, list[str]]
) -> str:
    size, lines = caption
    y = top + height / 2
    color = {"red": match.RED, "blue": match.BLUE}.get(player.get("team"), page.ACCENT) if team else page.ACCENT
    parts = [
        f'<g data-role="rating-player" data-rank="{rank}">',
        page.panel(x, top, match.COLUMN, height),
        headline(x + 27, y + 8, f"#{rank}", 22, fill=color if rank == 1 else page.SUBTLE),
        page.avatar(player.get("avatar_data"), match.player_name(player), x + 111, y, 68, f"rating-avatar-{rank}"),
    ]
    for i, line in enumerate(lines):
        baseline = top + height - 66 - (len(lines) - i - 1) * (size + 5)
        parts.append(headline(x + 163, baseline, line, size, fill=page.INK))
    record = _record(player, team)
    if team and player.get("team") not in ("red", "blue"):
        record = f"未分队   {record}"
    parts.extend(
        (
            text(x + 163, top + height - 33, record, fit_text(record, 210, 17, 14), fill=page.DIM),
            match.value(x + TOTAL_END, y + 9, number(player.get("total_score")), 146, 24),
            match.value(x + MEAN_END, y + 9, number(player.get("average_score")), 133, 23, color=page.DIM),
            match.value(x + RATING_END, y + 11, number(player.get("rating"), 2), 104, 34, color=color),
            "</g>",
        )
    )
    return "".join(parts)


def build_rating_svg(data: dict) -> tuple[str, int]:
    team = data.get("team_type") in {"team-vs", "tag-team-vs"}
    header, banner_height = match.header(data, team=team, rating=True)
    top = banner_height + 32
    parts = [header, _mvp(data, top, team), _columns(data, team, top + 237)]
    ranks = {p["user_id"]: i for i, p in enumerate(data.get("players") or [], start=1) if p.get("user_id")}
    top += 259
    for i, row in enumerate(match.player_rows(data, team)):
        captions = {j: page.wrap(match.player_name(p), 209, 24, 18) for j, p in enumerate(row) if p}
        height = 118 + max((len(lines) - 1) * (size + 5) for size, lines in captions.values())
        for side, player in enumerate(row):
            if player is None:
                continue
            rank = player.get("rank") or ranks.get(player.get("user_id"), i * 2 + side + 1)
            x = match.LEFTS[side] if team or row[1] else (page.WIDTH - match.COLUMN) / 2
            parts.append(_player(player, x, top, height, rank, team, captions[side]))
        top += height + page.GAP
    height = top + page.MARGIN - page.GAP
    return page.compose(height, "".join(parts)), height


async def render_rating_svg(data: dict) -> BytesIO:
    svg, height = build_rating_svg(data)
    return await render_svg_jpeg_async(svg, width=page.WIDTH, height=height, quality=90)
