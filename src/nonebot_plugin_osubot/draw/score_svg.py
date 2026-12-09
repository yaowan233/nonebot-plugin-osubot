"""Full-bleed single-play result, shared across all four rulesets."""

from __future__ import annotations

from io import BytesIO

from .player_card import COUNTRIES, MUTED, flag_uri, frame, grade, line, masthead, mods_row, photo, rank_text, star
from .svg_components import grade_letters, image, number, text
from .player_card import fitted_text, headline, level_seal, supporter_hearts, text_width, truncate_text
from .svg_render import fit_text as fit_font, render_svg_jpeg_async, text_width as font_width

WIDTH, HEIGHT, LEFT = 1440, 900, 57
RIGHT = WIDTH - LEFT
JUDGEMENT_COLOURS = {
    "STD": ("#68c8ff", "#a4d945", "#ffd85a", "#ff5868"),
    "TAIKO": ("#70cfff", "#ffd85a", "#ff5868"),
    "CTB": ("#a4d945", "#70cfff", "#ffd85a", "#df977d", "#ff5868"),
    "MANIA": ("#aff7ff", "#ffdb66", "#a4d945", "#70cfff", "#b9adb5", "#ff5868"),
}


def _render_map_strip(data):
    title = data.get("title") or "—"
    display_size = fit_font(title, 590, 54, 51, font_kind="torus-bold")
    size = fit_font(title, 1100, display_size, 33, font_kind="torus-bold")
    version = truncate_text(data.get("version") or "", 665, 26, font_kind="torus-semibold")
    x = LEFT + font_width(version, 26, font_kind="torus-semibold") + 18
    status = str(data.get("status") or "").strip().upper()
    ink = {
        "RANKED": "#88ff82",
        "APPROVED": "#b6f08d",
        "LOVED": "#ff9ac8",
        "QUALIFIED": "#88dcec",
        "PENDING": "#f2cf7a",
    }.get(status, MUTED)
    if status == "RANKED":
        # A green edge and a dark inset keep the lettering clear on bright covers.
        status_width = font_width(status, 15, font_kind="torus-bold") + 26
        badge_x = x + 109
        status_badge = (
            f'<rect x="{badge_x}" y="216" width="{status_width}" height="25" rx="12.5" '
            'fill="#160b0e" fill-opacity=".96" stroke="#72ba66" stroke-width="1.6"/>'
            + text(badge_x + status_width / 2, 234, status, 15, anchor="middle", font_kind="torus-bold", fill=ink)
        )
    elif status:
        status_width = text_width(status, 16) + 24
        status_badge = (
            f'<rect x="{x + 105}" y="215" width="{status_width}" height="27" rx="13.5" '
            f'fill="#191820" fill-opacity=".58" stroke="{ink}" stroke-opacity=".7"/>'
            + headline(x + 117, 234, status, 16, fill=ink)
        )
    else:
        status_badge = ""
    facts = [
        f"{data['bpm']} BPM" if data.get("bpm") else "",
        data.get("length"),
        f"{data['objects']} 物件" if data.get("objects") else "",
    ]
    if data.get("mode_code") == "MANIA" and data.get("ln_ratio"):
        facts.append(f"LN占比 {data['ln_ratio']}")
    return "".join(
        (
            fitted_text(LEFT, 123, data.get("artist") or "", 26, 960, role="map-artist"),
            fitted_text(LEFT, 184, title, size, 1100, font_kind="torus-bold", role="map-title"),
            headline(LEFT, 239, version, 26, role="map-version"),
            star(data.get("stars"), x, 213, 92, 32),
            status_badge,
            text(LEFT, 279, "  ·  ".join(filter(None, facts)), 20, fill="#fcfbfa"),
        )
    )


def _render_identity(data):
    x = LEFT + 65
    name = truncate_text(data.get("username") or "—", 410, 28)
    end = x + font_width(name, 27, font_kind="torus-semibold") + 11
    level = int(data.get("support_level") or 0)
    team = data.get("team") or {}
    hearts, badge_width = supporter_hearts(end, 320, level, 18)
    country_x = end + badge_width + (10 if badge_width else 0)
    meta = []
    meta_x = x + (28 if team.get("icon") else 0)
    global_rank = ""
    if data.get("global_rank"):
        rank = f"#{number(data['global_rank'])}"
        label = f"全球 {rank}"
        if data.get("global_rank_percent") is not None:
            number_x = meta_x + text_width("全球", 17) + 4
            global_rank = text(meta_x, 366, "全球", 17)
            global_rank += rank_text(number_x, 366, rank, 21, data, compact=True, font_kind="torus-semibold")
            meta_x = number_x + font_width(rank, 21, font_kind="torus-semibold") + 18
        else:
            global_rank = text(meta_x, 366, label, 17, fill=MUTED)
            meta_x += text_width(label, 17) + 18
    if data.get("country_rank"):
        country = COUNTRIES.get(data.get("country"), "地区")
        meta.append(f"{country} #{number(data['country_rank'])}")
    rank_or_level = str(data.get("profile_third_value") or "")
    level_art = ""
    if rank_or_level.startswith("Lv.") and rank_or_level[3:].isdigit():
        region = "   ·   ".join(meta)
        level_art = text(meta_x, 366, region, 17, fill=MUTED) if region else ""
        if region:
            meta_x += text_width(region, 17) + 10
            level_art += f'<path d="M{meta_x} 352v16" stroke="white" stroke-opacity=".29"/>'
            meta_x += 11
        level_art += text(meta_x, 366, "等级", 16, fill=MUTED) + level_seal(meta_x + 39, 345, rank_or_level[3:], 28)
        meta_x += 82
        if data.get("user_id") or team.get("name"):
            level_art += f'<path d="M{meta_x - 6} 352v16" stroke="white" stroke-opacity=".29"/>'
        meta.clear()
    elif rank_or_level:
        meta.append(f"{data.get('profile_third_label') or '等级'} {rank_or_level}")
    if data.get("user_id"):
        meta.append(f"UID {data['user_id']}")
    if team.get("name"):
        meta.append(str(team["name"]))
    return "".join(
        (
            photo(data.get("avatar"), LEFT, 315, 52, 52, 26, "player-avatar"),
            headline(x, 340, name, 27),
            hearts,
            image(flag_uri(data.get("country")), country_x, 320, 24, 18, contain=True),
            text(country_x + 30, 337, data.get("country") or "", 16, fill=MUTED),
            image(team.get("icon"), x, 353, 21, 15, contain=True),
            global_rank,
            level_art,
            fitted_text(meta_x, 366, "   ·   ".join(meta), 17, 940, fill=MUTED, role="player-meta"),
        )
    )


def _render_judgements(data, top=590):
    x, width = 912, RIGHT - 912
    items = data.get("judgements") or []
    parts = [text(x, top, "命中判定", 20)]
    if data.get("judgement_total"):
        parts.append(text(x + 94, top, f"判定总数  {data['judgement_total']}", 17, fill=MUTED))
    if not items:
        parts.append(text(x, top + 45, "暂无判定数据", 18, fill=MUTED))
    cols = 3 if len(items) >= 5 and data.get("mode_code") != "CTB" else 2
    colours = JUDGEMENT_COLOURS.get(data.get("mode_code"), JUDGEMENT_COLOURS["STD"])
    for i, row in enumerate(items):
        col_x = x + (i % cols) * width / cols
        y = top + 46 + (i // cols) * 40
        colour = colours[i % len(colours)]
        parts.extend(
            (
                (
                    headline(col_x, y, "×", 22, fill="#ff5364")
                    if row.get("label") == "MISS"
                    else f'<rect x="{col_x}" y="{y - 16}" width="6" height="17" rx="2" fill="{colour}"/>'
                ),
                fitted_text(col_x + 18, y, row.get("label", ""), 20, width / cols - 83),
                headline(
                    col_x + width / cols - (31 if i % cols < cols - 1 else 4),
                    y,
                    row.get("display", number(row.get("value"))),
                    28,
                    anchor="end",
                ),
            )
        )
    if data.get("ratio"):
        parts.append(text(x, top + 114, f"黄彩比 {data['ratio']}", 16, fill=MUTED, role="mania-ratio"))
    return "".join(parts)


def _score_layout(data):
    mods = data.get("mods") or []
    score = str(data.get("score") or "—")
    mod_x = LEFT + 52 + font_width(score, 30, font_kind="torus-semibold") + 32
    mod_art, extra, mod_end = mods_row(
        [m["name"] for m in mods],
        {m["name"]: m.get("speed_change") for m in mods},
        mod_x,
        553,
        max(100, RIGHT - mod_x - 175),
        19,
    )
    if mod_art:
        divider = mod_x - 17
        mod_art = f'<path d="M{divider} 532v23" stroke="white" stroke-opacity=".42"/>' + mod_art
    owners = data.get("owners") or []
    height = HEIGHT + extra + max(0, (len(owners) - 1) // 3) * 54
    parts = [
        masthead(WIDTH, data.get("mode_code"), data.get("ended_at"), inset=LEFT, name=data.get("mode_name")),
        _render_map_strip(data),
        _render_identity(data),
        text(LEFT, 421, "表现分  |  评级", 17, fill=MUTED),
        (
            f'<rect x="{LEFT + 114}" y="402" width="47" height="22" rx="11" fill="#a8e661"/>'
            + grade_letters("A", LEFT + 137.5, 413, 13, "#2f4d19")
            if data.get("rank") == "A"
            else grade(data.get("rank"), LEFT + 114, 402, 45, data.get("rank_image"))
        ),
    ]
    pp = str(data.get("pp") or data.get("total_pp") or "—")
    parts.extend(
        (
            text(LEFT, 504, pp, 74, font_kind="torus-bold"),
            text(LEFT + font_width(pp, 74, font_kind="torus-bold") + 10, 503, "pp", 28),
            text(LEFT, 553, "总分", 19, fill=MUTED),
            headline(LEFT + 51, 553, score, 30),
            mod_art,
        )
    )
    if data.get("score_version"):
        parts.append(
            text(min(mod_end + 8, RIGHT - 150), 553 + extra, f"·  计分版本 {data['score_version']}", 17, fill=MUTED)
        )
    combo, delimiter, maximum = str(data.get("combo") or "—").partition("/")
    combo = combo.strip()
    top = 620 + extra
    parts.extend(
        (
            line(LEFT, top - 32, RIGHT),
            text(LEFT, top + 10, "准确率", 21),
            headline(LEFT, top + 68, str(data.get("accuracy", "—")), 51),
            text(LEFT + font_width(data.get("accuracy", "—"), 51, font_kind="torus-semibold") + 3, top + 68, "%", 26),
            text(LEFT, top + 104, f"失误率  {data.get('miss_rate', '—')}", 17, fill=MUTED),
            text(461, top + 10, "最高连击", 21),
            headline(461, top + 68, combo, 51),
            text(
                461 + font_width(combo, 51, font_kind="torus-semibold") + 8,
                top + 68,
                f"/ {maximum.strip()}" if delimiter else "",
                27,
            ),
            text(
                461,
                top + 104,
                f"完成率  {data.get('combo_completion', '—')}   ·   {'FC' if data.get('combo_is_full') else '未 FC'}",
                17,
                fill=MUTED,
            ),
            f'<path d="M427 {top - 8}v110 M871 {top - 8}v110" stroke="white" stroke-opacity=".28"/>',
            _render_judgements(data, top + 10),
            line(LEFT, top + 165, RIGHT),
        )
    )
    for index, owner in enumerate(owners):
        x, y = LEFT + index % 3 * 320, top + 191 + index // 3 * 54
        owner_name = str(owner.get("username") or "")
        uid = f"UID {owner.get('id', '—')}"
        # A single author can share a baseline with their ID; collaborators use one column each.
        if len(owners) == 1:
            label_x = x + 52
            shown = truncate_text(owner_name, 390, 20)
            parts.extend(
                (
                    photo(owner.get("avatar"), x, y - 8, 42, 42, 11, f"owner-{index}"),
                    text(label_x, y + 20, "谱师", 16, fill=MUTED),
                    headline(label_x + 42, y + 20, shown, 22),
                    text(label_x + 54 + font_width(shown, 22, font_kind="torus-semibold"), y + 20, uid, 17, fill=MUTED),
                )
            )
        else:
            parts.extend(
                (
                    photo(owner.get("avatar"), x, y - 7, 36, 36, 10, f"owner-{index}"),
                    fitted_text(x + 46, y + 8, f"谱师  {owner_name}", 17, 255),
                    text(x + 46, y + 29, uid, 14, fill=MUTED),
                )
            )
    parts.append(
        text(
            RIGHT,
            height - 70,
            f"谱面 ID  {data.get('map_id', '—')}   /   谱集 ID  {data.get('set_id', '—')}",
            18,
            fill="#f7f6f5",
            anchor="end",
        )
    )
    return frame(WIDTH, height, "".join(parts), has_cover=bool(data.get("cover"))), height


def build_score_svg(data: dict) -> str:
    return _score_layout(data)[0]


async def render_score_svg(data: dict) -> BytesIO:
    svg, height = _score_layout(data)
    return await render_svg_jpeg_async(svg, width=WIDTH, height=height, background_data_uri=data.get("cover") or None)
