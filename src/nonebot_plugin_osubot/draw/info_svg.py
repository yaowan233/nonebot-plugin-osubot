"""Portrait player profile for native bot image responses."""

from __future__ import annotations

import asyncio
import base64
import colorsys
import re
from io import BytesIO
from functools import lru_cache

from PIL import Image, ImageChops, ImageEnhance, ImageFilter, ImageOps

from .player_card import COUNTRIES, MUTED, change, flag_uri, frame, grade, line, masthead, metric, mods_row, photo, star
from .player_card import HISTORY_RANK, LUSTROUS, rank_text
from .svg_components import grade_letters, gradient_text, image, number, text
from .player_card import fit_text, fitted_text, headline, level_seal, supporter_hearts, text_width, truncate_text
from .svg_render import font_for_text, render_svg_jpeg_async, trim_horizontal_bars, text_width as font_width

WIDTH, LEFT, RIGHT = 1120, 56, 1066
BP_ROW_HEIGHT = 72
TABLE_DETAIL_OPACITY = 0.64


def _duration(seconds: object) -> str:
    """Format a play time in seconds as a readable duration."""
    try:
        total = int(float(seconds or 0))
    except (TypeError, ValueError):
        return "0 秒"
    if total >= 86400:
        return f"{total // 86400}天{total % 86400 // 3600}时{total % 3600 // 60}分"
    if total >= 3600:
        return f"{total // 3600} 小时 {total % 3600 // 60} 分"
    return f"{total // 60} 分 {total % 60} 秒"


def _identity(user):
    stats = user.get("statistics") or {}
    username = user.get("username") or "—"
    name_size = fit_text(username, 270, 80, 60, font_kind="torus-bold")
    name = truncate_text(username, 714, name_size, font_kind="torus-bold")
    team = user.get("team") or {}
    country = user.get("country_code") or ""
    country_name = COUNTRIES.get(country)
    meta = [
        f"{country_name} · {country}" if country_name else country,
        f"UID {user['id']}" if user.get("id") else None,
        f"加入于 {str(user['join_date'])[:10].replace('-', '.')}" if user.get("join_date") else None,
    ]
    parts = [
        photo(user.get("avatar_data"), LEFT, 135, 142, 142, 25, "player-avatar"),
        text(LEFT + 168, 215, name, name_size, font_kind="torus-bold"),
        supporter_hearts(
            LEFT + 187 + font_width(name, name_size, font_kind="torus-bold"),
            179 - (name_size - 60) / 2,
            user.get("support_level"),
            31,
        )[0],
        image(flag_uri(user.get("country_code")), LEFT + 169, 247, 30, 21, contain=True),
    ]
    team_name = team.get("name") or team.get("short_name")
    team_flag = team.get("flag_data")
    meta_x = LEFT + 211
    meta_width = RIGHT - meta_x - (150 if team_name or team_flag else 0)
    details = truncate_text("    |    ".join(filter(None, meta)), meta_width, 21)
    if details:
        parts.append(text(meta_x, 269, details, 21, fill=MUTED, font_kind="torus"))
        meta_x += text_width(details, 21)
    if team_name or team_flag:
        if details:
            parts.append(f'<path d="M{meta_x + 18} 251v20" stroke="white" stroke-opacity=".7"/>')
            meta_x += 38
        if team_flag:
            parts.append(image(team_flag, meta_x, 248, 40, 26, contain=True))
            meta_x += 48
        if team_name:
            parts.append(fitted_text(meta_x, 269, team_name, 21, RIGHT - meta_x, fill=MUTED))
    rank = stats.get("global_rank")
    dividers = (432, 638, 839)
    items = (
        (63, "表现分", metric(stats.get("pp"), 2), "pp_change"),
        ((dividers[0] + dividers[1]) / 2, "全球排名", f"#{number(rank)}" if rank else "—", "rank_change"),
        (
            (dividers[1] + dividers[2]) / 2,
            f"{country_name}排名" if country_name else "地区排名",
            f"#{number(stats['country_rank'])}" if stats.get("country_rank") else "—",
            "country_rank_change",
        ),
        (871, "准确率", metric(stats.get("hit_accuracy"), 2, "%"), "acc_change"),
    )
    for i, (x, label, value, key) in enumerate(items):
        centered = i in (1, 2)
        anchor = "middle" if centered else "start"
        width = dividers[i] - dividers[i - 1] - 24 if centered else RIGHT - x
        label_x = dividers[i - 1] + 12 if centered else x
        parts.append(text(label_x, 352 if i == 0 else 365, label, 22, opacity=0.88))
        if key == "rank_change" and rank and stats.get("global_rank_percent") is not None:
            size = fit_text(value, width, 66, 12, font_kind="torus-bold")
            parts.append(rank_text(x, 435, value, size, stats, font_kind="torus-bold", anchor=anchor))
        elif i == 0:
            whole, dot, fraction = value.partition(".")
            integer_size = fit_text(whole, 256, 80, 32, font_kind="torus-bold")
            fraction_size = round(integer_size * 0.60)
            parts.append(text(x, 433, whole, integer_size, font_kind="torus-bold"))
            unit_x = x + font_width(whole, integer_size, font_kind="torus-bold")
            if dot and fraction.strip("0"):
                parts.append(headline(unit_x, 433, dot + fraction, fraction_size))
                unit_x += font_width(dot + fraction, fraction_size, font_kind="torus-semibold")
            parts.append(text(unit_x + 9, 433, "pp", 30))
        else:
            max_size = (62, 58, 60)[i - 1]
            size = fit_text(value, width, max_size, 12, font_kind="torus-semibold")
            parts.append(headline(x, 435, value, size, anchor=anchor))
        if i:
            parts.append(f'<path d="M{dividers[i - 1]} 344v105" stroke="white" stroke-opacity=".25"/>')
        parts.append(change(x, 455, user.get(key), anchor=anchor))
    level = stats.get("level") or {}
    pct = max(0, min(100, level.get("progress") or 0))
    parts.extend(
        (
            text(LEFT + 5, 512, "等级", 22, fill=MUTED),
            level_seal(124, 480, level.get("current", "—"), 55),
            '<rect x="194" y="504" width="86" height="5" rx="2.5" fill="white" fill-opacity=".37"/>',
            f'<rect x="194" y="504" width="{0.86 * pct}" height="5" rx="2.5" fill="#fff"/>',
            headline(295, 513, f"{pct}%", 22),
            text(395, 515, f"关注者   {metric(user.get('follower_count'))}", 21),
            text(618, 515, f"成就   {metric(user.get('achievement_count'))}", 21),
        )
    )
    return "".join(parts)


def _trend_lines(values, days, best, worst):
    flat = best == worst
    left, right = (329, 1029) if flat else (322, 1042)
    colour, width = ("#f2f5f8", 3.2) if flat else ("#e3b6de", 2.9)
    # Keep missing days on the time axis without connecting across them.
    runs = []
    previous_day = -2
    for day, rank in values:
        if day != previous_day + 1:
            runs.append([])
        x = left + (right - left) * day / max(1, days - 1)
        y = 606.5 if flat else 584 + 50.5 * (rank - best) / (worst - best)
        runs[-1].append((x, y))
        previous_day = day

    parts = []
    for points in runs:
        if len(points) > 1:
            coordinates = " ".join(f"{x:.1f},{y:.1f}" for x, y in points)
            parts.append(
                f'<polyline points="{coordinates}" fill="none" stroke="{colour}" '
                f'stroke-width="{width}" stroke-linejoin="round"/>'
            )
        if len(points) == 1:
            markers = points
        elif flat:
            markers = [points[0], points[-1]]
        else:
            markers = []
        for x, y in markers:
            parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{5.5 if flat else 2.5}" fill="{colour}"/>')
    return "".join(parts)


def _trend(user):
    history = user.get("rank_history") or []
    values = [(i, v) for i, v in enumerate(history) if isinstance(v, (int, float)) and 0 < v < float("inf")]
    ranks = [v for _, v in values]
    best, worst = min(ranks, default=None), max(ranks, default=None)
    flat = bool(ranks) and best == worst
    top, height, radius = (567, 116, 20) if flat else (555, 133, 16)
    frame_rect = f'x="{LEFT}" y="{top + 0.5}" width="{RIGHT - LEFT}" height="{height}" rx="{radius}"'
    rim = "#b8e1ed" if flat else "#ffffff"
    parts = [
        f'<rect {frame_rect} fill="none" stroke="#121015" stroke-opacity=".22" stroke-width="4.5"/>',
        f'<rect {frame_rect} fill="white" fill-opacity=".018" stroke="{rim}" stroke-opacity=".24" stroke-width="2.5"/>',
        text(83, top + 45, f"近{len(history)}天全球排名" if history else "全球排名趋势", 24),
    ]
    if not values:
        return "".join(parts) + text(84, 651, "暂无排名记录", 20, fill=MUTED)

    start_rank, end_rank = f"#{number(ranks[0])}", f"#{number(ranks[-1])}"
    if flat:
        size = fit_text(end_rank, 218, 46, 15, font_kind="torus-bold")
        parts.append(gradient_text(84, 660, end_rank, size, *LUSTROUS, font_kind="torus-bold"))
    else:
        size = fit_text(start_rank + end_rank, 146, 41, 12, font_kind="torus-semibold")
        font = font_for_text(start_rank, size, font_kind="torus-semibold")
        start_box = font.getbbox(start_rank, anchor="ls")
        end_box = font.getbbox(end_rank, anchor="ls")
        baseline = 650
        arrow_x = 83 + start_box[2] + 21
        arrow_y = baseline + (min(start_box[1], end_box[1]) + max(start_box[3], end_box[3])) / 2
        parts.extend(
            (
                headline(83, baseline, start_rank, size),
                f'<path d="M{arrow_x} {arrow_y}h29m-9-7 9 7-9 7" fill="none" stroke="#f3efef" '
                'stroke-width="2.8" stroke-linecap="round" stroke-linejoin="round"/>',
                gradient_text(
                    arrow_x + 29 + 21 - end_box[0], baseline, end_rank, size, *HISTORY_RANK, font_kind="torus-semibold"
                ),
            )
        )
    parts.append(_trend_lines(values, len(history), best, worst))
    axis_y = 660 if flat else 672
    parts.append(text(317 if flat else 326, axis_y, "首日" if flat else "第 1 天", 20, fill="#ddd9da"))
    if not flat:
        parts.append(text(669, axis_y, f"最低 #{number(worst)}", 21, anchor="middle", fill="#ccc6c8"))
    if len(history) > 1:
        parts.append(text(1045, axis_y, f"第 {len(history)} 天", 20, anchor="end", fill="#ddd9da"))
    return "".join(parts)


def _grade_counter(rank, x, y):
    label, background, ink = {
        "XH": ("SSH", "#c9588e", "#fff3fa"),
        "X": ("SS", "#d5488b", "#ffdc6d"),
        "SH": ("SH", "#06b4c2", "#efffff"),
        "S": ("S", "#06b4c2", "#ffda69"),
        "A": ("A", "#77d20e", "#254312"),
    }[rank]
    return (
        f'<rect aria-label="{label}" x="{x}" y="{y}" width="70" height="34" rx="17" fill="{background}"/>'
        + grade_letters(rank, x + 35, y + 17, 15 if rank == "XH" else 17, ink)
    )


def _statistics(user):
    stats = user.get("statistics") or {}
    grades = stats.get("grade_counts") or {}
    count, seconds = stats.get("play_count"), stats.get("play_time")
    rows = [
        ("游玩次数", metric(count), "pc_change"),
        ("累计命中", metric(stats.get("total_hits")), "hits_change"),
        ("排名总分", metric(stats.get("ranked_score")), "ranked_score_change"),
        ("总分", metric(stats.get("total_score")), "total_score_change"),
        ("游玩时长", _duration(seconds) if seconds is not None else "—", "play_time_change"),
        ("最高连击", metric(stats.get("maximum_combo"), 0, "×"), None),
        ("回放观看", metric(stats.get("replays_watched_by_others")), None),
        ("资料徽章", number(len(user.get("badges") or [])), "badge_count_change"),
    ]
    grid_top, row_height = 777, 114
    parts = [headline(LEFT + 2, 760, "游戏统计", 36)]
    parts.extend(line(LEFT, grid_top + i * row_height, RIGHT) for i in range(3))
    compare = str(user.get("footer") or "").partition("|")[2].strip()
    if compare:
        parts.append(text(RIGHT, 755, compare.replace("数据对比于", "对比"), 20, fill=MUTED, anchor="end"))
    column_width = (RIGHT - LEFT) / 4
    has_changes = any(user.get(delta) for _, _, delta in rows if delta)
    for i, (label, value, delta) in enumerate(rows):
        col = i % 4
        x = LEFT + 2 + col * column_width
        y = grid_top + (i // 4) * row_height + (33 if has_changes else 46)
        available = int(column_width) - (14 if col < 3 else 2)
        parts.extend(
            (
                text(x, y, label, 23, opacity=0.89),
                headline(x, y + 38, value, fit_text(value, available, 34, 19, font_kind="torus-semibold")),
                change(x, y + 62, user.get(delta)),
            )
        )
    parts.append(text(LEFT + 2, 1056, "成绩评级", 23, fill=MUTED))
    for i, (key, rank, delta) in enumerate(
        (
            ("ssh", "XH", "xh_change"),
            ("ss", "X", "x_change"),
            ("sh", "SH", "sh_change"),
            ("s", "S", "s_change"),
            ("a", "A", "a_change"),
        )
    ):
        x = (199, 351, 506, 672, 846)[i]
        parts.extend(
            (
                _grade_counter(rank, x, 1029),
                fitted_text(x + 78, 1054, metric(grades.get(key)), 25, 87),
                change(x + 78, 1075, user.get(delta)),
            )
        )
    return "".join(parts)


def _wrap_label(value, width, size):
    remaining = str(value or "").strip()
    lines = []
    while remaining:
        if text_width(remaining, size) <= width:
            lines.append(remaining)
            break
        prefix = truncate_text(remaining, width, size, suffix="") or remaining[0]
        if remaining[len(prefix) : len(prefix) + 1].isspace():
            fragment = prefix
        else:
            fragment = prefix.rsplit(" ", 1)[0] or prefix
        lines.append(fragment)
        remaining = remaining[len(fragment) :].lstrip()
    return lines


def _bp_row(play, index, top):
    # Reference table uses a fixed baseline across the cover, mod strip and figures.
    # Two title lines and two smaller credit lines fit even when both are long.
    title = str(play.get("title") or "—")
    credit = " · ".join(filter(None, (play.get("artist"), play.get("version"))))
    titles = _wrap_label(title, 286, 18)
    credits = _wrap_label(credit, 286, 14)
    if len(titles) > 2:
        titles = [titles[0], truncate_text(" ".join(titles[1:]), 286, 18)]
    if len(credits) > 2:
        credits = [credits[0], truncate_text(" ".join(credits[1:]), 286, 14)]
    first = top + 36 - (len(titles) * 19 + len(credits) * 15) / 2
    mods, rates = play.get("mods") or [], play.get("speed_changes") or {}
    for size in (14, 12, 10):
        mod_art, wrap, _ = mods_row(mods, rates, 568, top + 41, 193, size)
        if wrap <= 2 * (size + 7):
            if wrap:
                mod_art, _, _ = mods_row(mods, rates, 568, top + 41 - wrap / 2, 193, size)
            break
    else:
        # Keep exceptionally long combinations inside the same record.
        labels = " ".join(f"{mod} {rates[mod]}" if rates.get(mod) else mod for mod in mods)
        lines = _wrap_label(labels, 193, 10)
        mod_art = "".join(
            fitted_text(568, top + 40 + (i - (len(lines) - 1) / 2) * 12, line, 10, 193) for i, line in enumerate(lines)
        )
    parts = [
        line(LEFT, top, RIGHT),
        text(LEFT, top + 42, f"{index + 1:02}", 16, fill=MUTED),
        photo(play.get("cover_data"), 93, top + 14, 71, 44, 6, f"bp-{index}"),
        *(headline(176, first + 15 + i * 19, value, 18) for i, value in enumerate(titles)),
        *(
            text(176, first + len(titles) * 19 + 13 + i * 15, value, 14, opacity=TABLE_DETAIL_OPACITY)
            for i, value in enumerate(credits)
        ),
        star(play.get("stars"), 472, top + 24, 69, 24),
        mod_art,
        grade(play.get("rank"), 773, top + 22, 55),
        headline(898, top + 43, metric(play.get("accuracy"), 2, "%"), 19, anchor="middle"),
        headline(RIGHT, top + 33, metric(play.get("pp"), 2), 21, anchor="end"),
        text(
            RIGHT,
            top + 55,
            str(play.get("ended_at") or "")[:10].replace("-", "."),
            14,
            anchor="end",
            opacity=TABLE_DETAIL_OPACITY,
        ),
    ]
    return "".join(parts), BP_ROW_HEIGHT


def _badge_caption(description, width, size, dense):
    title = str(description or "").strip()
    lines = _wrap_label(title, width, size)
    if not dense and len(lines) > 1:
        # Keep the event year with the event and the placement on its own line.
        award = re.fullmatch(r"(.+\b\d{4})\s+(\d+(?:st|nd|rd|th) Place|Champion|Winning Team)", title, re.IGNORECASE)
        if award:
            return _wrap_label(award[1], width, size) + _wrap_label(award[2], width, size)
    return lines


def _badges(badges, top):
    if not badges:
        return "", top
    dense = len(badges) >= 16
    columns = 4 if dense else 3
    grid_left, grid_right = (39, WIDTH - 30) if dense else (37, WIDTH - 35)
    column_width = (grid_right - grid_left) / columns
    icon_width, label_x = (86, 119) if dense else (144, 180)
    size, leading = (16, 21) if dense else (22, 25)
    date_size, date_step = (14, 25) if dense else (20, 39)
    grid_top = top + 104
    parts = [headline(LEFT + 2, grid_top - 21, f"资料徽章 · {len(badges)} 枚", 36)]
    y = grid_top
    for start in range(0, len(badges), columns):
        if start:
            parts.append(line(grid_left, y, grid_right))
        row = badges[start : start + columns]
        labels_by_badge = [_badge_caption(b.get("description"), column_width - label_x - 8, size, dense) for b in row]
        dates = [str(b.get("awarded_at") or "")[:10].replace("-", ".") for b in row]
        # Keep each award's date with its own caption, even when its neighbour wraps.
        blocks = []
        for labels, date in zip(labels_by_badge, dates):
            height = size * 0.7 + (len(labels) - 1) * leading if labels else 0
            if date:
                height += date_step if labels else date_size * 0.7
            blocks.append(height)
        row_height = max(108 if dense else 160, round(max(blocks)) + (15 if dense else 38))
        if start == 0:
            row_height += 6 if dense else 12
        for column, (badge, labels, date, block) in enumerate(zip(row, labels_by_badge, dates, blocks)):
            x = grid_left + column * column_width
            center = y + row_height / 2
            parts.append(
                image(
                    badge.get("image_data"),
                    x + 12,
                    center - icon_width * 0.29,
                    icon_width,
                    icon_width * 0.58,
                    contain=True,
                )
            )
            first = center - block / 2 + size * 0.7
            parts.extend(text(x + label_x, first + j * leading, label, size) for j, label in enumerate(labels))
            if date:
                parts.append(text(x + label_x, center + block / 2, date, date_size, fill="#efedec"))
        y += row_height
    parts.append(
        f'<rect x="{grid_left}" y="{grid_top}" width="{grid_right - grid_left}" height="{y - grid_top}" rx="12" '
        'fill="none" stroke="white" stroke-opacity=".24"/>'
    )
    for column in range(1, columns):
        x = grid_left + column * column_width
        parts.append(f'<path d="M{x} {grid_top}V{y}" stroke="white" stroke-opacity=".17"/>')
    return "".join(parts), y


def build_info_svg(user: dict) -> tuple[str, int]:
    generated, comparison, _ = str(user.get("footer") or "").partition("|")
    stamp = generated.strip().replace("/", ".").replace("-", ".")
    parts = [
        masthead(
            WIDTH,
            user.get("mode"),
            stamp if comparison else stamp[:10],
            inset=LEFT,
        ),
        _identity(user),
        _trend(user),
        _statistics(user),
        headline(LEFT + 2, 1145, "最佳成绩", 39),
    ]
    parts.append(line(LEFT, 1167, RIGHT))
    top = 1217
    for x, label in (
        (LEFT, "#"),
        (176, "谱面 / 难度"),
        (472, "星级"),
        (568, "模组"),
        (773, "评级"),
        (857, "准确率"),
        (999, "表现分"),
    ):
        parts.append(text(x, top - 15, label, 15, opacity=TABLE_DETAIL_OPACITY))
    plays = (user.get("best_plays") or [])[:10]
    for i, play in enumerate(plays):
        row, height = _bp_row(play, i, top)
        parts.append(row)
        top += height
    if not plays:
        parts.append(text(LEFT, top + 32, "暂无最佳成绩", 19, fill=MUTED))
        top += 59
    badges, top = _badges(user.get("badges") or [], top)
    parts.append(badges)
    height = top + 36
    cover = user.get("background_data")
    return frame(WIDTH, height, "".join(parts), profile=True, has_cover=bool(cover)), height


@lru_cache(maxsize=8)
def _profile_cover(uri, height):
    """Keep a wide profile banner recognisable and carry its colours down the portrait."""
    with Image.open(BytesIO(base64.b64decode(uri.split(",", 1)[1]))) as original:
        source = original.convert("RGB")
    source = trim_horizontal_bars(source)
    # Chromatic covers (such as the cyan preset) tint the whole canvas.
    # Pale covers still need a dark reading surface below the banner.
    average = source.resize((1, 1), Image.Resampling.BOX).getpixel((0, 0))
    _, saturation, _ = colorsys.rgb_to_hsv(*(c / 255 for c in average))
    chroma = max(0, min(1, (saturation - 0.17) / 0.13))
    # Saturated regions describe the cover hue better than pale highlights.
    swatch = source.resize((16, 16), Image.Resampling.BOX)
    pixels = sorted(
        (swatch.getpixel((x, y)) for y in range(16) for x in range(16)), key=lambda c: max(c) - min(c), reverse=True
    )[:48]
    accent = [sum(pixel[i] for pixel in pixels) / (255 * len(pixels)) for i in range(3)]
    hue = colorsys.rgb_to_hsv(*accent)[0]
    # Light from the banner extends further down the artwork side than under
    # the name. Build the wash at thumbnail scale, retaining source texture.
    ambient = Image.new("RGB", (64, max(2, round(height * 64 / WIDTH))))
    texture = ImageOps.autocontrast(ImageOps.fit(source.convert("L"), ambient.size))
    colour = colorsys.hsv_to_rgb(hue, 0.92, 1.0)
    pixels = []
    for row in range(ambient.height):
        y = row * height / (ambient.height - 1)
        upper = max(0, 1 - y / 1200)
        depth = row / (ambient.height - 1)
        # Let the sharp banner supply the highlights until it starts to fade.
        spill = min(1, max(0, (y - 270) / 350))
        for col in range(ambient.width):
            right = col / (ambient.width - 1)
            relief = texture.getpixel((col, row)) / 255 - 0.5
            neutral_light = 2 - 2 * depth + 5 * upper + 82 * right**1.5 * upper**3 + 4 * relief
            value = 50 - 8 * depth + 13 * upper + 200 * right * upper**2 * spill + 10 * relief
            pixels.append(
                tuple(
                    round((1 - chroma) * (neutral + neutral_light) + chroma * value * c)
                    for neutral, c in zip((40, 32, 36), colour)
                )
            )
    ambient.putdata(pixels)
    canvas = ambient.resize((WIDTH, height), Image.Resampling.BILINEAR)
    panoramic = source.width / source.height > 4.5
    banner_height = 346 if panoramic else 620
    if panoramic:
        # Keep a wide banner's original composition. Centre ordinary photos in
        # the upper-right region; preserve logos on very wide profile banners.
        art_width = round(WIDTH * 0.86)
        art_height = min(banner_height, max(1, round(art_width * source.height / source.width)))
        art = ImageOps.fit(source, (art_width, art_height), centering=(0.5, 0.43))
        offset = round(WIDTH * 0.39)
        vertical_pad = max(0, 158 - art_height // 2)
        # Extend the edge texture so that a panoramic cover still has detail
        # above and below its subject, without repeating the central lettering.
        fringe = max(1, art_height // 6)
        strip = Image.new("RGB", (art_width, banner_height))
        middle = vertical_pad + art_height // 2
        upper_edge = art.crop((0, 0, art_width, fringe)).resize((36, 1), Image.Resampling.BOX)
        lower_edge = art.crop((0, art_height - fringe, art_width, art_height)).resize((36, 1), Image.Resampling.BOX)
        strip.paste(upper_edge.resize((art_width, middle), Image.Resampling.BILINEAR))
        strip.paste(lower_edge.resize((art_width, banner_height - middle), Image.Resampling.BILINEAR), (0, middle))
        feather = Image.new("L", (1, art_height))
        feather.putdata([round(255 * min(1, (i + 1) / fringe, (art_height - i) / fringe)) for i in range(art_height)])
        strip.paste(art, (0, vertical_pad), feather.resize(art.size))
        if chroma < 1:
            warm = ImageOps.colorize(strip.convert("L"), "#30252a", "#ffebe8")
            strip = Image.blend(strip, warm, 0.22 * (1 - chroma))
        header = Image.new("RGB", (WIDTH, banner_height))
        margin = ImageOps.mirror(strip.crop((0, 0, max(1, art_width // 10), banner_height)))
        header.paste(margin.resize((offset, banner_height)).filter(ImageFilter.GaussianBlur(9)), (0, 0))
        header.paste(strip, (offset, 0))
    else:
        header = ImageOps.fit(source, (WIDTH, banner_height), centering=(0.5 - 0.30 * chroma, 0.42))
        if chroma:
            # Carry the cover's own accent beneath the name and rank. Leave
            # the far side of the banner clear for the source highlights.
            header = ImageEnhance.Color(header).enhance(1 + chroma)
            tint = tuple(round(255 * c) for c in colorsys.hsv_to_rgb(hue, 0.94, 0.98))
            tinted = ImageChops.multiply(header, Image.new("RGB", header.size, tint))
            tint_mask = Image.new("L", (WIDTH, 1))
            tint_mask.putdata([round(220 * chroma * min(1, max(0, (0.92 - x / WIDTH) / 0.48))) for x in range(WIDTH)])
            header.paste(tinted, (0, 0), tint_mask.resize(header.size))
    side = Image.new("L", (WIDTH, 1))
    side.putdata([round(255 * min(1, max(0, (x / WIDTH - 0.19) / 0.35))) for x in range(WIDTH)])
    if not panoramic:
        left = 70 - 33 * chroma
        side.putdata(
            [round(left + (255 - left) * min(1, x / ((WIDTH - 1) * (1 - 0.18 * chroma)))) for x in range(WIDTH)]
        )
    fall = Image.new("L", (1, banner_height))
    fade_height = 125 if panoramic else 420
    fall.putdata([round(255 * min(1, max(0, (banner_height - 1 - y) / fade_height))) for y in range(banner_height)])
    across = side.resize(header.size)
    if panoramic:
        across = across.transform(header.size, Image.Transform.AFFINE, (1, -0.38, 0, 0, 1, 0))
    fade = ImageChops.multiply(across, fall.resize(header.size))
    canvas.paste(header, (0, 0), fade)
    result = BytesIO()
    canvas.save(result, "JPEG", quality=88)
    return "data:image/jpeg;base64," + base64.b64encode(result.getvalue()).decode()


async def render_info_svg(user: dict):
    svg, height = build_info_svg(user)
    cover = user.get("background_data")
    background = await asyncio.to_thread(_profile_cover, cover, height) if cover else None
    return await render_svg_jpeg_async(svg, width=WIDTH, height=height, background_data_uri=background)
