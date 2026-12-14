"""Cover cards for best, recent and first-place scores."""

# ruff: noqa: E501

from __future__ import annotations

from io import BytesIO

from .player_card import (
    MUTED,
    fit_text,
    fitted_text,
    flag_uri,
    frame,
    grade,
    headline,
    masthead,
    mods_row,
    photo,
    star,
    supporter_hearts,
    text_width,
    truncate_text,
)
from .svg_components import image, number, text
from .svg_render import escape_text, render_svg_jpeg_async, wrap_text


WIDTH = 1800
COLUMNS = 5
_MARGIN = 48
_GAP = 21
_BANNER = 248
_CARD_WIDTH = (WIDTH - 2 * _MARGIN - (COLUMNS - 1) * _GAP) // COLUMNS
_COVER_HEIGHT = 118
COVER_SIZE = (_CARD_WIDTH, _COVER_HEIGHT)
_PADDING = 16
_INNER = _CARD_WIDTH - 2 * _PADDING
_SURFACE = "#f1eff3"
_INK = "#292530"
_SUBTLE = "#776f7d"
_CARD = "#ffffff"
_DIM = "#6c6374"
_BOLD = "torus-bold"
_SEMIBOLD = "torus-semibold"


def _banner_uri(payload: dict) -> str | None:
    return payload["user"].get("banner") or next(
        (p["cover_data"] for p in payload["plays"] if p.get("cover_data")), None
    )


def _header(payload: dict, external_banner: bool) -> str:
    user = payload["user"]
    stats = user.get("statistics") or {}
    team = user.get("team") or {}
    banner = "" if external_banner else image(_banner_uri(payload), 0, 0, WIDTH, _BANNER)
    if not external_banner and not banner:
        banner = f'<rect width="{WIDTH}" height="{_BANNER}" fill="#564661"/>'
    x = _MARGIN + 144
    country = user.get("country") or "--"
    flag = flag_uri(country)
    name = truncate_text(user.get("name") or "—", WIDTH - x - 240, 44, font_kind=_SEMIBOLD)
    end = x + text_width(name, 44, font_kind=_SEMIBOLD) + 16
    hearts, heart_width = supporter_hearts(end, 119, user.get("support_level"), 24)
    country_x = end + (heart_width + 16 if hearts else 0)
    region_x = country_x + (40 if flag else 0)
    summary = f"全球 #{number(stats.get('global_rank'))}    ·    {number(stats.get('pp'), 1)} pp"
    team_x = x + text_width(summary, 22) + 24
    team_uri = team.get("flag_data")
    team_label_x = team_x + (43 if team_uri else 0)
    team_name = team.get("short_name") or team.get("name") or ""
    return f"""
<defs>
  <linearGradient id="bp-banner-fade">
    <stop stop-color="#18141e" stop-opacity=".80"/><stop offset=".26" stop-color="#17131d" stop-opacity=".66"/>
    <stop offset=".63" stop-color="#17131d" stop-opacity="0"/><stop offset="1" stop-color="#17131d" stop-opacity="0"/>
  </linearGradient>
  <linearGradient id="bp-banner-top" x2="0" y2="1">
    <stop stop-color="#110e18" stop-opacity=".53"/><stop offset=".47" stop-color="#110e18" stop-opacity="0"/>
    <stop offset="1" stop-color="#110e18" stop-opacity=".10"/>
  </linearGradient>
</defs>
{banner}
<rect width="{WIDTH}" height="{_BANNER}" fill="url(#bp-banner-fade)"/>
<rect width="{WIDTH}" height="{_BANNER}" fill="url(#bp-banner-top)"/>
{masthead(WIDTH, payload["mode"], payload["generated_at"], inset=_MARGIN)}
{photo(user.get("avatar_data"), _MARGIN, 96, 116, 116, 58, "bp-avatar")}
{headline(x, 145, name, 44)}
{hearts}{image(flag, country_x, 119, 32, 24, contain=True)}
{text(region_x, 139, country, 20, fill=MUTED)}
{text(x, 189, summary, 22, fill=MUTED)}
{image(team_uri, team_x, 168, 34, 24, contain=True)}
{fitted_text(team_label_x, 189, team_name, 21, WIDTH - _MARGIN - team_label_x, fill=MUTED) if team_name else ""}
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
    top = _BANNER
    col = 226
    start = WIDTH - _MARGIN - col * len(facts)
    parts = [
        headline(_MARGIN, _BANNER + 60, payload["section_title"], 35, fill=_INK),
        text(_MARGIN, _BANNER + 99, f"{payload['range_label']}   ·   共 {count} 项", 20, fill=_SUBTLE),
    ]
    for i, (label, value) in enumerate(facts):
        x = start + col * i
        if i:
            parts.append(f'<path d="M{x} {top + 43}v55" stroke="#dfdbe2" stroke-width="2"/>')
        parts.append(text(x + col / 2, top + 54, label, 18, fill=_SUBTLE, anchor="middle"))
        parts.append(headline(x + col / 2, top + 96, value, 31, fill=_INK, anchor="middle"))
    return "".join(parts)


def _caption(play: dict, x: int, top: int) -> tuple[str, int]:
    """Keep long song names and difficulty credits by extending the card row."""
    parts = []
    y = top + _COVER_HEIGHT + 10
    credits = "  ·  ".join(filter(None, (play.get("artist"), play.get("version"))))
    for label, start, minimum, font, color, role in (
        (play.get("title") or "—", 21, 18, _SEMIBOLD, _INK, "title"),
        (credits, 14, 13, "torus", _DIM, "credits"),
    ):
        size = fit_text(label, _INNER, start, minimum, font_kind=font)
        lines = (
            [label]
            if text_width(label, size, font_kind=font) <= _INNER
            else wrap_text(label, _INNER, size, font_kind=font)
        )
        for value in lines:
            y += size + 5
            parts.append(text(x, y, value, size, font_kind=font, fill=color, role=role))
        y += 3
    return "".join(parts), y


def _result(play: dict, x: int, top: int) -> tuple[str, int]:
    end = x + _INNER
    pp = number(play["pp"], 2)
    combo = play.get("combo")
    accuracy = number(play["accuracy"], 2) + "%"
    acc_x = end - 74 if combo is not None else end
    # Keep a gap between the grade and accuracy even on four-digit PP plays.
    available = acc_x - text_width(accuracy, 17, font_kind=_SEMIBOLD) - x - 71
    pp_size = fit_text(pp, available, 25, 15, font_kind=_BOLD)
    pp_end = x + text_width(pp, pp_size, font_kind=_BOLD)
    client = {"stable": "Stable", "lazer": "Lazer"}.get(play.get("score_version"))
    date = "  ·  ".join(filter(None, (client, play["date"])))
    mod_width = _INNER - text_width(date, 12) - 12
    mods, extra, _ = mods_row(play["mods"], play.get("speed_changes") or {}, x, top + 64, mod_width, 13, ink="#51475b")
    content = "".join(
        (
            f'<path d="M{x} {top}H{end}" stroke="#e8e4eb"/>',
            text(x, top + 35, pp, pp_size, font_kind=_BOLD, role="pp", fill="#c83878"),
            text(pp_end + 3, top + 35, "pp", 14, fill="#c83878"),
            grade(play["rank"], pp_end + 29, top + 19, 31) if play.get("rank") else "",
            headline(acc_x, top + 35, accuracy, 17, anchor="end", fill=_INK),
            headline(end, top + 35, number(combo) + "x", 15, anchor="end", fill="#554c5f") if combo is not None else "",
            mods,
            text(end, top + 64, date, 12, anchor="end", fill=_DIM),
        )
    )
    return content, top + 81 + extra


def _cover(play: dict, index: int, x: int, top: int) -> str:
    clip = f"bp-cover-{index}"
    rank = f"#{play['index']}"
    rank_width = text_width(rank, 14, font_kind=_SEMIBOLD) + 18
    # The cached cover already has the exact pixel dimensions of its slot.
    cover = play.get("cover_data")
    artwork = (
        f'<image href="{escape_text(cover)}" image-rendering="optimizeSpeed" preserveAspectRatio="none"'
        if cover
        else '<rect fill="url(#bp-missing)"'
    )
    return f"""
<defs><clipPath id="{clip}"><rect x="{x}" y="{top}" width="{_CARD_WIDTH}" height="{_COVER_HEIGHT + 15}" rx="15"/></clipPath></defs>
{artwork} x="{x}" y="{top}" width="{_CARD_WIDTH}" height="{_COVER_HEIGHT}" clip-path="url(#{clip})"/>
<rect x="{x + 13}" y="{top + 12}" width="{rank_width}" height="23" rx="11.5" fill="#1d1726" fill-opacity=".78"/>
{headline(x + 13 + rank_width / 2, top + 28, rank, 14, anchor="middle")}
{star(play.get("stars"), x + _CARD_WIDTH - 78, top + 12, 65, 23)}
"""


def _row(plays: list[dict], offset: int, top: int) -> tuple[str, int]:
    # Keep the result baselines aligned even when a caption or the Mods wrap.
    start = (WIDTH - (_CARD_WIDTH + _GAP) * len(plays) + _GAP) / 2
    positions = [start + i * (_CARD_WIDTH + _GAP) for i in range(len(plays))]
    labels = [_caption(p, x + _PADDING, top) for p, x in zip(plays, positions)]
    divider = max(y for _, y in labels) + 13
    scores = [_result(p, x + _PADDING, divider) for p, x in zip(plays, positions)]
    bottom = max(y for _, y in scores)
    parts = []
    for i, (play, x) in enumerate(zip(plays, positions)):
        parts.append(f"""
<g data-role="beatmap-card" data-index="{int(play["index"])}">
<rect x="{x}" y="{top}" width="{_CARD_WIDTH}" height="{bottom - top}" rx="15" fill="{_CARD}"/>
{_cover(play, offset + i, x, top)}
{labels[i][0]}{scores[i][0]}
</g>""")
    return "".join(parts), bottom


def build_bp_svg(payload: dict, *, external_banner: bool = False) -> tuple[str, int]:
    plays = payload["plays"]
    y = _BANNER + 138
    rows = []
    for offset in range(0, len(plays), COLUMNS):
        row, bottom = _row(plays[offset : offset + COLUMNS], offset, y)
        rows.append(row)
        y = bottom + _GAP
    height = y + _MARGIN - _GAP
    body = f"""
<defs><linearGradient id="bp-missing" x2="1" y2=".35">
  <stop stop-color="#d5c6ee"/><stop offset="1" stop-color="#f9d5e6"/>
</linearGradient></defs>
<rect y="{_BANNER}" width="{WIDTH}" height="{height - _BANNER}" fill="{_SURFACE}"/>
{_header(payload, external_banner)}{_summary(payload)}
{"".join(rows)}
"""
    return frame(WIDTH, height, body, profile=True, has_cover=external_banner), height


async def render_bp_svg(payload: dict) -> BytesIO:
    banner = _banner_uri(payload)
    svg, height = build_bp_svg(payload, external_banner=bool(banner))
    return await render_svg_jpeg_async(
        svg,
        width=WIDTH,
        height=height,
        quality=90,
        background_data_uri=banner,
        background_size=(WIDTH, _BANNER),
    )
