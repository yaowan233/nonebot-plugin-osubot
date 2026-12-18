"""Two-column score cards for a single beatmap, with its artwork shared across the page."""

from __future__ import annotations

from io import BytesIO

from ..server import PlayMode
from . import card_page as page
from .card_theme import mode_code
from .player_card import fit_text, grade, headline, mods_row, star, text_width
from .score_svg import JUDGEMENT_COLOURS
from .svg_components import number, text
from .svg_render import render_svg_jpeg_async

CARD_WIDTH = (page.CONTENT_WIDTH - page.GAP) / 2
PAD = 28
INNER = CARD_WIDTH - 2 * PAD
MISS = "#bf405b"


def _beatmap(beatmap: dict, count: int) -> tuple[str, int]:
    start, facts = page.summary_facts(
        (("BPM", number(beatmap.get("bpm"))), ("BID", str(beatmap["id"])), ("谱面成绩", str(count)))
    )
    x = page.MARGIN
    width = start - x - 20
    size, titles = page.wrap(beatmap["title"] or "—", width, 38, 28)
    y = page.BANNER + 60
    parts = [facts]
    for i, title in enumerate(titles):
        if i:
            y += size + 8
        parts.append(headline(x, y, title, size, fill=page.INK, role="map-title"))
    y += 44
    parts.append(star(beatmap["stars"], x, y - 23, 88, 30))
    credits = "   ·   ".join(filter(None, (beatmap["artist"], beatmap["version"], f"谱师 {beatmap['creator']}")))
    size, lines = page.wrap(credits, width - 102, 21, 18, "torus")
    for line in lines:
        parts.append(text(x + 102, y, line, size, fill=page.DIM, role="map-credits"))
        y += size + 8
    return "".join(parts), max(page.CONTENT_TOP, y + 10)


def _metadata(play: dict, x: float, top: int) -> tuple[str, int]:
    y = top + 43
    end = x + INNER
    index = f"#{play['index']}"
    best = play.get("best")
    failed = not play.get("passed", True)
    color = MISS if failed else page.ACCENT if best else page.DIM
    label = "   ".join(filter(None, (index, "最高分" if best else "", "未通过" if failed else "")))
    w = text_width(label, 18, font_kind=page.SEMIBOLD) + 24
    bg = "#ffedf0" if failed else "#fce7f1" if best else page.SURFACE
    parts = [
        f'<rect x="{x}" y="{y - 23}" width="{w}" height="31" rx="15.5" fill="{bg}"/>',
        headline(x + 12, y, label, 18, fill=color),
        star(play["stars"], x + w + 12, y - 23, 90, 31),
        text(end, y, play["date"], 18, fill=page.DIM, anchor="end"),
    ]
    right = end - text_width(play["date"], 18) - 16
    client = {"stable": "Stable", "lazer": "Lazer"}.get(play.get("score_version"))
    if client:
        ink = page.TEAL if client == "Lazer" else page.SUBTLE
        parts.append(headline(right, y, client, 18, fill=ink, anchor="end"))
        right -= text_width(client, 18, font_kind=page.SEMIBOLD) + 16
    left = x + w + 121
    mods, extra, _ = mods_row(play["mods"], play.get("speed_changes") or {}, left, y, right - left, 20, ink="#51475b")
    parts.append(mods or text(left, y, "NM", 20, fill=page.DIM))
    return "".join(parts), extra


def _result(play: dict, x: float, y: int) -> str:
    acc_end, combo_end = x + 425, x + 555
    acc = number(play["accuracy"], 2) + "%"
    acc_left = acc_end - text_width(acc, 32, font_kind=page.SEMIBOLD)
    pp = number(play["pp"], 2)
    pp_x = x + 94
    size = fit_text(pp, acc_left - pp_x - text_width("pp", 22) - 28, 41, 20, font_kind=page.BOLD)
    pp_end = pp_x + text_width(pp, size, font_kind=page.BOLD)
    combo = number(play["combo"]) + "x"
    combo_size = fit_text(combo, combo_end - acc_end - 24, 29, 17, font_kind=page.SEMIBOLD)
    score = number(play["score"])
    score_size = fit_text(score, x + INNER - combo_end - 24, 30, 18, font_kind=page.SEMIBOLD)
    return "".join(
        (
            grade(play.get("rank") or "F", x, y - 33, 76),
            text(pp_x, y, pp, size, fill=page.ACCENT, font_kind=page.BOLD, role="pp"),
            text(pp_end + 4, y, "pp", 22, fill=page.ACCENT),
            headline(acc_end, y, acc, 32, fill=page.INK, anchor="end"),
            headline(combo_end, y, combo, combo_size, fill=page.INK, anchor="end"),
            headline(x + INNER, y, score, score_size, fill=page.INK, anchor="end", role="score"),
        )
    )


def _judgements(play: dict, x: float, y: int, mode: str) -> str:
    items = play.get("judgements") or []
    colors = JUDGEMENT_COLOURS.get(mode, JUDGEMENT_COLOURS["STD"])
    parts = [f'<path d="M{x} {y - 37}h{INNER}" stroke="#e8e4eb"/>']
    # Keep each label and count together, even with only three Taiko judgements.
    slot = INNER / max(1, len(items))
    for i, (label, value) in enumerate(items):
        is_miss = label == "MISS"
        ink = MISS if is_miss and value else page.INK
        stripe = colors[-1] if is_miss else colors[i % len(colors)]
        count = number(value)
        offset = 13 + text_width(label, 18) + 14
        size = fit_text(count, slot - offset - 14, 24, 14, font_kind=page.SEMIBOLD)
        width = offset + text_width(count, size, font_kind=page.SEMIBOLD)
        left = x + (INNER - width) * i / max(1, len(items) - 1)
        parts.extend(
            (
                f'<rect x="{left}" y="{y - 15}" width="5" height="17" rx="2.5" fill="{stripe}"/>',
                text(left + 13, y, label, 18, fill=page.DIM, role="judgement"),
                headline(left + offset, y, count, size, fill=ink, role="judgement-count"),
            )
        )
    return "".join(parts)


def _row(plays: list[dict], top: int, mode: str) -> tuple[str, int]:
    # Share the result baseline even if custom Mod settings need a second line.
    start = page.MARGIN if len(plays) == 2 else (page.WIDTH - CARD_WIDTH) / 2
    columns = [start + i * (CARD_WIDTH + page.GAP) for i in range(len(plays))]
    headers = [_metadata(play, x + PAD, top) for play, x in zip(plays, columns)]
    baseline = top + 113 + max(extra for _, extra in headers)
    bottom = baseline + 91
    parts = []
    for play, x, (header, _) in zip(plays, columns, headers):
        parts.append(f'<g data-role="score-card" data-index="{int(play["index"])}">')
        parts.append(page.panel(x, top, CARD_WIDTH, bottom - top))
        if play.get("best"):
            parts.append(
                f'<rect data-role="best-score" x="{x}" y="{top}" width="{CARD_WIDTH}" height="{bottom - top}" '
                'rx="15" fill="none" stroke="#ef9fc3" stroke-width="2"/>'
            )
        parts.extend(
            (header, _result(play, x + PAD, baseline), _judgements(play, x + PAD, baseline + 63, mode), "</g>")
        )
    return "".join(parts), bottom


def build_score_history_svg(data: dict, *, external_banner: bool = False) -> tuple[str, int]:
    plays = data["plays"]
    mode = data.get("mode", "osu")
    header = page.player_header(
        data["user"],
        mode,
        data["generated_at"],
        data["map"].get("cover_data"),
        external_banner=external_banner,
        show_uid=True,
    )
    summary, y = _beatmap(data["map"], len(plays))
    body = [header, summary]
    ruleset = PlayMode.parse(mode)
    code = mode_code(ruleset.ruleset.name if ruleset else mode)
    for i in range(0, len(plays), 2):
        row, bottom = _row(plays[i : i + 2], y, code)
        body.append(row)
        y = bottom + page.GAP
    body.append(text(page.MARGIN, y + 20, data["disclaimer"], 18, fill=page.DIM))
    origin = "   ·   ".join(filter(None, (data.get("source"), data.get("score_version"))))
    body.append(text(page.WIDTH - page.MARGIN, y + 20, origin, 18, anchor="end", fill=page.DIM))
    height = y + 50
    return page.compose(height, "".join(body), external_banner=external_banner), height


async def render_score_history_svg(data: dict) -> BytesIO:
    banner = data["map"].get("cover_data")
    svg, height = build_score_history_svg(data, external_banner=bool(banner))
    return await render_svg_jpeg_async(
        svg,
        width=page.WIDTH,
        height=height,
        quality=90,
        background_data_uri=banner,
        background_size=(page.WIDTH, page.BANNER),
    )
