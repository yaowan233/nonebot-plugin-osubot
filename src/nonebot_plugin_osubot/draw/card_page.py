"""Shared player banner, summary strip and five-column layout for native cards."""

# ruff: noqa: E501

from __future__ import annotations

from collections.abc import Iterator

from .card_theme import mode_code
from .player_card import (
    MODES,
    MUTED,
    fit_text,
    fitted_text,
    flag_uri,
    frame,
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
from .svg_render import escape_text, wrap_text

WIDTH = 1800
COLUMNS = 5
MARGIN = 48
GAP = 21
BANNER = 248
CARD_WIDTH = (WIDTH - 2 * MARGIN - (COLUMNS - 1) * GAP) // COLUMNS
COVER_HEIGHT = 118
COVER_SIZE = (CARD_WIDTH, COVER_HEIGHT)
PADDING = 16
INNER = CARD_WIDTH - 2 * PADDING
SURFACE = "#f1eff3"
INK = "#292530"
SUBTLE = "#776f7d"
CARD = "#ffffff"
DIM = "#6c6374"
BOLD = "torus-bold"
SEMIBOLD = "torus-semibold"
ACCENT = "#c83878"
TEAL = "#168673"
CONTENT_TOP = BANNER + 138
CONTENT_WIDTH = WIDTH - 2 * MARGIN


def rows(items: list) -> Iterator[list[tuple[int, float]]]:
    """Return the original indices and x coordinates. Center a partial last row."""
    for offset in range(0, len(items), COLUMNS):
        count = min(COLUMNS, len(items) - offset)
        start = (WIDTH - (CARD_WIDTH + GAP) * count + GAP) / 2
        yield [(offset + i, start + i * (CARD_WIDTH + GAP)) for i in range(count)]


def panel(x: float, y: float, width: float, height: float, fill: str = CARD) -> str:
    return f'<rect x="{x}" y="{y}" width="{width}" height="{height}" rx="15" fill="{fill}"/>'


def wrap(label: str, width: float, size: int, minimum: int, font: str = SEMIBOLD) -> tuple[int, list[str]]:
    size = fit_text(label, width, size, minimum, font_kind=font)
    lines = (
        [label] if text_width(label, size, font_kind=font) <= width else wrap_text(label, width, size, font_kind=font)
    )
    return size, lines


def avatar(uri: str | None, name: str, cx: float, cy: float, size: int, key: str) -> str:
    r = size / 2
    if uri:
        return photo(uri, cx - r, cy - r, size, size, r, key)
    return f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="#fbe4ef"/>' + headline(
        cx, cy + size * 0.14, name[:1].upper(), round(size * 0.39), fill=ACCENT, anchor="middle", role="avatar-initial"
    )


def _pattern(height: int) -> str:
    """An offline banner for commands without player cover data."""
    return f"""
<defs>
  <linearGradient id="sky" x2="1" y2=".26">
    <stop stop-color="#674480"/><stop offset=".46" stop-color="#955583"/>
    <stop offset=".73" stop-color="#d46e99"/><stop offset="1" stop-color="#846db8"/>
  </linearGradient>
  <linearGradient id="trail" x2="1" y2=".4">
    <stop stop-color="#ffb2d9" stop-opacity=".04"/><stop offset="1" stop-color="#ffd2bd" stop-opacity=".45"/>
  </linearGradient>
  <clipPath id="sky-clip"><rect width="{WIDTH}" height="{height}"/></clipPath>
</defs>
<g clip-path="url(#sky-clip)" fill="none" stroke-linecap="round">
  <rect width="{WIDTH}" height="{height}" fill="url(#sky)"/>
  <path d="M490 360 Q765 -90 1070 117 T1800 -60" stroke="url(#trail)" stroke-width="218"/>
  <path d="M683 306 Q866 54 1054 183 T1462 57" stroke="white" stroke-opacity=".09" stroke-width="94"/>
  <path d="M683 306 Q866 54 1054 183 T1462 57" stroke="white" stroke-opacity=".52" stroke-width="3" stroke-dasharray="1 18"/>
  <g stroke="#fff" stroke-opacity=".34">
    <circle cx="1462" cy="57" r="50" fill="#ffc7db" fill-opacity=".3" stroke-width="6"/>
    <circle cx="1462" cy="57" r="92" stroke-width="2"/>
    <circle cx="1094" cy="27" r="33" stroke-width="5"/>
    <circle cx="1094" cy="27" r="57" stroke-width="2"/>
    <circle cx="1671" cy="267" r="103" stroke-width="12"/>
    <circle cx="1671" cy="267" r="176" stroke-width="2"/>
  </g>
</g>"""


def banner(artwork: str | None = None, *, external: bool = False, height: int = BANNER) -> str:
    background = "" if external else image(artwork, 0, 0, WIDTH, height) or _pattern(height)
    return f"""
<defs>
  <linearGradient id="page-banner-fade">
    <stop stop-color="#18141e" stop-opacity=".80"/><stop offset=".26" stop-color="#17131d" stop-opacity=".66"/>
    <stop offset=".63" stop-color="#17131d" stop-opacity="0"/><stop offset="1" stop-color="#17131d" stop-opacity="0"/>
  </linearGradient>
  <linearGradient id="page-banner-top" x2="0" y2="1">
    <stop stop-color="#110e18" stop-opacity=".53"/><stop offset=".47" stop-color="#110e18" stop-opacity="0"/>
    <stop offset="1" stop-color="#110e18" stop-opacity=".10"/>
  </linearGradient>
  <linearGradient id="right-edge">
    <stop offset=".70" stop-color="#2d1830" stop-opacity="0"/>
    <stop offset="1" stop-color="#2d1830" stop-opacity=".30"/>
  </linearGradient>
</defs>
{background}
{"" if external or artwork else f'<rect width="{WIDTH}" height="{height}" fill="url(#right-edge)"/>'}
<rect width="{WIDTH}" height="{height}" fill="url(#page-banner-fade)"/>
<rect width="{WIDTH}" height="{height}" fill="url(#page-banner-top)"/>"""


def page_title(mode: str, stamp: str, section: str | None = None) -> str:
    """Accept both the API mode keys and localized mode names used by chart payloads."""
    if section:
        return masthead(WIDTH, mode, stamp, inset=MARGIN, name=section)
    labels = {
        **MODES,
        "RXOSU": "Relax 标准模式",
        "RXTAIKO": "Relax 太鼓模式",
        "RXFRUITS": "Relax 接水果模式",
        "APOSU": "Autopilot 标准模式",
    }
    raw = mode_code(mode.removesuffix("模式").strip())
    code = next((key for key, label in labels.items() if label == mode), raw)
    return masthead(WIDTH, code, stamp, inset=MARGIN, name=labels.get(code, mode))


def header(
    name: str,
    detail: str,
    avatar_uri: str | None,
    *,
    mode: str,
    stamp: str,
    section: str | None = None,
    artwork: str | None = None,
    mode_icon: str = "",
) -> str:
    icon = text(MARGIN + 144, 188, mode_icon, 24, font_kind="extra", role="bpa-mode-icon") if mode_icon else ""
    return f"""{banner(artwork)}
{page_title(mode, stamp, section)}
{avatar(avatar_uri, name, MARGIN + 58, 154, 116, "page-avatar")}
{fitted_text(MARGIN + 144, 145, name, 44, 1100, font_kind=SEMIBOLD)}
{icon}{fitted_text(MARGIN + 144 + (35 if icon else 0), 189, detail, 22, 1100, fill=MUTED)}
"""


def player_header(
    user: dict, mode: str, stamp: str, artwork: str | None, *, external_banner: bool, show_uid: bool = False
) -> str:
    stats = user.get("statistics") or user
    team = user.get("team") or {}
    x = MARGIN + 144
    country = user.get("country") or "--"
    flag = flag_uri(country)
    name = truncate_text(user.get("name") or "—", WIDTH - x - 240, 44, font_kind=SEMIBOLD)
    end = x + text_width(name, 44, font_kind=SEMIBOLD) + 16
    hearts, heart_width = supporter_hearts(end, 119, user.get("support_level"), 24)
    country_x = end + (heart_width + 16 if hearts else 0)
    region_x = country_x + (40 if flag else 0)
    rank = f"#{number(stats['global_rank'])}" if stats.get("global_rank") else "—"
    summary = f"全球 {rank}    ·    {number(stats.get('pp'), 1)} pp"
    if show_uid and user.get("id"):
        summary += f"    ·    UID {user['id']}"
    team_x = x + text_width(summary, 22) + 24
    team_uri = team.get("flag_data")
    team_label_x = team_x + (43 if team_uri else 0)
    team_name = team.get("short_name") or team.get("name") or ""
    return f"""
{banner(artwork, external=external_banner)}
{page_title(mode, stamp)}
{avatar(user.get("avatar_data"), name, MARGIN + 58, 154, 116, "bp-avatar")}
{headline(x, 145, name, 44)}
{hearts}{image(flag, country_x, 119, 32, 24, contain=True)}
{text(region_x, 139, country, 20, fill=MUTED)}
{text(x, 189, summary, 22, fill=MUTED)}
{image(team_uri, team_x, 168, 34, 24, contain=True)}
{fitted_text(team_label_x, 189, team_name, 21, WIDTH - MARGIN - team_label_x, fill=MUTED) if team_name else ""}
"""


def score_footer(play: dict, x: float, y: float) -> tuple[str, int]:
    client = {"stable": "Stable", "lazer": "Lazer"}.get(play.get("score_version"))
    date = "  ·  ".join(filter(None, (client, play.get("date"))))
    mod_width = INNER - text_width(date, 12) - 12
    mods, extra, _ = mods_row(play["mods"], play.get("speed_changes") or {}, x, y, mod_width, 13, ink="#51475b")
    return mods + text(x + INNER, y, date, 12, anchor="end", fill=DIM), extra


def summary_facts(facts: list[tuple[str, str]] | tuple[tuple[str, str], ...]) -> tuple[int, str]:
    col = min(226, 1100 // max(1, len(facts)))
    start = WIDTH - MARGIN - col * len(facts)
    parts = []
    for i, (label, value) in enumerate(facts):
        x = start + col * i
        if i:
            parts.append(f'<path d="M{x} {BANNER + 43}v55" stroke="#dfdbe2" stroke-width="2"/>')
        parts.append(fitted_text(x + col / 2, BANNER + 54, label, 18, col - 12, fill=SUBTLE, anchor="middle"))
        size = fit_text(value, col - 18, 31, 18, font_kind=SEMIBOLD)
        parts.append(headline(x + col / 2, BANNER + 96, value, size, fill=INK, anchor="middle"))
    return start, "".join(parts)


def summary(title: str, subtitle: str, facts: list[tuple[str, str]] | tuple[tuple[str, str], ...] = ()) -> str:
    start, details = summary_facts(facts)
    return (
        fitted_text(MARGIN, BANNER + 60, title, 35, start - MARGIN - 16, fill=INK, font_kind=SEMIBOLD)
        + fitted_text(MARGIN, BANNER + 99, subtitle, 20, start - MARGIN - 16, fill=SUBTLE)
        + details
    )


def metrics(values: list[tuple[str, str, str]]) -> str:
    width = (CONTENT_WIDTH + GAP) / len(values)
    parts = []
    for i, (label, value, color) in enumerate(values):
        x = MARGIN + i * width
        size = fit_text(value, width - 68, 33, 17, font_kind=SEMIBOLD)
        parts.extend(
            (
                panel(x, CONTENT_TOP, width - GAP, 114),
                text(x + 25, CONTENT_TOP + 38, label, 18, fill=SUBTLE),
                fitted_text(x + 25, CONTENT_TOP + 86, value, size, width - 68, font_kind=SEMIBOLD, fill=color),
            )
        )
    return "".join(parts)


def compose(height: int, body: str, *, external_banner: bool = False) -> str:
    return frame(
        WIDTH,
        height,
        f"""
<defs><linearGradient id="bp-missing" x2="1" y2=".35">
  <stop stop-color="#d5c6ee"/><stop offset="1" stop-color="#f9d5e6"/>
</linearGradient></defs>
<rect y="{BANNER}" width="{WIDTH}" height="{height - BANNER}" fill="{SURFACE}"/>
{body}""",
        profile=True,
        has_cover=external_banner,
    )


def caption(play: dict, x: float, top: int) -> tuple[str, int]:
    """Keep long song names and difficulty credits by extending the card row."""
    parts = []
    y = top + COVER_HEIGHT + 10
    credits = "  ·  ".join(filter(None, (play.get("artist"), play.get("version"))))
    for label, start, minimum, font, color, role in (
        (play.get("title") or "—", 21, 18, SEMIBOLD, INK, "title"),
        (credits, 14, 13, "torus", DIM, "credits"),
    ):
        if not label:
            continue
        size, lines = wrap(label, INNER, start, minimum, font)
        for value in lines:
            y += size + 5
            parts.append(text(x, y, value, size, font_kind=font, fill=color, role=role))
        y += 3
    return "".join(parts), y


def cover_card(cover: str | None, stars: float | None, rank: str, index: int, x: float, top: int) -> str:
    clip = f"bp-cover-{index}"
    rank_width = text_width(rank, 14, font_kind=SEMIBOLD) + 18
    # The cached cover already has the exact pixel dimensions of its slot.
    artwork = (
        f'<image href="{escape_text(cover)}" image-rendering="optimizeSpeed" preserveAspectRatio="none"'
        if cover
        else '<rect fill="url(#bp-missing)"'
    )
    return f"""
<defs><clipPath id="{clip}"><rect x="{x}" y="{top}" width="{CARD_WIDTH}" height="{COVER_HEIGHT + 15}" rx="15"/></clipPath></defs>
{artwork} x="{x}" y="{top}" width="{CARD_WIDTH}" height="{COVER_HEIGHT}" clip-path="url(#{clip})"/>
<rect x="{x + 13}" y="{top + 12}" width="{rank_width}" height="23" rx="11.5" fill="#1d1726" fill-opacity=".78"/>
{headline(x + 13 + rank_width / 2, top + 28, rank, 14, anchor="middle")}
{star(stars, x + CARD_WIDTH - 78, top + 12, 65, 23)}
"""
