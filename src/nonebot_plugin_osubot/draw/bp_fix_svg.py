"""Theoretical full combos on the same player banner and five-column grid as BP."""

from __future__ import annotations

from io import BytesIO

from . import card_page as page
from .bp_svg import score_page
from .player_card import fit_text, grade, headline, text_width
from .svg_components import number, text
from .svg_render import render_svg_jpeg_async


def _delta(value: float) -> str:
    return f"{value:+,.2f}" if round(value, 2) else "0.00"


def _summary(payload: dict) -> str:
    count = payload.get("score_count")
    scope = f"BP 1–{count}   ·   " if count else ""
    pages = f"第 {payload.get('page', 1)} / {payload.get('pages', 1)} 页"
    subtitle = f"{scope}共 {payload['candidate_count']} 项   ·   本页 {len(payload['entries'])} 项   ·   {pages}"
    facts = (
        ("当前总 PP", number(payload["current_pp"], 2)),
        ("理论总 PP", number(payload["fixed_pp"], 2)),
        ("加权变化", _delta(payload["gain"])),
    )
    return page.summary("理论全连  ·  BP FIX", subtitle, facts)


def _result(entry: dict, x: float, top: int) -> tuple[str, int]:
    end = x + page.INNER
    old = number(entry["old_pp"], 2) + "  →"
    new = number(entry["fixed_pp"], 2)
    change = _delta(entry["gain"])
    color = {"+": page.TEAL, "-": "#bd4660"}.get(change[0], page.SUBTLE)
    change_size = fit_text(change, 76, 17, 13, font_kind=page.SEMIBOLD)
    right = end - text_width(change, change_size, font_kind=page.SEMIBOLD)
    new_x = x + text_width(old, 16) + 8
    size = fit_text(new, right - new_x - 36, 26, 16, font_kind=page.BOLD)
    unit_x = new_x + text_width(new, size, font_kind=page.BOLD) + 3
    parts = [
        f'<path d="M{x} {top}H{end}" stroke="#e8e4eb"/>',
        text(x, top + 35, old, 16, fill=page.DIM),
        text(new_x, top + 35, new, size, fill=page.ACCENT, font_kind=page.BOLD, role="pp"),
        text(unit_x, top + 35, "pp", 14, fill=page.ACCENT),
        headline(end, top + 34, change, change_size, fill=color, anchor="end", role="gain"),
    ]

    y = top + 68
    if entry.get("rank"):
        parts.append(grade(entry["rank"], x, y - 14, 27))
    acc_x = x + (34 if entry.get("rank") else 0)
    accuracy = number(entry["accuracy"], 2) + "%"
    miss = f"{entry['misses']} miss"
    miss_x = acc_x + text_width(accuracy, 16, font_kind=page.SEMIBOLD) + 13
    combo = f"{number(entry['combo'])}x → {number(entry['max_combo'])}x"
    combo_size = fit_text(combo, end - miss_x - text_width(miss, 14) - 10, 15, 12)
    footer, extra = page.score_footer(entry, x, top + 96)
    parts.extend(
        (
            headline(acc_x, y, accuracy, 16, fill=page.INK),
            text(miss_x, y, miss, 14, fill="#bd4660" if entry["misses"] else page.DIM),
            text(end, y, combo, combo_size, fill=page.DIM, anchor="end"),
            footer,
        )
    )
    return "".join(parts), top + 114 + extra


def build_bp_fix_svg(payload: dict, *, external_banner: bool = False) -> tuple[str, int]:
    user = payload["user"]
    mode = ("osu", "taiko", "fruits", "mania")[int(payload["mode"])]
    header = page.player_header(
        user, mode, payload.get("generated_at", ""), user.get("banner"), external_banner=external_banner
    )
    return score_page(payload["entries"], header, _summary(payload), _result, external_banner=external_banner)


async def render_bp_fix_svg(payload: dict) -> BytesIO:
    banner = payload["user"].get("banner")
    svg, height = build_bp_fix_svg(payload, external_banner=bool(banner))
    return await render_svg_jpeg_async(
        svg,
        width=page.WIDTH,
        height=height,
        quality=90,
        background_data_uri=banner,
        background_size=(page.WIDTH, page.BANNER),
    )
