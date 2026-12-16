"""Cover cards for best, recent and first-place scores."""

# ruff: noqa: E501

from __future__ import annotations

from io import BytesIO

from . import card_page as page
from .player_card import (
    MUTED,
    fit_text,
    fitted_text,
    flag_uri,
    grade,
    headline,
    masthead,
    mods_row,
    supporter_hearts,
    text_width,
    truncate_text,
)
from .svg_components import image, number, text
from .svg_render import render_svg_jpeg_async


COVER_SIZE = page.COVER_SIZE


def _banner_uri(payload: dict) -> str | None:
    return payload["user"].get("banner") or next(
        (p["cover_data"] for p in payload["plays"] if p.get("cover_data")), None
    )


def _header(payload: dict, external_banner: bool) -> str:
    user = payload["user"]
    stats = user.get("statistics") or {}
    team = user.get("team") or {}
    x = page.MARGIN + 144
    country = user.get("country") or "--"
    flag = flag_uri(country)
    name = truncate_text(user.get("name") or "—", page.WIDTH - x - 240, 44, font_kind=page.SEMIBOLD)
    end = x + text_width(name, 44, font_kind=page.SEMIBOLD) + 16
    hearts, heart_width = supporter_hearts(end, 119, user.get("support_level"), 24)
    country_x = end + (heart_width + 16 if hearts else 0)
    region_x = country_x + (40 if flag else 0)
    summary = f"全球 #{number(stats.get('global_rank'))}    ·    {number(stats.get('pp'), 1)} pp"
    team_x = x + text_width(summary, 22) + 24
    team_uri = team.get("flag_data")
    team_label_x = team_x + (43 if team_uri else 0)
    team_name = team.get("short_name") or team.get("name") or ""
    return f"""
{page.banner(_banner_uri(payload), external=external_banner)}
{masthead(page.WIDTH, payload["mode"], payload["generated_at"], inset=page.MARGIN)}
{page.avatar(user.get("avatar_data"), name, page.MARGIN + 58, 154, 116, "bp-avatar")}
{headline(x, 145, name, 44)}
{hearts}{image(flag, country_x, 119, 32, 24, contain=True)}
{text(region_x, 139, country, 20, fill=MUTED)}
{text(x, 189, summary, 22, fill=MUTED)}
{image(team_uri, team_x, 168, 34, 24, contain=True)}
{fitted_text(team_label_x, 189, team_name, 21, page.WIDTH - page.MARGIN - team_label_x, fill=MUTED) if team_name else ""}
"""


def _summary(payload: dict) -> str:
    plays = payload["plays"]
    count = len(plays)
    avg_pp = sum(p["pp"] or 0 for p in plays) / max(count, 1)
    avg_acc = sum(p["accuracy"] for p in plays) / max(count, 1)
    peak = max((p.get("stars") or 0 for p in plays), default=0)
    facts = (
        ("平均 PP", number(avg_pp, 2)),
        ("平均准确率", number(avg_acc, 2) + "%"),
        ("最高星数", "★ " + number(peak, 2)),
    )
    return page.summary(payload["section_title"], f"{payload['range_label']}   ·   共 {count} 项", facts)


def _result(play: dict, x: int, top: int) -> tuple[str, int]:
    end = x + page.INNER
    pp = number(play["pp"], 2)
    combo = play.get("combo")
    accuracy = number(play["accuracy"], 2) + "%"
    acc_x = end - 74 if combo is not None else end
    # Keep a gap between the grade and accuracy even on four-digit PP plays.
    available = acc_x - text_width(accuracy, 17, font_kind=page.SEMIBOLD) - x - 71
    pp_size = fit_text(pp, available, 25, 15, font_kind=page.BOLD)
    pp_end = x + text_width(pp, pp_size, font_kind=page.BOLD)
    client = {"stable": "Stable", "lazer": "Lazer"}.get(play.get("score_version"))
    date = "  ·  ".join(filter(None, (client, play["date"])))
    mod_width = page.INNER - text_width(date, 12) - 12
    mods, extra, _ = mods_row(play["mods"], play.get("speed_changes") or {}, x, top + 64, mod_width, 13, ink="#51475b")
    content = "".join(
        (
            f'<path d="M{x} {top}H{end}" stroke="#e8e4eb"/>',
            text(x, top + 35, pp, pp_size, font_kind=page.BOLD, role="pp", fill="#c83878"),
            text(pp_end + 3, top + 35, "pp", 14, fill="#c83878"),
            grade(play["rank"], pp_end + 29, top + 19, 31) if play.get("rank") else "",
            headline(acc_x, top + 35, accuracy, 17, anchor="end", fill=page.INK),
            headline(end, top + 35, number(combo) + "x", 15, anchor="end", fill="#554c5f") if combo is not None else "",
            mods,
            text(end, top + 64, date, 12, anchor="end", fill=page.DIM),
        )
    )
    return content, top + 81 + extra


def _progress(play: dict, x: float, top: int) -> str:
    progress = play.get("fail_progress")
    if progress is None:
        return ""
    bottom = top + page.COVER_HEIGHT
    label = f"进度 {int(progress * 100 + 0.5)}%"
    width = text_width(label, 16, font_kind=page.SEMIBOLD) + 22
    return f"""
<g data-role="fail-progress">
<rect x="{x + 13}" y="{bottom - 40}" width="{width}" height="26" rx="8" fill="#211424" fill-opacity=".88"/>
{headline(x + 24, bottom - 21, label, 16, fill="#ffd9e4")}
<rect x="{x}" y="{bottom - 5}" width="{page.CARD_WIDTH}" height="5" fill="#211424" fill-opacity=".78"/>
<rect x="{x}" y="{bottom - 5}" width="{page.CARD_WIDTH * progress:.2f}" height="5" fill="#ff6a96"/>
</g>"""


def _row(plays: list[dict], row: list[tuple[int, float]], top: int) -> tuple[str, int]:
    # Keep the result baselines aligned even when a caption or the Mods wrap.
    labels = [page.caption(plays[i], x + page.PADDING, top) for i, x in row]
    divider = max(y for _, y in labels) + 13
    scores = [_result(plays[i], x + page.PADDING, divider) for i, x in row]
    bottom = max(y for _, y in scores)
    parts = []
    for i, (index, x) in enumerate(row):
        play = plays[index]
        rank = f"#{play['index']}"
        parts.append(f"""
<g data-role="beatmap-card" data-index="{int(play["index"])}">
{page.panel(x, top, page.CARD_WIDTH, bottom - top)}
{page.cover_card(play.get("cover_data"), play.get("stars"), rank, index, x, top)}
{_progress(play, x, top)}
{labels[i][0]}{scores[i][0]}
</g>""")
    return "".join(parts), bottom


def build_bp_svg(payload: dict, *, external_banner: bool = False) -> tuple[str, int]:
    plays = payload["plays"]
    y = page.CONTENT_TOP
    body = [_header(payload, external_banner), _summary(payload)]
    for row in page.rows(plays):
        content, bottom = _row(plays, row, y)
        body.append(content)
        y = bottom + page.GAP
    height = y + page.MARGIN - page.GAP
    return page.compose(height, "".join(body), external_banner=external_banner), height


async def render_bp_svg(payload: dict) -> BytesIO:
    banner = _banner_uri(payload)
    svg, height = build_bp_svg(payload, external_banner=bool(banner))
    return await render_svg_jpeg_async(
        svg,
        width=page.WIDTH,
        height=height,
        quality=90,
        background_data_uri=banner,
        background_size=(page.WIDTH, page.BANNER),
    )
