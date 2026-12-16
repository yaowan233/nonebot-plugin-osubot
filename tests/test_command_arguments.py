"""Command dispatch with simulated players and mock bot transport."""

from importlib import import_module
from types import SimpleNamespace
from unittest.mock import AsyncMock

import nonebot
import pytest
from nonebot.adapters.onebot.v11 import Adapter, Bot, Message
from nonebot.message import handle_event

from fake import fake_group_message_event_v11


@pytest.fixture
def dispatch(after_nonebot_init, monkeypatch):
    from nonebot_plugin_osubot.matcher import utils

    async def binding(server, qq, **kwargs):
        return SimpleNamespace(osu_id=22 if qq == "54321000" else 11, osu_mode=0, osu_name="bound")

    monkeypatch.setattr(utils, "find_binding", binding)
    monkeypatch.setattr(utils, "get_uid_by_name", AsyncMock(return_value=33))
    monkeypatch.setattr(Bot, "call_api", AsyncMock(return_value={"message_id": 1}))

    async def send(text, method=None, result=b"image"):
        if method is None:
            await handle_event(
                Bot(nonebot.get_adapter(Adapter), "1"), fake_group_message_event_v11(message=Message(text))
            )
            return Bot.call_api
        module, func = method.split(".")
        target = import_module(f"nonebot_plugin_osubot.matcher.{module}")
        output = AsyncMock(return_value=result)
        monkeypatch.setattr(target, func, output)
        event = fake_group_message_event_v11(message=Message(text))
        await handle_event(Bot(nonebot.get_adapter(Adapter), "1"), event)
        return output

    return send


@pytest.mark.parametrize(
    ("text", "uid", "days"),
    [
        ("/i uid=2", 2, 1),
        ("/info qq=54321000 #7", 22, 7),
        ("/i peppy 7", 33, 7),
        ("/i https://osu.ppy.sh/users/888", 888, 1),
    ],
)
async def test_explicit_player_and_history_days(dispatch, text, uid, days):
    output = await dispatch(text, "info.draw_info")
    output.assert_awaited_once_with(uid, "osu", days, "osu")


@pytest.mark.parametrize(
    ("text", "uid", "mode", "filters"),
    [
        ("/bs uid=2 rank=A#2", 2, "osu", [("rank", "=", "A")]),
        ("/bs qq=54321000 mf>0 #2", 22, "fruits", [("mf", ">", "0")]),
        ("/bs rate>1 #2", 11, "mania", [("rate", ">", "1")]),
        ("/bs acc>=98,pp>200 #2", 11, "osu", [("acc", ">=", "98"), ("pp", ">", "200")]),
    ],
)
async def test_filter_preserves_player_mode_and_count(dispatch, text, uid, mode, filters):
    output = await dispatch(text, "bp.draw_bp")
    assert output.await_args.args[1:9] == (uid, True, mode, [], 1, 2, 0, filters)


async def test_hash_is_an_index_for_first_place(dispatch):
    output = await dispatch("/first #2", "bp.draw_bp")
    assert output.await_args.args[5:7] == (2, 2)


async def test_invalid_server_does_not_fall_back(dispatch):
    output = await dispatch("/i &notaserver", "info.draw_info")
    output.assert_not_awaited()


async def test_map_positional_accuracy_combo_and_misses(dispatch):
    output = await dispatch("/m 123 98 500 2 +HD", "map.draw_map_info")
    assert output.await_args.args == ("123", ["HD"])
    scenario = output.await_args.kwargs["scenario"]
    assert (scenario.accuracy, scenario.combo, scenario.misses) == (98, 500, 2)


@pytest.mark.parametrize(
    ("text", "target"), [("/map b123", "123"), ("/m s987", "456"), ("/m https://osu.ppy.sh/b/123 +HD", "123")]
)
async def test_map_targets(dispatch, monkeypatch, text, target):
    from nonebot_plugin_osubot import api

    maps = [SimpleNamespace(id=123, difficulty_rating=3), SimpleNamespace(id=456, difficulty_rating=6)]
    monkeypatch.setattr(api, "get_beatmapsets_info", AsyncMock(return_value=SimpleNamespace(beatmaps=maps)))
    output = await dispatch(text, "map.draw_map_info")
    assert output.await_args.args == (target, ["HD"] if "+HD" in text else [])


async def test_explicit_invalid_target_never_reuses_last_map(dispatch):
    from nonebot_plugin_osubot.matcher.map_context import remember_map

    remember_map(fake_group_message_event_v11(), 999)
    output = await dispatch("/map foo", "map.draw_map_info")
    output.assert_not_awaited()


async def test_preview_rejects_invalid_mode_before_fetch(dispatch):
    output = await dispatch("/preview 123:unknown", "preview.osu_api", {"beatmapset_id": 456, "mode_int": 0})
    output.assert_not_awaited()


async def test_audio_explicit_set_skips_bid(dispatch):
    out = await dispatch("/a s123", "audio.get_beatmapset_preview_audio", b"voice")
    out.assert_awaited_once_with(123)


async def test_achievement_mode_suffix(dispatch, monkeypatch):
    module = import_module("nonebot_plugin_osubot.matcher.medal")
    monkeypatch.setattr(module, "_get_bound_user", AsyncMock(return_value=SimpleNamespace(osu_id=22, osu_mode=0)))
    out = await dispatch("/ma :m", "medal.get_user_achievements", [])
    out.assert_awaited_once_with(22, "mania")


@pytest.mark.parametrize("text", ["/s 123456789", "/s scoreid=123456789", "/s https://osu.ppy.sh/scores/123456789"])
async def test_score_id_uses_owner_and_remembers_beatmap(dispatch, monkeypatch, text):
    from nonebot_plugin_osubot.matcher.map_context import get_last_map_id

    module = import_module("nonebot_plugin_osubot.draw.score")
    data = {
        "id": 123456789,
        "beatmap_id": 456,
        "user_id": 77,
        "ruleset_id": 3,
        "accuracy": 0.99,
        "ended_at": "2026-01-01T00:00:00.123+00:00",
        "total_score": 1000,
        "has_replay": True,
        "is_perfect_combo": False,
        "legacy_perfect": False,
        "max_combo": 10,
        "mods": [],
        "passed": True,
        "preserve": True,
        "rank": "S",
        "ranked": True,
        "type": "solo_score",
    }
    api = import_module("nonebot_plugin_osubot.api")
    monkeypatch.setattr(api, "api_info", AsyncMock(return_value=data))
    monkeypatch.setattr(
        module, "osu_api", AsyncMock(return_value={"id": 456, "beatmapset_id": 789, "mode_int": 3, "beatmapset": {}})
    )
    user = AsyncMock(return_value=SimpleNamespace(id=77))
    monkeypatch.setattr(module, "get_user_info_data", user)
    pic = AsyncMock(return_value=b"img")
    monkeypatch.setattr(module, "draw_score_pic", pic)
    event = fake_group_message_event_v11()
    await dispatch(text, "score.get_score_data")
    api.api_info.assert_awaited_once_with("score", "https://osu.ppy.sh/api/v2/scores/123456789")
    user.assert_awaited_once_with(77, "mania", "osu", use_score_cache=True)
    assert pic.await_args.args[0].score_id == 123456789
    assert get_last_map_id(event) == "456"


async def test_tbp_period_means_days_not_positions(dispatch):
    out = await dispatch("/t 2-7", "bp.draw_bp")
    assert out.await_args.args[5:8] == (1, 200, 7)
    assert out.await_args.kwargs["exclude_days"] == 1


async def test_fix_page(dispatch):
    out = await dispatch("/bf #2", "bp_fix.draw_bp_fix")
    assert out.await_args.kwargs["page"] == 2


async def test_bp_long_form_filters_all_mod_matches(dispatch):
    module = import_module("nonebot_plugin_osubot.matcher.bp")
    from unittest.mock import patch

    with patch.object(module, "draw_score", AsyncMock(return_value=(b"wrong", 1, 1))):
        out = await dispatch("/bp +DT", "bp.draw_bp")
    assert out.await_args.args[4:7] == (["DT"], 1, 200)
    assert out.await_args.kwargs["single_if_unique"]


async def test_ss_default_range(dispatch):
    out = await dispatch("/ss 123", "score.draw_score_history")
    assert out.await_args.args[6] == "1-20"


async def test_ba_uses_effective_bpm_and_length(dispatch, monkeypatch):
    module = import_module("nonebot_plugin_osubot.matcher.bp_analyze")
    score = SimpleNamespace(
        beatmap=SimpleNamespace(total_length=120, bpm=180),
        mods=[SimpleNamespace(acronym="DT", settings={"speed_change": 1.2})],
    )
    monkeypatch.setattr(module, "get_user_scores", AsyncMock(return_value=[score]))
    monkeypatch.setattr(module, "cal_score_info", lambda _, row, source: row)
    monkeypatch.setattr(module, "draw_bpa_plot", AsyncMock(return_value=b"image"))
    output = await dispatch("/ba", "bp_analyze.build_bpa_data", {})
    beatmap = output.await_args.args[0][0].beatmap
    assert (beatmap.bpm, beatmap.total_length) == (216, 100)


async def test_match_rating_selects_rounds(dispatch):
    out = await dispatch("/mra m123 skip=1 ignore=2 remove=3,5 e1.5", "rating.draw_rating")
    assert out.await_args.args == ("123",)
    assert out.await_args.kwargs == {"skip": 1, "ignore": 2, "remove": (3, 5), "easy": 1.5}


async def test_multi_user_and_background(dispatch):
    from PIL import Image

    out = await dispatch("/bg 123 456", "getbg.get_bg", Image.new("RGB", (1, 1)))
    assert [c.args[0] for c in out.await_args_list] == ["123", "456"]


async def test_profiles_accept_multiple_players(dispatch, monkeypatch):
    from nonebot_plugin_osubot.matcher import utils

    lookup = AsyncMock(side_effect=[1, 2])
    monkeypatch.setattr(utils, "get_uid_by_name", lookup)
    transport = await dispatch("/mu Alpha, Beta")
    assert "https://osu.ppy.sh/u/1\\nhttps://osu.ppy.sh/u/2" in repr(transport.await_args)
    assert [item.args[0] for item in lookup.await_args_list] == ["Alpha", "Beta"]


@pytest.mark.parametrize("text", ["/i uid=oops", "/info uid=2 qq=54321000", "/i uid=0", "/i qq=bad"])
async def test_invalid_player_selector_does_not_query_bound_account(dispatch, text):
    output = await dispatch(text, "info.draw_info")
    output.assert_not_awaited()


async def test_score_target_ignores_quoted_identifiers(dispatch):
    out = await dispatch('/s 123 title="Song b987 +HD uid=7 #2"  ', "score.get_score_data")
    assert out.await_args.args == (11, True, "osu", [], "123", "osu")
    assert out.await_args.kwargs["search_condition"] == [("title", "=", "Song b987 +HD uid=7 #2")]


async def test_compact_filter_preserves_duration_and_parses_mode(dispatch):
    out = await dispatch("/bs length>3:30,acc>=95:3 #2", "bp.draw_bp")
    assert out.await_args.args[3] == "mania"
    assert out.await_args.args[8] == [("length", ">", "3:30"), ("acc", ">=", "95")]


async def test_map_id_never_silently_overwritten(dispatch):
    out = await dispatch("/s b123 42", "score.get_score_data")
    assert out.await_args.args[4] == "123"


async def test_explicit_player_is_not_a_map_id(dispatch):
    from nonebot_plugin_osubot.matcher.map_context import remember_map

    remember_map(fake_group_message_event_v11(), 999)
    out = await dispatch("/m uid=2", "map.draw_map_info")
    out.assert_not_awaited()


async def test_disable_one_alias_leaves_other_aliases_active(dispatch, monkeypatch):
    from nonebot_plugin_osubot.matcher import registration

    monkeypatch.setattr(registration, "_disabled_commands", {"i"})
    short = await dispatch("/I uid=2", "info.draw_info")
    short.assert_not_awaited()
    full = await dispatch("/info uid=2", "info.draw_info")
    full.assert_awaited_once_with(2, "osu", 1, "osu")


async def test_profile_accepts_qq_selector(dispatch):
    transport = await dispatch("/mu qq=54321000")
    assert "https://osu.ppy.sh/u/22" in repr(transport.await_args)


@pytest.mark.parametrize(
    "arg",
    [
        "https://osu.ppy.sh/scores/osu/123456789",
        "123456789 scoreid=456789012",
        "scoreid=bad",
        "https://osu.ppy.sh/scores/123456789 456789012",
    ],
)
async def test_invalid_or_ambiguous_score_id_never_opens_another_score(dispatch, monkeypatch, arg):
    from nonebot_plugin_osubot.matcher.map_context import remember_map, get_last_map_id

    remember_map(fake_group_message_event_v11(), 999)
    module = import_module("nonebot_plugin_osubot.matcher.score")
    direct = AsyncMock(return_value=(b"wrong", 123, 456))
    monkeypatch.setattr(module, "draw_score_by_id", direct)
    lookup = await dispatch(f"/s {arg}", "score.get_score_data")
    direct.assert_not_awaited()
    lookup.assert_not_awaited()
    assert get_last_map_id(fake_group_message_event_v11()) == "999"


@pytest.mark.parametrize(
    ("arg", "expected"),
    [
        ("https://osu.ppy.sh/b/123+HD", ("123", ["HD"])),
        ("https://osu.ppy.sh/beatmapsets/45#mania/123:3+4K", ("123", ["4K"], 3)),
        ("https://osu.ppy.sh/b/123:bad", None),
        ("https://osu.ppy.sh/b/123foobar", None),
        ("https://osu.ppy.sh/b/123 https://osu.ppy.sh/b/456", None),
    ],
)
async def test_map_link_respects_suffix_and_rejects_ambiguous_target(dispatch, arg, expected):
    from nonebot_plugin_osubot.matcher.map_context import remember_map, get_last_map_id

    event = fake_group_message_event_v11()
    remember_map(event, 999)
    draw = await dispatch(f"/m {arg}", "map.draw_map_info")
    if expected is None:
        draw.assert_not_awaited()
        assert get_last_map_id(event) == "999"
    else:
        draw.assert_awaited_once_with(*expected)
        assert get_last_map_id(event) == "123"


@pytest.mark.parametrize(
    ("args", "mods", "conditions", "source"),
    [
        ("acc>95+4K#2", ["4K"], [("acc", ">", "95")], "osu"),
        ("acc>95&sb#2", [], [("acc", ">", "95")], "ppysb"),
        ("98a+#2", [], [("accuracy", ">=", "98")], "osu"),
        ('title="A&B+4K#3" length>3:30#2', [], [("title", "=", "A&B+4K#3"), ("length", ">", "3:30")], "osu"),
    ],
)
async def test_recent_combined_filters_keep_mod_source_and_index(dispatch, args, mods, conditions, source):
    draw = await dispatch(f"/r uid=2 {args}", "pr.draw_score", (b"pic", 123, 321))
    draw.assert_awaited_once_with("recent", 2, True, "osu", mods, conditions, source, 2, return_context=True)


@pytest.mark.parametrize("command", ["bests", "bps", "bs", "recents", "rs", "passes", "ps", "pass", "recent"])
async def test_zero_range_same_for_full_and_short_names(dispatch, command):
    if command in {"bests", "bps", "bs"}:
        draw = await dispatch(f"/{command} 0", "bp.draw_bp")
        assert draw.await_args.args[5:7] == (1, 200)
    else:
        lookup = await dispatch(f"/{command} #0", "pr.get_user_scores", [])
        assert lookup.await_args.args[-3:] == (command.startswith("r"), 0, 100)


async def test_room_keeps_classic_match_context_for_mp(dispatch):
    await dispatch("/mp 456", "match.draw_match_history", [b"image"])
    await dispatch("/mra r123", "rating.draw_rating")
    rating = await dispatch("/rt", "rating.draw_rating")
    rating.assert_awaited_once_with("r123")
    history = await dispatch("/mp", "match.draw_match_history", [b"image"])
    history.assert_awaited_once_with("456")
    rating = await dispatch("/mra", "rating.draw_rating")
    rating.assert_awaited_once_with("456")
