"""Score filtering shared by commands, list rendering and agent tools."""

import datetime
from decimal import Decimal
import re
from difflib import SequenceMatcher
from math import floor, isclose, isfinite
import operator as op

from .api import plugin_config
from .schema.beatmapsets import GENRE_NAMES, LANGUAGE_NAMES
from .mods import matches_mods
from .utils import mods2list


RANKS = ("F", "D", "C", "B", "A", "S", "SH", "X", "XH")


def _rank(value):
    name = value.upper()
    return {"SS": "X", "SSH": "XH"}.get(name, name)


_ALIASES = {
    "pp": "p performance 表现分",
    "id": "mapid beatmapid bid b 编号 谱面编号",
    "set_id": "sid setid set s beatmapsetid 谱面集编号",
    "score_id": "eid scoreid 成绩编号",
    "title": "t song name 标题 曲名 歌曲 歌名",
    "artist": "a art fa singer 曲师 艺术家",
    "creator": "mapper mp c map charter 谱师 谱",
    "host": "h 作者 主 主谱师",
    "guest": "gd gder gu guestdiff 客串 客串谱师 客",
    "source": "src from f o se 来源",
    "aliases": "alias 别名 外号 昵称",
    "any": "anything y 任意字段 任意文字 任何字段",
    "genre": "g 曲风 风格 流派",
    "language": "languages la lang 语言 语种",
    "has_replay": "replay rep j journal 回放 录像",
    "rate": "q pm 彩率 彩比 黄彩比 彩黄比",
    "missed_fruit": "mf missedfruit missedfruits missfruit 漏大果",
    "missed_drop": "md misseddrop missdrop 漏中果",
    "missed_droplet": "ml misseddroplet missdroplet 漏小果",
    "count_circles": "circle circles hitcircles ci cr rc click rice 圆圈 米",
    "count_sliders": "slider sliders sl ln longnote 滑条 长条 长键",
    "total": "n notes note all ttl objects hitobjects 总数 物件数 音符数",
    "convert": "cv 转谱",
    "status": "category type z 分类 状态 类型",
    "tags": "tag ta tg w 标签",
    "difficulty_name": "diff difficulty difficulties d ver 难度名 难度",
    "total_length": "len length time drain l 时长 长度 时间",
    "accuracy": "acc ac 准确率 精度 精确度",
    "stars": "star sr rating r 星 星数",
    "max_combo": "cb combo 连击",
    "cs": "keys key 键位 键",
    "bpm": "bm 曲速 速度",
    "total_score": "score scores sc ss e 分数",
    "rank": "k ranking ranks 评级 评价",
    "miss": "misses nmiss x 0 失误 红 漏击",
    "great": "n300 300 gr 良 黄",
    "ok": "n100 100 150 可 蓝",
    "meh": "n50 50 me 灰",
    "perfect": "ngeki geki 320 305 pf 彩 完美",
    "good": "nkatu katu 200 gd 绿",
    "date": "日期 at created created_at 成绩时间",
    "days": "天数",
    "client": "cl v version 客户端 版本",
    "keyword": "kw 关键词 搜索",
    "mods": "mod m ms 模组",
    "count_spinners": "sp spinner spinners 转盘",
}
map_dict = {name: field for field, aliases in _ALIASES.items() for name in aliases.split()}
FILTER_KEYS = set(map_dict) | _ALIASES.keys() | {"ar", "od", "hp", "speed", "hours", "after", "before"}
_COMPARE = {">": op.gt, "<": op.lt, ">=": op.ge, "<=": op.le, "=": op.eq, "==": op.eq, "!=": op.ne}


def field_name(key: str, value: str) -> str:
    key = key.lower()
    if key == "l" and value and value[0].isalpha():
        return "language"
    return map_dict.get(key, key)


_COUNTS = {"great", "good", "ok", "meh", "miss", "perfect", "missed_fruit", "missed_drop", "missed_droplet"}
_OBJECTS = ("count_circles", "count_sliders", "count_spinners")


def _total(beatmap):
    counts = [getattr(beatmap, key, None) for key in _OBJECTS]
    return sum(counts) if None not in counts else None


def _count_and_limit(score, key):
    beatmap = getattr(score, "beatmap", None)
    if key == "max_combo":
        return score.max_combo, getattr(beatmap, "max_combo", None)
    if key in _OBJECTS:
        return getattr(beatmap, key, None), _total(beatmap)
    stats = score.statistics
    maximum = getattr(score, "maximum_statistics", None) or {}
    mode = getattr(score, "ruleset_id", 0) % 4
    if key.startswith("missed_"):
        if mode != 2:
            return None, None
        drops = getattr(stats, "large_tick_miss", None) or 0
        if key == "missed_fruit":
            miss = stats.miss or 0
            if score.score_version == "stable":
                miss = max(0, miss - drops)
            return miss, maximum.get("great")
        if key == "missed_drop":
            return drops, maximum.get("large_tick_hit")
        return stats.small_tick_miss, maximum.get("small_tick_hit")
    if mode == 2 and key in {"ok", "meh"}:
        tick = "large_tick_hit" if key == "ok" else "small_tick_hit"
        return getattr(stats, tick, None), maximum.get(tick)
    return getattr(stats, key, None), maximum.get(key) or maximum.get("great") or maximum.get("perfect")


def _match_any(values, operator, value):
    present = [str(item) for item in values if item is not None and item != ""]
    if operator == "!=":
        return bool(present) and all(_compare_text(item, operator, value) for item in present)
    return any(_compare_text(item, operator, value) for item in present)


def _map_text(beatmap, beatmapset, key):
    def field(name):
        return getattr(beatmap, name, None) or getattr(beatmapset, name, None)

    aliases = [*(field("aliases") or []), *plugin_config.osu_beatmap_aliases.get(field("set_id"), [])]
    if key == "aliases":
        return aliases
    titles = [field("title"), field("title_unicode"), *aliases]
    artists = [field("artist"), field("artist_unicode")]
    if key == "title":
        return titles
    if key == "artist":
        return artists
    if key == "source":
        return [field("source")]
    return [*titles, *artists, field("source"), field("tags"), field("version"), field("creator")]


def _match_mapper(beatmap, key, operator, value):
    host_id = getattr(beatmap, "host_id", None)
    host_name = getattr(beatmap, "creator", None)
    owners = getattr(beatmap, "owners", None) or []
    if key == "guest":
        owners = [owner for owner in owners if owner.id != host_id and owner.username != host_name]
    if key == "host" or (key == "creator" and not owners):
        values = [host_id if value.isdigit() else host_name]
    else:
        values = [owner.id if value.isdigit() else owner.username for owner in owners]
    if value.isdigit() and operator in {"=", "!="}:
        matched = int(value) in values
        return bool(values) and (matched if operator == "=" else not matched)
    return _match_any(values, operator, value)


_GENRES = {
    1: "unspecified",
    2: "video game",
    3: "anime",
    4: "rock",
    5: "pop",
    6: "other",
    7: "novelty",
    9: "hip hop",
    10: "electronic",
    11: "metal",
    12: "classical",
    13: "folk",
    14: "jazz",
}
_LANGUAGES = {
    1: "unspecified",
    2: "english",
    3: "japanese",
    4: "chinese",
    5: "instrumental",
    6: "korean",
    7: "french",
    8: "german",
    9: "swedish",
    10: "spanish",
    11: "italian",
    12: "russian",
    13: "polish",
    14: "other",
}


def matches_condition_with_regex(score, key, operator, value):
    """Evaluate one search expression against a unified score."""
    key = field_name(key, value)
    value = value.strip().strip("\"'")
    beatmap = getattr(score, "beatmap", None)
    beatmapset = getattr(score, "beatmapset", None)
    statistics = getattr(score, "statistics", None)

    if key in {"language", "genre"}:
        field = key + "_id"
        index = getattr(beatmap, field, None)
        if index is None:
            index = getattr(beatmapset, field, None)
        english, chinese = (_LANGUAGES, LANGUAGE_NAMES) if key == "language" else (_GENRES, GENRE_NAMES)
        if value.isdigit() and operator in _COMPARE:
            return index is not None and _COMPARE[operator](index, int(value))
        return _match_any([english.get(index), chinese.get(index)], operator, value.replace("_", " "))
    if key in {"artist", "title", "source", "aliases", "any"}:
        return _match_any(_map_text(beatmap, beatmapset, key), operator, value)
    if key in {"creator", "guest", "host"}:
        return _match_mapper(beatmap, key, operator, value)
    if key == "rank" and operator not in {"~", "~="}:
        actual, expected = _rank(score.rank), _rank(value)
        if actual not in RANKS or expected not in RANKS:
            return False
        return _COMPARE[operator](RANKS.index(actual), RANKS.index(expected))
    if key == "mods":
        actual = [mod.acronym for mod in score.mods or []]
        expected = value.upper().replace("+", "")
        return matches_mods(actual, operator, ["NM"] if expected == "NOMOD" else mods2list(expected))
    if key == "tags":
        tags = getattr(beatmap, "tags", None)
        if tags is None:
            tags = getattr(beatmapset, "tags", None)
        if tags is None:
            return False
        if operator in {"=", "==", "!="}:
            matched = value.casefold() in tags.casefold().split()
            return not matched if operator == "!=" else matched
        return _compare_text(tags, operator, value)
    if key == "keyword":
        text = " ".join(str(getattr(beatmap, name, "") or "") for name in ("title", "artist", "version", "creator"))
        return _compare_text(text, "~" if operator == "=" else operator, value)
    limit = None
    if key == "rate":
        if getattr(score, "ruleset_id", 0) % 4 != 3:
            return False
        perfect, great = statistics.perfect or 0, statistics.great or 0
        if not (perfect or great):
            return False
        attr = min(100, perfect / great) if great else 100
    elif key == "total":
        attr = _total(beatmap)
    elif key in _COUNTS or key in _OBJECTS or key == "max_combo":
        attr, limit = _count_and_limit(score, key)
    elif key == "client":
        clients = {"l": "lazer", "lz": "lazer", "lzr": "lazer", "s": "stable", "st": "stable", "stb": "stable"}
        value = clients.get(value.lower(), value)
        attr = getattr(score, "score_version", None)
    elif key == "difficulty_name":
        attr = getattr(beatmap, "version", None)
    elif key in {"date", "after", "since", "之后", "before", "until", "之前"}:
        if key != "date" and operator == "=":
            operator = ">=" if key in {"after", "since", "之后"} else "<="
        ended_at = getattr(score, "ended_at", None)
        return bool(ended_at) and _compare_text(ended_at.date().isoformat(), operator, value)
    elif key in {"days", "hours"}:
        ended_at = getattr(score, "ended_at", None)
        if not ended_at:
            return False
        seconds = (datetime.datetime.now(ended_at.tzinfo) - ended_at).total_seconds()
        attr = seconds / (86400 if key == "days" else 3600)
    elif key == "fc":
        miss = getattr(statistics, "miss", None)
        attr = miss == 0 if miss is not None else None
    elif key == "speed":
        attr = 1.0
        for mod in getattr(score, "mods", None) or []:
            if mod.acronym not in {"DT", "NC", "HT", "DC"}:
                continue
            default = 0.75 if mod.acronym in {"HT", "DC"} else 1.5
            try:
                attr = float((getattr(mod, "settings", None) or {}).get("speed_change", default))
            except (TypeError, ValueError):
                attr = default
            break
    else:
        attr = next(
            (
                candidate
                for owner in (score, beatmap, beatmapset, statistics)
                if (candidate := getattr(owner, key, None)) is not None
            ),
            None,
        )
    if isinstance(attr, bool):
        expected = value.lower() in {"1", "true", "yes", "y", "是", "真", "fc"}
        return attr == expected if operator in {"=", "=="} else attr != expected if operator == "!=" else False
    if isinstance(attr, str):
        return _compare_text(attr, operator, value)
    if not isinstance(attr, (int, float)) or operator not in _COMPARE:
        return False
    if key == "pp" and isfinite(attr):
        attr = floor(attr + 0.5)
    try:
        if operator in {"=", "=="}:
            bounds = value.split("..", 1)
            if len(bounds) == 1 and (interval := re.fullmatch(r"(-?[\d.]+)-(-?[\d.]+)", value)):
                bounds = interval.groups()
            if len(bounds) == 2:
                low, high = sorted(_parse_number(item, key) for item in bounds)
                return low <= attr <= high
        number = _parse_number(value, key)
    except (ValueError, OverflowError):
        return False
    if not isfinite(number) or not isfinite(attr):
        return False
    if key in _COUNTS or key in _OBJECTS or key == "max_combo":
        if value.endswith("%") or (0 < number < 1 and operator != "=="):
            if not limit:
                return False
            attr /= limit
            if value.endswith("%"):
                number /= 100
    if key in {"stars", "bpm", "ar", "od", "cs", "hp", "accuracy", "rate"} and operator in {"=", "==", "!="}:
        # Yumu truncates decimal fields at the requested precision. == uses one extra place.
        precision = max(0, -Decimal(str(number)).normalize().as_tuple().exponent)
        step = Decimal(1).scaleb(-min(precision + (operator == "=="), 6))
        start = Decimal(str(number))
        actual = Decimal(str(attr)) + Decimal("0.00000001")
        matched = start <= actual < start + step
        return not matched if operator == "!=" else matched
    if isclose(attr, number, abs_tol=1e-8, rel_tol=0):
        return operator in {"==", "=", ">=", "<="}
    return _COMPARE[operator](attr, number)


_DURATION = re.compile(r"(\d+(?:\.\d+)?)(小时|时|分钟|分|秒|h|m|s)")


def _parse_number(value: str, key: str) -> float:
    value = value.strip().lower().replace(",", "").removesuffix("x").removesuffix("★").removesuffix("*")
    if key == "total_length":
        if re.fullmatch(r"\d+(?::\d{1,2}){1,2}", value):
            seconds = 0
            for part in value.split(":"):
                seconds = seconds * 60 + int(part)
            return seconds
        if value and not _DURATION.sub("", value):
            return sum(
                float(n) * (3600 if unit in {"小时", "时", "h"} else 60 if unit in {"分钟", "分", "m"} else 1)
                for n, unit in _DURATION.findall(value)
            )
    if key == "accuracy" and not value.endswith("%"):
        acc = float(value)
        if 0 < acc <= 1:
            return round(acc * 100, 8)
        if 100 < acc <= 10000:
            return round(acc / 100, 8)
    value = value.removesuffix("%")
    multipliers = {"k": 1_000, "w": 10_000, "m": 1_000_000}
    if value[-1:] in multipliers:
        return float(value[:-1]) * multipliers[value[-1]]
    return float(value)


def _compare_text(attr: str, operator: str, value: str) -> bool:
    folded_attr = attr.casefold()
    folded_value = value.casefold()
    if operator == "=":
        return folded_value in folded_attr
    if operator == "!=":
        return folded_value not in folded_attr
    if operator == "~":
        try:
            return re.search(value, attr, re.IGNORECASE) is not None
        except re.error:
            return folded_value in folded_attr
    if operator == "~=":
        return SequenceMatcher(None, folded_attr, folded_value).ratio() >= 0.5
    return _COMPARE[operator](folded_attr, folded_value)


def filter_scores_with_regex(scores_with_index, conditions):
    """Union alternate values of the same field, intersect independent constraints."""
    choices = {}
    for key, operator, value in conditions:
        field = field_name(key, value)
        if operator in {"=", "==", "~", "~="} and field not in {"before", "after", "since", "until", "之前", "之后"}:
            choices.setdefault((field, operator), []).append(value)
        else:
            scores_with_index = [
                score for score in scores_with_index if matches_condition_with_regex(score, key, operator, value)
            ]
    for (key, operator), values in choices.items():
        scores_with_index = [
            score
            for score in scores_with_index
            if any(matches_condition_with_regex(score, key, operator, value) for value in values)
        ]
    return scores_with_index
