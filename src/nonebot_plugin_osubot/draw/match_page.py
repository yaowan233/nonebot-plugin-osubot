"""Match identity, scoreboard and player columns shared by /mp and /rt."""

from __future__ import annotations

from collections.abc import Iterator
from itertools import zip_longest

from . import card_page as page
from .player_card import MUTED, fit_text, headline, text_width
from .svg_components import number, text

RED = "#cb456a"
BLUE = "#3375be"
ROSE = "#f36d91"
SKY = "#62aceb"
COLUMN = (page.CONTENT_WIDTH - page.GAP) / 2
RIGHT = page.WIDTH - page.MARGIN
LEFTS = (page.MARGIN, RIGHT - COLUMN)


def player_name(player: dict) -> str:
    return str(player.get("name") or player.get("user_id") or "未知选手")


def value(x: float, y: float, label: str, width: float, size: int, *, color: str = page.INK) -> str:
    size = fit_text(label, width, size, 14, font_kind=page.SEMIBOLD)
    return headline(x, y, label, size, anchor="end", fill=color)


def _scoreboard(data: dict, team: bool) -> str:
    left = 936 if team else 1216
    center = (left + RIGHT) / 2
    parts = [
        f'<rect x="{left}" y="96" width="{RIGHT - left}" height="116" rx="22" '
        'fill="#211627" fill-opacity=".59" stroke="white" stroke-opacity=".2"/>'
    ]
    if team:
        for side, x, color, anchor, default, dx in (
            ("red", left + 32, "#ff91ac", "start", "红队", -52),
            ("blue", RIGHT - 32, "#92d3ff", "end", "蓝队", 52),
        ):
            name = data.get(f"{side}_name") or default
            size, lines = page.wrap(name, 262, 29, 18)
            y = 154 + size * 0.34 - (len(lines) - 1) * (size + 6) / 2
            for line in lines:
                parts.append(headline(x, y, line, size, anchor=anchor))
                y += size + 6
            wins = number(data.get(f"{side}_wins"))
            size = fit_text(wins, 74, 58, 26, font_kind=page.BOLD)
            parts.append(
                text(center + dx, 154 + size * 0.35, wins, size, font_kind=page.BOLD, fill=color, anchor="middle")
            )
        parts.append(headline(center, 166, ":", 42, anchor="middle", fill=MUTED))
    else:
        parts.append(f'<path d="M{center} 127v54" stroke="white" stroke-opacity=".35"/>')
        for x, count, label in (
            (center - 134, data.get("game_count"), "局"),
            (center + 134, data.get("player_count"), "名选手"),
        ):
            width = text_width(number(count), 48, font_kind=page.SEMIBOLD)
            split = x + (width - text_width(label, 20)) / 2
            parts.append(headline(split - 9, 170, number(count), 48, anchor="end"))
            parts.append(text(split + 9, 167, label, 20, fill=MUTED))
    return "".join(parts)


def header(data: dict, *, team: bool, rating: bool) -> tuple[str, int]:
    room = str(data.get("match_id") or "")
    section = ("团队赛" if team else "个人混战") + ("评分" if rating else "战报")
    time_range = data.get("time_range") or ""
    title = data.get("title") or "Multiplayer Match"
    size, lines = page.wrap(title, 850 if team else 1120, 45, 25)
    extra = max(0, len(lines) - 2) * (size + 5)
    parts = [
        page.banner(height=page.BANNER + extra),
        page.page_title("RT" if rating else "MP", time_range, section),
        _scoreboard(data, team),
    ]
    y = 145 + extra - (len(lines) - 1) * (size + 5)
    for line in lines:
        parts.append(headline(page.MARGIN, y, line, size))
        y += size + 5
    details = [f"MP {room}"]
    if team:
        if n := data.get("team_size"):
            details.append(f"{n}v{n}")
        details.extend((f"{number(data.get('game_count'))} 局", f"{number(data.get('player_count'))} 名选手"))
    if rating:
        details.append(data.get("algorithm"))
    else:
        if data.get("complete") and data.get("duration"):
            details.append(data["duration"])
        if "进行中" not in time_range:
            details.append("已结束" if data.get("complete") else "进行中")
    parts.append(text(page.MARGIN, 193 + extra, "    ·    ".join(filter(None, details)), 22, fill=MUTED))
    return "".join(parts), page.BANNER + extra


def player_rows(data: dict, team: bool) -> Iterator[tuple[dict | None, dict | None]]:
    """Pair opponents by side or individual players in reading order."""
    players = data.get("players") or []
    if team:
        yield from zip_longest(data.get("red_players") or [], data.get("blue_players") or [])
        players = [p for p in players if p.get("team") not in ("red", "blue")]
    yield from zip_longest(players[::2], players[1::2])
