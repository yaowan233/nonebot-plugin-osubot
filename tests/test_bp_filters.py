from datetime import datetime, timedelta
from types import SimpleNamespace


def make_score(**overrides):
    values = {
        "pp": 321.5,
        "accuracy": 98.75,
        "total_score": 1_234_567,
        "max_combo": 876,
        "rank": "S",
        "score_version": "lazer",
        "ended_at": datetime.now() - timedelta(days=2),
        "mods": [SimpleNamespace(acronym="HD"), SimpleNamespace(acronym="HR")],
        "statistics": SimpleNamespace(miss=0, great=1000),
        "beatmap": SimpleNamespace(
            id=123,
            set_id=456,
            title="Freedom Dive",
            artist="xi",
            version="FOUR DIMENSIONS",
            creator="Nakagawa-Kanon",
            total_length=222,
            bpm=222.22,
            cs=4,
            od=9.5,
            ar=9.8,
            hp=6.5,
            stars=7.25,
        ),
        "beatmapset": None,
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def test_numeric_aliases_ranges_and_zero_values():
    from nonebot_plugin_osubot.draw.utils import matches_condition_with_regex

    score = make_score()

    assert matches_condition_with_regex(score, "star", "=", "7..8")
    assert matches_condition_with_regex(score, "星数", ">=", "7")
    assert matches_condition_with_regex(score, "hp", "=", "6.5")
    assert matches_condition_with_regex(score, "acc", ">=", "98%")
    assert matches_condition_with_regex(score, "失误", "=", "0")
    assert matches_condition_with_regex(score, "mapid", "=", "123")


def test_tag_filters_match_tokens_regex_and_missing_tags():
    from nonebot_plugin_osubot.draw.utils import matches_condition_with_regex
    from nonebot_plugin_osubot.matcher.utils import parse_bp_filter_text

    score = make_score()
    score.beatmap.tags = "Anime Genshin Impact japanese"
    assert matches_condition_with_regex(score, "tag", "=", "ANIME")
    assert not matches_condition_with_regex(score, "tag", "=", "ani")
    assert matches_condition_with_regex(score, "tags", "~", "genshin impact|原神")
    assert matches_condition_with_regex(score, "标签", "!=", "english")
    assert not matches_condition_with_regex(score, "标签", "!=", "anime")
    assert not matches_condition_with_regex(make_score(), "tag", "!=", "anime")
    score.beatmap.tags = ""
    assert matches_condition_with_regex(score, "tag", "!=", "anime")
    conditions, remaining = parse_bp_filter_text('tag=anime tags~"genshin impact" 标签!=english pp>300')
    assert remaining == ""
    assert conditions == [
        ("tag", "=", "anime"),
        ("tags", "~", "genshin impact"),
        ("标签", "!=", "english"),
        ("pp", ">", "300"),
    ]


def test_text_keyword_client_date_and_fc_filters():
    from nonebot_plugin_osubot.draw.utils import matches_condition_with_regex

    score = make_score()

    assert matches_condition_with_regex(score, "关键词", "=", "freedom")
    assert matches_condition_with_regex(score, "谱师", "~", "kanon$")
    assert matches_condition_with_regex(score, "客户端", "=", "lazer")
    assert matches_condition_with_regex(score, "日期", ">=", (datetime.now() - timedelta(days=3)).date().isoformat())
    assert matches_condition_with_regex(score, "天数", "<=", "3")
    assert matches_condition_with_regex(score, "fc", "=", "是")


def test_mod_filters_support_exact_contains_excludes_and_nomod():
    from nonebot_plugin_osubot.draw.utils import matches_condition_with_regex

    score = make_score()
    nomod = make_score(mods=[SimpleNamespace(acronym="CL")])
    nightcore = make_score(mods=[SimpleNamespace(acronym="NC"), SimpleNamespace(acronym="DT")])

    assert matches_condition_with_regex(score, "mods", "=", "HDHR")
    assert matches_condition_with_regex(score, "mods", "~=", "HD")
    assert matches_condition_with_regex(score, "mods", "!=", "DT")
    assert matches_condition_with_regex(nomod, "mods", "=", "NM")
    assert matches_condition_with_regex(nightcore, "mods", "=", "NC")


def test_multiple_conditions_are_combined_with_and():
    from nonebot_plugin_osubot.draw.utils import filter_scores_with_regex

    matching = make_score()
    low_pp = make_score(pp=100)

    selected = filter_scores_with_regex(
        [matching, low_pp],
        [("pp", ">=", "300"), ("title", "~", "freedom"), ("mods", "!=", "DT")],
    )

    assert selected == [matching]


def test_compact_filters_are_extracted_without_consuming_username():
    from nonebot_plugin_osubot.matcher.utils import extract_bp_shorthands

    conditions = []
    remaining = extract_bp_shorthands("peppy 300pp+ 98a+ 5-7* 7d fc -DT =HDHR", conditions)

    assert remaining.split() == ["peppy"]
    assert conditions == [
        ("stars", "=", "5..7"),
        ("pp", ">=", "300"),
        ("accuracy", ">=", "98"),
        ("days", "<=", "7"),
        ("fc", "=", "true"),
        ("mods", "!=", "DT"),
        ("mods", "==", "HDHR"),
    ]


def test_agent_filter_text_uses_the_same_parser_as_commands():
    from nonebot_plugin_osubot.matcher.utils import parse_bp_filter_text

    conditions, remaining = parse_bp_filter_text('300pp+ 98a+ t~"Freedom Dive" mp~kanon -DT')

    assert remaining == ""
    assert conditions == [
        ("pp", ">=", "300"),
        ("accuracy", ">=", "98"),
        ("mods", "!=", "DT"),
        ("t", "~", "Freedom Dive"),
        ("mp", "~", "kanon"),
    ]


def test_agent_firsts_recent_day_filter_uses_24_hours():
    from nonebot_plugin_osubot.matcher.utils import parse_bp_filter_text

    conditions, remaining = parse_bp_filter_text("24h")

    assert remaining == ""
    assert conditions == [("hours", "<=", "24")]


def test_agent_filter_text_reports_unparsed_content():
    from nonebot_plugin_osubot.matcher.utils import parse_bp_filter_text

    conditions, remaining = parse_bp_filter_text("p>=300 这段看不懂")

    assert conditions == [("p", ">=", "300")]
    assert remaining == "这段看不懂"


def test_short_aliases_units_dates_and_custom_speed():
    from nonebot_plugin_osubot.draw.utils import matches_condition_with_regex

    score = make_score(mods=[SimpleNamespace(acronym="DT", settings={"speed_change": 1.2})])

    assert matches_condition_with_regex(score, "p", ">", "300")
    assert matches_condition_with_regex(score, "len", "=", "3m..4m")
    assert matches_condition_with_regex(score, "cb", ">", "800x")
    assert matches_condition_with_regex(score, "cl", "=", "l")
    assert matches_condition_with_regex(score, "after", "=", (datetime.now() - timedelta(days=3)).date().isoformat())
    assert matches_condition_with_regex(score, "speed", "=", "1.2")


def test_yumu_rank_aliases_and_choices_are_combined_before_other_fields():
    from nonebot_plugin_osubot.draw.utils import filter_scores_with_regex
    from nonebot_plugin_osubot.matcher.utils import parse_bp_filter_text

    scores = [make_score(rank=r) for r in ("B", "A", "S", "X", "XH")]
    scores.append(make_score(rank="S", pp=100))

    def ranks(text):
        conditions, rest = parse_bp_filter_text(text)
        assert rest == ""
        return [score.rank for score in filter_scores_with_regex(scores, conditions)]

    assert ranks("rank>=A pp>=300") == ["A", "S", "X", "XH"]
    assert ranks("k=A rank=S pp>=300") == ["A", "S"]
    assert ranks("rank=SS k=SSH") == ["X", "XH"]
    assert ranks("bid=123 b=321 pp>=300 pp>=400") == []
    assert ranks("bid=123 b=321 k=A") == ["A"]
    assert ranks("rank!=B rank!=A pp>=300") == ["S", "X", "XH"]


def test_yumu_text_mod_and_numeric_expressions():
    from nonebot_plugin_osubot.draw.utils import filter_scores_with_regex
    from nonebot_plugin_osubot.matcher.utils import parse_bp_filter_text

    score = make_score()
    score.beatmap.count_spinners = 2

    def matches(text):
        query, rest = parse_bp_filter_text(text)
        assert not rest, text
        assert query, text
        return bool(filter_scores_with_regex([score], query))

    assert matches("r≥7 s=456 a=xi c=kanon m=HD k=S diff=FOUR v=lazer sp=2")
    assert matches('title=freedom title!="other" t=="freedom dive"')
    assert not matches("title==freedom")
    assert not matches("title<>freedom")
    assert matches("mod=HD")
    assert not matches("mod==HD")
    assert not matches("=HD")
    assert matches("mod==HRHD")
    assert matches("m≠DT m>HD")
    assert matches("acc>=0.98 acc≤9900 pp=322")
    assert not matches("acc>=0.99")
    assert matches("length>3:30 len<4分00秒")
    assert matches("pp＞＝322 ar≠7")
    assert matches('title~"^Freedom" a~=xi')
    assert matches('t=="Freedom Dive" 98a+ 300pp+ 5-8*')
    assert matches("kw=freedom")
    assert not matches("pp=300")


def test_field_operators_and_quoted_values_survive_compact_syntax():
    from nonebot_plugin_osubot.matcher.utils import parse_bp_filter_text

    query, rest = parse_bp_filter_text('peppy title=="Title fc ≥ 7d" m =HD r ≥ 6 -DT')
    assert rest == "peppy"
    assert query == [
        ("mods", "!=", "DT"),
        ("title", "==", "Title fc ≥ 7d"),
        ("m", "=", "HD"),
        ("r", ">=", "6"),
    ]


def test_decimal_accuracy_and_stars_use_precision_of_the_filter():
    from nonebot_plugin_osubot.matcher.utils import parse_bp_filter_text
    from nonebot_plugin_osubot.draw.utils import filter_scores_with_regex

    score = make_score()
    for expression in ["sr=7", "sr=7.2", "acc=98", "acc=0.98", "acc=9800", "acc=98.7", "sr==7.25"]:
        query, _ = parse_bp_filter_text(expression)
        assert filter_scores_with_regex([score], query) == [score], expression
    for expression in ["sr==7", "sr=7.3", "acc==98", "acc=98.8", "pp=321"]:
        query, _ = parse_bp_filter_text(expression)
        assert filter_scores_with_regex([score], query) == [], expression
