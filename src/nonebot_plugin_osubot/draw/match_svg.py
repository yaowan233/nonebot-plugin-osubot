"""Round-by-round scoreboard for team and individual multiplayer matches."""

from __future__ import annotations

from . import card_page as page
from . import match_page as match
from .player_card import fit_text, headline, mods_row, photo, star, text_width
from .svg_components import number, text
from .svg_render import render_svg_jpeg_async

PAD = 28
COVER_WIDTH = 262
SEPARATOR = "#ebe7ef"


def _stops(width: float) -> tuple[float, float, float]:
    """Right edges for score, accuracy and combo in either one or two columns."""
    return width * 0.635, width * 0.8, width - PAD


def _team_result(game: dict, y: float) -> str:
    left, right = 1156, match.RIGHT - PAD
    mid = (left + right) / 2
    red, blue = int(game.get("red_score") or 0), int(game.get("blue_score") or 0)
    share = red / (red + blue) if red + blue else 0.5
    split = left + (right - left) * share
    winner = game.get("winner")
    label, ink = {
        "red": ("红队胜", match.RED),
        "blue": ("蓝队胜", match.BLUE),
    }.get(winner, ("平局", page.SUBTLE))
    if red != blue:
        label += f"  +{number(abs(red - blue))}"
    space = (right - left - text_width(label, 19, font_kind=page.SEMIBOLD)) / 2 - 20
    size = min(fit_text(number(score), space, 31, 16, font_kind=page.SEMIBOLD) for score in (red, blue))
    return "".join(
        (
            headline(left, y, number(red), size, fill=match.RED, role="red-score"),
            headline(mid, y - 3, label, 19, anchor="middle", fill=ink, role="match-result"),
            headline(right, y, number(blue), size, fill=match.BLUE, anchor="end", role="blue-score"),
            f'<path d="M{left} {y + 24}H{split}" stroke="{match.ROSE}" stroke-width="10" stroke-linecap="round"/>',
            f'<path d="M{split} {y + 24}H{right}" stroke="{match.SKY}" stroke-width="10" stroke-linecap="round"/>',
            f'<path d="M{split} {y + 16}v16" stroke="white" stroke-width="4"/>',
        )
    )


def _individual_result(game: dict, y: float) -> str:
    players = game.get("players") or []
    high = max((p.get("score", 0) for p in players), default=0)
    return "".join(
        (
            text(match.RIGHT - PAD, y - 10, f"本局排名   ·   {len(players)} 名选手", 19, fill=page.DIM, anchor="end"),
            headline(match.RIGHT - PAD, y + 31, f"最高分  {number(high)}", 27, fill=page.ACCENT, anchor="end"),
        )
    )


def _map_head(game: dict, top: int, team: bool) -> tuple[str, int]:
    cover_x = page.MARGIN + PAD
    x = cover_x + COVER_WIDTH + 26
    width = (1100 if team else 1380) - x
    index = int(game.get("index") or 0)
    title = game.get("title") or f"Beatmap {game.get('map_id', '')}"
    credits = "   ·   ".join(
        filter(
            None,
            (
                game.get("version"),
                f"谱师 {game.get('creator') or 'unknown'}",
                f"BID {game['map_id']}" if game.get("map_id") else "",
            ),
        )
    )
    title_size, titles = page.wrap(title, width, 32, 25)
    size, lines = page.wrap(credits, width - 104, 19, 17, "torus")
    y = top + 61
    parts = []
    for i, line in enumerate(titles):
        if i:
            y += title_size + 6
        parts.append(headline(x, y, line, title_size, fill=page.INK, role="round-title"))
    y += 42
    parts.append(star(game.get("stars"), x, y - 22, 89, 30))
    for i, line in enumerate(lines):
        if i:
            y += size + 6
        parts.append(text(x + 104, y, line, size, fill=page.DIM))
    bottom = y + 40
    middle = (top + bottom) / 2
    cover = game.get("cover_data")
    if cover:
        parts.append(photo(cover, cover_x, top + 24, COVER_WIDTH, bottom - top - 48, 12, f"round-{index}"))
    else:
        parts.append(page.panel(cover_x, top + 24, COVER_WIDTH, bottom - top - 48, "url(#bp-missing)"))
    parts.extend(
        (
            f'<rect x="{cover_x + 12}" y="{top + 36}" width="62" height="29" rx="14.5" '
            'fill="#201627" fill-opacity=".8"/>',
            headline(cover_x + 43, top + 57, f"#{index}", 17, anchor="middle"),
            _team_result(game, middle - 2) if team else _individual_result(game, middle),
        )
    )
    return "".join(parts), bottom


def _columns(y: int, team: bool, width: float) -> str:
    score, acc, combo = _stops(width)
    parts = []
    for i, x in enumerate(match.LEFTS if width == match.COLUMN else (page.MARGIN,)):
        color = (match.RED, match.BLUE)[i] if team else page.SUBTLE
        label = ("红队", "蓝队")[i] if team else "排名     选手"
        parts.extend(
            (
                headline(x + PAD, y, label, 18, fill=color),
                text(x + score, y, "分数", 17, fill=page.SUBTLE, anchor="end"),
                text(x + acc, y, "准确率", 17, fill=page.SUBTLE, anchor="end"),
                text(x + combo, y, "最大连击", 17, fill=page.SUBTLE, anchor="end"),
            )
        )
    return "".join(parts)


def _player(player: dict, x: float, y: int, pos: int, index: int, team: bool, column: float) -> tuple[str, int]:
    score, acc, combo = _stops(column)
    left = x + PAD
    parts = ['<g data-role="match-player">']
    ink = page.INK
    if not team:
        if pos == 1:
            ink = page.ACCENT
        parts.append(headline(left, y + 9, f"#{pos}", 23, fill=ink))
        left += 60
    name = match.player_name(player)
    parts.append(page.avatar(player.get("avatar_data"), name, left + 26, y, 52, f"mp-{index}-{pos}"))
    name_x = left + 68
    width = x + score - 176 - name_x
    size, names = page.wrap(name, width, 23, 17)
    for i, line in enumerate(names):
        parts.append(headline(name_x, y - 4 + i * (size + 4), line, size, fill=ink))
    shift = (len(names) - 1) * (size + 4)
    baseline = y + 22 + shift
    mod_x = name_x
    if team and player.get("team") not in ("red", "blue"):
        parts.append(text(mod_x, baseline, "未分队", 16, fill=page.DIM))
        mod_x += 60
    if not player.get("passed", True):
        parts.append(text(mod_x, baseline, "未通过", 16, fill=match.RED))
        mod_x += 60
    mods, extra, _ = mods_row(player.get("mods") or [], {}, mod_x, baseline, width - (mod_x - name_x), 16, ink=page.DIM)
    parts.extend(
        (
            mods or text(mod_x, baseline, "NM", 16, fill=page.SUBTLE),
            match.value(x + score, y + 9, number(player.get("score")), 158, 26, color=ink),
            match.value(x + acc, y + 9, number(player.get("accuracy"), 2) + "%", 116, 23),
            match.value(x + combo, y + 9, number(player.get("combo")) + "x", 117, 23, color=page.DIM),
            "</g>",
        )
    )
    return "".join(parts), shift + extra


def _game(game: dict, top: int, team: bool) -> tuple[str, int]:
    header, y = _map_head(game, top, team)
    index = int(game.get("index") or 0)
    start = y + 6
    single = not team and len(game.get("players") or []) == 1
    width = page.CONTENT_WIDTH if single else match.COLUMN
    parts = [header, _columns(y + 26, team, width)]
    y += 43
    for i, row in enumerate(match.player_rows(game, team)):
        extra = 0
        for side, (x, player) in enumerate(zip(match.LEFTS, row)):
            if not player:
                continue
            parts.append(f'<path d="M{x + PAD} {y}h{width - 2 * PAD}" stroke="{SEPARATOR}"/>')
            content, shift = _player(player, x, y + 41, i * 2 + side + 1, index, team, width)
            parts.append(content)
            extra = max(extra, shift)
        y += 82 + extra
    if not single:
        parts.append(f'<path d="M{page.WIDTH / 2} {start}V{y - 8}" stroke="{SEPARATOR}" stroke-width="2"/>')
    bottom = y + 12
    background = page.panel(page.MARGIN, top, page.CONTENT_WIDTH, bottom - top)
    return f'<g data-role="match-game" data-index="{index}">{background}{"".join(parts)}</g>', bottom


def build_match_svg(payload: dict) -> tuple[str, int, int]:
    team = bool(payload.get("is_team"))
    header, banner_height = match.header(payload, team=team, rating=False)
    parts = [header]
    y = banner_height + 32
    for game in payload.get("games") or []:
        content, bottom = _game(game, y, team)
        parts.append(content)
        y = bottom + page.GAP
    pages = int(payload.get("page_count") or 1)
    if pages > 1:
        label = f"第 {payload.get('page_index', 1)} / {pages} 页"
        parts.append(text(page.WIDTH / 2, y + 17, label, 19, fill=page.DIM, anchor="middle"))
        y += 30
    height = y + 12
    return page.compose(height, "".join(parts)), page.WIDTH, height


async def render_match_svg(payload: dict) -> bytes:
    svg, width, height = build_match_svg(payload)
    result = await render_svg_jpeg_async(svg, width=width, height=height, quality=90)
    return result.getvalue()
