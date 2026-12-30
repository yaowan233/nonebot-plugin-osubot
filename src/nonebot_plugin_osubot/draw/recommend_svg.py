"""Recommended beatmaps, using the score card grid for all recommendation targets."""

# ruff: noqa: E501

from __future__ import annotations

from . import card_page as page
from .player_card import fit_text, headline, mods_row, text_width
from .svg_components import text
from .svg_render import render_svg_jpeg_async


def _caption(item: dict, x: float, top: int) -> tuple[str, int]:
    title, y = page.caption(item, x, top)
    parts = [title]
    y += 22
    bid = f"BID {item.get('map_id', 0)}"
    parts.append(text(x, y, bid, 15, fill=page.DIM))
    mod = (item.get("mod_str") or "NM").upper()
    if mod != "NM":
        left = x + text_width(bid, 15) + 20
        width = x + page.INNER - left
        size, lines = page.wrap(mod, width - 20, 15, 13, "torus")
        for index, line in enumerate(lines):
            y += 20 if index else 0
            mods = [line[:2], line[2:]] if line in {"HDDT", "HDHR"} else [line]
            markup, extra, _ = mods_row(mods, {}, left, y, width, size, ink=page.ACCENT)
            parts.append(markup)
            y += extra
    return "".join(parts), y


def _prediction(item: dict, x: float, top: int) -> tuple[str, int]:
    pp = f"{float(item.get('pred_pp') or 0):.2f}"
    acc = f"{float(item.get('pred_acc') or 0):.2f}%"
    gain = item.get("weighted_gain")
    change = "收益未知" if gain is None else f"{float(gain):+.2f} pp"
    color = page.SUBTLE if gain is None else page.TEAL if float(gain) >= 0 else page.ACCENT
    end = x + page.INNER
    gain_size = fit_text(change, 96, 16, 12, font_kind=page.SEMIBOLD)
    left = end - text_width(change, gain_size, font_kind=page.SEMIBOLD) - 16
    pp_size = fit_text(pp, left - x - text_width(acc, 17, font_kind=page.SEMIBOLD) - 38, 25, 15, font_kind=page.BOLD)
    pp_end = x + text_width(pp, pp_size, font_kind=page.BOLD)
    y = top + 35
    parts = [
        f'<path d="M{x} {top}H{end}" stroke="#e8e4eb"/>',
        text(x, y, pp, pp_size, fill=page.ACCENT, font_kind=page.BOLD, role="pp"),
        text(pp_end + 3, y, "pp", 14, fill=page.ACCENT),
        headline(left, y, acc, 17, fill=page.INK, anchor="end"),
        headline(end, y, change, gain_size, fill=color, anchor="end", role="gain"),
    ]
    evidence = item.get("evidence_line")
    if evidence:
        size, lines = page.wrap(evidence, page.INNER, 15, 14, "torus")
        y += 6
        for line in lines:
            y += size + 6
            parts.append(text(x, y, line, size, fill=page.DIM, role="evidence"))
    return "".join(parts), y + 19


def build_recommend_svg(payload: dict) -> tuple[str, int]:
    overall = payload.get("overall")
    titles = payload.get("section_titles") or ["推荐列表"]
    sections = (
        [overall, *(payload.get("side") or [])]
        if overall is not None
        else [{"title": titles[0], "items": payload.get("flat") or []}]
    )
    # Preserve section order and local ranks without leaving half-empty rows between groups.
    cards = []
    for section in sections:
        for rank, item in enumerate(section["items"], 1):
            badge = f"{section['title']}  #{rank}" if len(sections) > 1 else f"#{rank}"
            cards.append((item, badge))
    player_id = payload.get("player_id")
    detail = f"UID {player_id}" if player_id else "osu! 玩家"
    facts = [(s["title"], str(len(s["items"]))) for s in sections] if len(sections) > 1 else []
    body = [
        page.header(
            payload.get("username") or "osu! 玩家",
            detail,
            payload.get("avatar"),
            mode=payload.get("mode") or "osu",
            stamp="OSUBOT RECOMMEND   ·   /推荐",
            artwork=payload.get("banner"),
        ),
        page.summary(
            "推荐谱面" if facts else sections[0]["title"],
            f"共 {len(cards)} 张推荐谱面   ·   Powered by osu Recommender",
            facts,
        ),
    ]
    y = page.CONTENT_TOP
    for row in page.rows(cards):
        labels = [_caption(cards[i][0], x + page.PADDING, y) for i, x in row]
        divider = max(bottom for _, bottom in labels) + 15
        results = [_prediction(cards[i][0], x + page.PADDING, divider) for i, x in row]
        bottom = max(end for _, end in results)
        for (i, x), (label, _), (result, _) in zip(row, labels, results):
            item, rank = cards[i]
            body.append(f"""<g data-role="recommend-card">
{page.panel(x, y, page.CARD_WIDTH, bottom - y)}
{page.cover_card(item.get("cover"), item.get("stars"), rank, i, x, y)}
{label}{result}</g>""")
        y = bottom + page.GAP
    height = y + page.MARGIN - page.GAP
    return page.compose(height, "".join(body)), height


async def render_recommend_svg(payload: dict) -> bytes:
    svg, height = build_recommend_svg(payload)
    result = await render_svg_jpeg_async(svg, width=page.WIDTH, height=height)
    return result.getvalue()
