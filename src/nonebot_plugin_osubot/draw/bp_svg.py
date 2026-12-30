"""Cover cards for best, recent and first-place scores."""

# ruff: noqa: E501

from __future__ import annotations

from collections.abc import Callable
from io import BytesIO

from . import card_page as page
from .player_card import fit_text, grade, headline, text_width
from .svg_components import number, text
from .svg_render import render_svg_jpeg_async


COVER_SIZE = page.COVER_SIZE


def _banner_uri(payload: dict) -> str | None:
    return payload["user"].get("banner") or next(
        (p["cover_data"] for p in payload["plays"] if p.get("cover_data")), None
    )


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


def _result(play: dict, x: float, top: int) -> tuple[str, int]:
    end = x + page.INNER
    pp = number(play["pp"], 2)
    combo = play.get("combo")
    accuracy = number(play["accuracy"], 2) + "%"
    acc_x = end - 74 if combo is not None else end
    # Keep a gap between the grade and accuracy even on four-digit PP plays.
    available = acc_x - text_width(accuracy, 17, font_kind=page.SEMIBOLD) - x - 71
    pp_size = fit_text(pp, available, 25, 15, font_kind=page.BOLD)
    pp_end = x + text_width(pp, pp_size, font_kind=page.BOLD)
    footer, extra = page.score_footer(play, x, top + 64)
    content = "".join(
        (
            f'<path d="M{x} {top}H{end}" stroke="#e8e4eb"/>',
            text(x, top + 35, pp, pp_size, font_kind=page.BOLD, role="pp", fill="#c83878"),
            text(pp_end + 3, top + 35, "pp", 14, fill="#c83878"),
            grade(play["rank"], pp_end + 29, top + 19, 31) if play.get("rank") else "",
            headline(acc_x, top + 35, accuracy, 17, anchor="end", fill=page.INK),
            headline(end, top + 35, number(combo) + "x", 15, anchor="end", fill="#554c5f") if combo is not None else "",
            footer,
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


def _row(
    plays: list[dict],
    row: list[tuple[int, float]],
    top: int,
    result: Callable[[dict, float, int], tuple[str, int]],
) -> tuple[str, int]:
    # Keep the result baselines aligned even when a caption or the Mods wrap.
    labels = [page.caption(plays[i], x + page.PADDING, top) for i, x in row]
    divider = max(y for _, y in labels) + 13
    scores = [result(plays[i], x + page.PADDING, divider) for i, x in row]
    bottom = max(y for _, y in scores)
    parts = []
    for (index, x), (label, _), (score, _) in zip(row, labels, scores):
        play = plays[index]
        if "new_rank" in play:
            role, position = "bp-fix-entry", play["new_rank"]
            rank = f"#{position}" if play["old_rank"] == position else f"#{play['old_rank']} → #{position}"
        else:
            role, position = "beatmap-card", play["index"]
            rank = f"#{position}"
        parts.append(f"""
<g data-role="{role}" data-index="{int(position)}">
{page.panel(x, top, page.CARD_WIDTH, bottom - top)}
{page.cover_card(play.get("cover_data"), play.get("stars"), rank, index, x, top)}
{_progress(play, x, top)}
{label}{score}
</g>""")
    return "".join(parts), bottom


def score_page(
    plays: list[dict],
    header: str,
    summary: str,
    result: Callable[[dict, float, int], tuple[str, int]],
    *,
    external_banner: bool,
) -> tuple[str, int]:
    y = page.CONTENT_TOP
    body = [header, summary]
    for row in page.rows(plays):
        content, bottom = _row(plays, row, y, result)
        body.append(content)
        y = bottom + page.GAP
    height = y + page.MARGIN - page.GAP
    return page.compose(height, "".join(body), external_banner=external_banner), height


def build_bp_svg(payload: dict, *, external_banner: bool = False) -> tuple[str, int]:
    header = page.player_header(
        payload["user"], payload["mode"], payload["generated_at"], _banner_uri(payload), external_banner=external_banner
    )
    return score_page(payload["plays"], header, _summary(payload), _result, external_banner=external_banner)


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
