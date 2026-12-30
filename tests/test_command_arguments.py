"""Command dispatch with simulated players and mock bot transport."""

import asyncio
from contextlib import asynccontextmanager
from importlib import import_module
from types import SimpleNamespace
from unittest.mock import ANY, AsyncMock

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

    async def send(text, method=None, result=b"image", *, self_id=1):
        bot = Bot(nonebot.get_adapter(Adapter), str(self_id))
        event = fake_group_message_event_v11(self_id=self_id, message=Message(text))
        if method is None:
            await handle_event(bot, event)
            return Bot.call_api
        module, func = method.split(".")
        target = import_module(f"nonebot_plugin_osubot.matcher.{module}")
        output = AsyncMock(return_value=result)
        monkeypatch.setattr(target, func, output)
        await handle_event(bot, event)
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


@pytest.mark.parametrize(
    ("command", "method"),
    [
        ("/bm https://osu.ppy.sh/b/123", "map.draw_bmap_info"),
        ("/bm https://osu.ppy.sh/beatmapsets/45#osu/123", "map.draw_bmap_info"),
        ("/dl https://osu.ppy.sh/b/123", "osudl.download_map"),
        ("/反键 https://osu.ppy.sh/b/123", "map_convert.convert_mania_map"),
        ("/s https://osu.ppy.sh/beatmapsets/45#osu/123", "score.get_score_data"),
        ("/m https://osu.ppy.sh/beatmapsets/45#osu/123", "map.draw_map_info"),
    ],
)
async def test_difficulty_links_keep_both_ids_for_followups(dispatch, monkeypatch, tmp_path, command, method):
    from nonebot_plugin_osubot.matcher import map_context, utils

    for module in (map_context, utils):
        monkeypatch.setattr(module, "osu_api", AsyncMock(return_value={"beatmapset_id": 45}))
    output = tmp_path / "test.osz"
    output.write_bytes(b"result")
    result = output if command.startswith(("/dl", "/反键")) else b"image"
    lookup = await dispatch(command, method, result, self_id=2)
    lookup.assert_awaited_once()
    context = await map_context.resolve_map_context(fake_group_message_event_v11())
    assert (context.map_id, context.set_id) == ("123", "45")
    score = await dispatch("/s", "score.get_score_data")
    assert score.await_args.args[4] == "123"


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

    async def render(*args):
        nonlocal followup
        followup = await dispatch("/map", "map.draw_map_info")
        return b"img"

    followup = None
    pic = AsyncMock(side_effect=render)
    monkeypatch.setattr(module, "draw_score_pic", pic)
    event = fake_group_message_event_v11()
    await asyncio.wait_for(dispatch(text, "score.get_score_data"), 3)
    followup.assert_awaited_once_with("456", [])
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


async def test_score_follows_background_on_another_bot_in_same_group(dispatch):
    from PIL import Image

    background = await dispatch("/bg 123", "getbg.get_bg", Image.new("RGB", (1, 1)), self_id=2)
    background.assert_awaited_once_with("123")
    score = await dispatch("/s", "score.get_score_data")
    score.assert_awaited_once()
    assert score.await_args.args[4] == "123"
    assert score.await_args.kwargs["prefer_pp"] is True


async def test_score_can_follow_background_before_download_and_newer_map_wins(dispatch, monkeypatch):
    from PIL import Image
    from nonebot_plugin_osubot.matcher.map_context import get_last_map_id, remember_map

    group = fake_group_message_event_v11()
    remember_map(group, 999)
    score = AsyncMock(return_value=b"score")
    monkeypatch.setattr(import_module("nonebot_plugin_osubot.matcher.score"), "get_score_data", score)

    async def download(bid):
        await dispatch("/s")
        await dispatch("/map 321", "map.draw_map_info")
        return Image.new("RGB", (1, 1))

    monkeypatch.setattr(import_module("nonebot_plugin_osubot.matcher.getbg"), "get_bg", download)
    await asyncio.wait_for(dispatch("/bg 123", self_id=2), 3)
    score.assert_awaited_once()
    assert score.await_args.args[4] == "123"
    assert get_last_map_id(group) == "321"


@pytest.mark.parametrize(("targets", "expected"), [("456", "999"), ("123 456", "123")])
async def test_failed_background_keeps_last_successful_selection(dispatch, monkeypatch, targets, expected):
    from PIL import Image
    from nonebot_plugin_osubot.exceptions import NetworkError
    from nonebot_plugin_osubot.matcher.map_context import remember_map

    remember_map(fake_group_message_event_v11(), 999)

    async def download(bid):
        if bid == "456":
            raise NetworkError("连接超时")
        return Image.new("RGB", (1, 1))

    monkeypatch.setattr(import_module("nonebot_plugin_osubot.matcher.getbg"), "get_bg", download)
    await dispatch(f"/bg {targets}", self_id=2)
    score = await dispatch("/s", "score.get_score_data")
    assert score.await_args.args[4] == expected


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
    draw.assert_awaited_once_with(
        "recent", 2, True, "osu", mods, conditions, source, 2, return_context=True, on_map_selected=ANY
    )


@pytest.mark.parametrize("command", ["bests", "bps", "bs", "recents", "rs", "passes", "ps", "pass", "recent"])
async def test_zero_range_same_for_full_and_short_names(dispatch, command):
    if command in {"bests", "bps", "bs"}:
        draw = await dispatch(f"/{command} 0", "bp.draw_bp")
        assert draw.await_args.args[5:7] == (1, 200)
    else:
        lookup = await dispatch(f"/{command} #0", "pr.get_user_scores", [])
        assert lookup.await_args.args[-3:] == (command.startswith("r"), 0, 100)


async def test_room_keeps_classic_match_context_for_mp(dispatch):
    await dispatch("/mp 456", "match.draw_match_history", [b"image"], self_id=2)
    await dispatch("/mra r123", "rating.draw_rating")
    rating = await dispatch("/rt", "rating.draw_rating", self_id=2)
    rating.assert_awaited_once_with("r123")
    history = await dispatch("/mp", "match.draw_match_history", [b"image"])
    history.assert_awaited_once_with("456")
    rating = await dispatch("/mra", "rating.draw_rating", self_id=2)
    rating.assert_awaited_once_with("456")


@pytest.mark.parametrize(("command", "expected_classic"), [("/rt 321", "321"), ("/rt r321", "123")])
async def test_match_in_progress_and_later_selection(dispatch, monkeypatch, command, expected_classic):
    from nonebot_plugin_osubot.matcher import map_context

    async def render(match_id):
        await dispatch(command, "rating.draw_rating")
        return [b"history"]

    monkeypatch.setattr(import_module("nonebot_plugin_osubot.matcher.match"), "draw_match_history", render)
    await dispatch("/mp 123", self_id=2)
    event = fake_group_message_event_v11()
    assert map_context.get_last_match_id(event) == expected_classic
    assert map_context.get_last_rating_id(event) == command.split()[1]


async def test_match_available_before_render_and_failure_restores_previous(dispatch, monkeypatch):
    from nonebot_plugin_osubot.exceptions import NetworkError

    await dispatch("/mp 456", "match.draw_match_history", [b"history"])
    seen = []

    async def render(match_id):
        lookup = await dispatch("/rt", "rating.draw_rating")
        seen.append(lookup.await_args.args[0] if lookup.await_args else None)
        return [b"history"]

    monkeypatch.setattr(import_module("nonebot_plugin_osubot.matcher.match"), "draw_match_history", render)
    await dispatch("/mp 123", self_id=2)
    assert seen == ["123"]
    failed = AsyncMock(side_effect=NetworkError("timeout"))
    monkeypatch.setattr(import_module("nonebot_plugin_osubot.matcher.rating"), "draw_rating", failed)
    await dispatch("/rt r321")
    failed.assert_awaited_once_with("r321")
    rating = await dispatch("/mra", "rating.draw_rating", self_id=2)
    rating.assert_awaited_once_with("123")


@pytest.mark.parametrize(
    ("command", "method", "is_set"),
    [
        ("/au 123", "audio.get_preview_audio", False),
        ("/预览 123", "preview.osu_api", False),
        ("/vp 123", "preview.osu_api", False),
        ("https://osu.ppy.sh/beatmapsets/45#osu/123", "url_match.draw_map_info", False),
        ("/ra peppy 123", "replay.render_replay_with_core", False),
        ("/倍速 123 1.2", "map_convert.convert_mania_map", False),
        ("/cv --map 123 --rate 1.2", "map_convert.convert_mania_map", False),
        ("/bm 45", "map.draw_bmap_info", True),
        ("/dl 45", "osudl.download_map", True),
        ("/反键 45", "map_convert.convert_mania_map", True),
        ("/cv --set 45 --fln", "map_convert.convert_mania_map", True),
        ("https://osu.ppy.sh/beatmapsets/45", "url_match.draw_bmap_info", True),
        ("/au s45", "audio.get_beatmapset_preview_audio", True),
    ],
)
async def test_explicit_selection_works_during_fetch_and_cannot_overwrite_newer_map(
    dispatch, monkeypatch, tmp_path, command, method, is_set
):
    from nonebot_plugin_osubot.matcher import audio, map_context, map_convert, preview
    from nonebot_plugin_osubot.draw.replay import ReplayPreview

    event = fake_group_message_event_v11()
    map_context.remember_map(event, 999, 888)
    metadata = {"id": 123, "beatmapset_id": 45, "mode_int": 0}
    for module in (audio, map_convert):
        monkeypatch.setattr(module, "osu_api", AsyncMock(return_value=metadata))
    monkeypatch.setattr(map_convert, "Beatmap", SimpleNamespace)
    monkeypatch.setattr(map_convert, "get_beatmapsets_info", AsyncMock())
    output = tmp_path / "test.osz"
    output.write_bytes(b"result")
    monkeypatch.setattr(preview, "render_preview", AsyncMock(return_value=b"preview"))
    monkeypatch.setattr(preview, "draw_full_osu_preview", AsyncMock(return_value=output))
    results = {
        "preview.osu_api": metadata,
        "osudl.download_map": output,
        "map_convert.convert_mania_map": output,
        "replay.render_replay_with_core": ReplayPreview(output, {}, {"meta-data": {"beatmap-id": 123}}),
    }
    seen = []

    async def fetch(*args, **kwargs):
        if is_set:
            seen.append(await map_context.get_last_set_id(event))
        else:
            lookup = await dispatch("/s", "score.get_score_data")
            seen.append(lookup.await_args.args[4] if lookup.await_args else None)
        await dispatch("/map 321", "map.draw_map_info")
        return results.get(method, b"image")

    module, function = method.split(".")
    monkeypatch.setattr(import_module(f"nonebot_plugin_osubot.matcher.{module}"), function, fetch)
    await asyncio.wait_for(dispatch(command, self_id=2), 3)
    assert seen == ["45" if is_set else "123"]
    assert map_context.get_last_map_id(event) == "321"


@pytest.mark.parametrize(
    ("phase", "previous", "reader"),
    [
        ("after", None, 1),
        ("render", None, 1),
        ("render", 999, 2),
        ("query", 999, 2),
        ("binding", 999, 2),
        ("failed", 999, 2),
        ("newer", 999, 2),
    ],
)
async def test_bg_follows_pr_in_the_same_group_even_before_the_card_is_sent(
    dispatch, monkeypatch, phase, previous, reader
):
    from PIL import Image
    from nonebot_plugin_osubot.matcher.map_context import remember_map, get_last_map_id
    from nonebot_plugin_osubot.draw import score

    bot = Bot(nonebot.get_adapter(Adapter), "10000")
    ids = iter(range(10, 20))

    def event(command, uid, group=1001):
        return fake_group_message_event_v11(
            self_id=10000,
            group_id=group,
            user_id=uid,
            message=Message(command),
            raw_message=command,
            message_id=next(ids),
        )

    sender = event("/pr", 1)
    follower = event("/bg", reader)
    if previous:
        remember_map(sender, previous, 88)
    querying, selected, rendering, release = (asyncio.Event() for _ in range(4))
    during_query = phase in {"query", "binding", "failed"}
    if phase == "binding":
        from nonebot_plugin_osubot.matcher import utils

        original_binding = utils.find_binding

        async def binding(*args, **kwargs):
            querying.set()
            await selected.wait()
            return await original_binding(*args, **kwargs)

        monkeypatch.setattr(utils, "find_binding", binding)

    async def scores(*args, **kwargs):
        querying.set()
        await selected.wait()
        if phase == "failed":
            return []
        return [
            SimpleNamespace(beatmap=SimpleNamespace(id=1475722, set_id=691220), ruleset_id=0, score_version="lazer")
        ]

    async def render(*args, **kwargs):
        rendering.set()
        await release.wait()
        return b"score"

    monkeypatch.setattr(score, "get_user_scores", scores)
    monkeypatch.setattr(score, "get_user_info_data", AsyncMock(return_value=SimpleNamespace(id=11)))
    monkeypatch.setattr(score, "osu_api", AsyncMock(return_value={"id": 1475722, "beatmapset_id": 691220}))
    monkeypatch.setattr(score, "draw_score_pic", render)
    lookup = AsyncMock(return_value=Image.new("RGB", (1, 1)))
    background = import_module("nonebot_plugin_osubot.matcher.getbg")
    monkeypatch.setattr(background, "get_bg", lookup)

    request = asyncio.create_task(handle_event(bot, sender))
    followup = None
    try:
        await asyncio.wait_for(querying.wait(), 3)
        if not during_query:
            selected.set()
            await asyncio.wait_for(rendering.wait(), 3)
        if phase == "after":
            release.set()
            await asyncio.wait_for(request, 3)
        await asyncio.wait_for(handle_event(bot, event("/bg", reader, 1002)), 3)
        lookup.assert_not_awaited()
        if phase == "newer":
            await handle_event(bot, event("/bg 321", reader))
            lookup.assert_awaited_once_with("321")
            lookup.reset_mock()
        resolving = asyncio.Event()
        resolve = background.resolve_map_id

        async def start_lookup(event):
            resolving.set()
            return await resolve(event)

        monkeypatch.setattr(background, "resolve_map_id", start_lookup)
        followup = asyncio.create_task(handle_event(bot, follower))
        if during_query:
            await asyncio.wait_for(resolving.wait(), 3)
            lookup.assert_not_awaited()
            selected.set()
        await asyncio.wait_for(followup, 3)
        if phase == "failed":
            lookup.assert_not_awaited()
            await asyncio.wait_for(request, 3)
            await asyncio.wait_for(handle_event(bot, event("/bg", reader)), 3)
            expected = "999"
        else:
            expected = "321" if phase == "newer" else "1475722"
        lookup.assert_awaited_once_with(expected)
    finally:
        selected.set()
        release.set()
        await asyncio.gather(request, *([followup] if followup else []), return_exceptions=True)
    assert get_last_map_id(follower) == expected


@pytest.fixture
def during_score(dispatch, monkeypatch):
    """Hold a single card open while a groupmate requests its difficulty or set."""
    from nonebot_plugin_osubot.draw import bp, score
    from nonebot_plugin_osubot.matcher.map_context import remember_map
    from test_score_details import _score, _map

    pr = import_module("nonebot_plugin_osubot.matcher.pr")
    row = _score(0, great=100)
    row.beatmap = _map()
    row.beatmap.id, row.beatmap.set_id = 1475722, 691220
    for module in (pr, score):
        monkeypatch.setattr(module, "get_user_scores", AsyncMock(return_value=[row]))
    for module in (bp, score):
        monkeypatch.setattr(module, "get_user_info_data", AsyncMock(return_value=SimpleNamespace(id=11)))
    monkeypatch.setattr(bp, "select_bp_scores", AsyncMock(return_value=([row], [row])))
    monkeypatch.setattr(score, "osu_api", AsyncMock(return_value={"id": 1475722, "beatmapset_id": 691220}))

    @asynccontextmanager
    async def run(command="/pr"):
        rendering, release = asyncio.Event(), asyncio.Event()

        async def render(*args, **kwargs):
            rendering.set()
            await release.wait()
            return b"card"

        monkeypatch.setattr(score, "draw_score_pic", render)
        sender = fake_group_message_event_v11(user_id=23456789, message=Message(command), message_id=2)
        remember_map(sender, 999, 88)
        task = asyncio.create_task(handle_event(Bot(nonebot.get_adapter(Adapter), "1"), sender))
        try:
            await asyncio.wait_for(rendering.wait(), 3)
            yield sender
        finally:
            release.set()
            await asyncio.wait_for(task, 3)

    return run


@pytest.mark.parametrize("command", ["/r", "/bp", "/bs #1", "/rs #1", "/ps #1"])
async def test_single_score_sources_share_before_render(during_score, dispatch, command):
    from PIL import Image
    from nonebot_plugin_osubot.matcher.map_context import get_last_map_id

    async with during_score(command) as event:
        lookup = await asyncio.wait_for(dispatch("/bg", "getbg.get_bg", Image.new("RGB", (1, 1))), 3)
        lookup.assert_awaited_once_with("1475722")
    assert get_last_map_id(event) == "1475722"


@pytest.mark.parametrize(
    ("command", "method", "arg", "expected"),
    [
        ("/map", "map.draw_map_info", 0, "1475722"),
        ("/s", "score.get_score_data", 4, "1475722"),
        ("/ss", "score.draw_score_history", 4, "1475722"),
        ("/au", "audio.get_preview_audio", 0, 1475722),
        ("/预览", "preview.render_preview", 0, 1475722),
        ("/vp", "preview.draw_full_osu_preview", 0, 1475722),
        ("/ra best", "replay.render_replay_with_core", "bid", "1475722"),
        ("/bm", "map.draw_bmap_info", 0, "691220"),
        ("/dl", "osudl.download_map", 0, 691220),
        ("/反键", "map_convert.convert_mania_map", "set", 691220),
        ("/倍速 1.2", "map_convert.convert_mania_map", "map", 1475722),
        ("/cv --rate 1.2", "map_convert.convert_mania_map", "map", 1475722),
    ],
)
async def test_groupmate_uses_selected_score_during_render(
    during_score, dispatch, monkeypatch, tmp_path, command, method, arg, expected
):
    from nonebot_plugin_osubot.matcher import map_context, map_convert, preview, replay, utils
    from nonebot_plugin_osubot.draw.replay import ReplayPreview

    async def metadata(*args, map_id):
        return {"beatmapset_id": 691220 if int(map_id) == 1475722 else 88, "mode_int": 0}

    for module in (preview, map_convert):
        monkeypatch.setattr(module, "osu_api", metadata)
    monkeypatch.setattr(map_convert, "Beatmap", SimpleNamespace)
    monkeypatch.setattr(map_convert, "get_beatmapsets_info", AsyncMock())
    monkeypatch.setattr(replay, "find_binding", utils.find_binding)
    output = tmp_path / "test.osz"
    output.write_bytes(b"result")
    result = b"image"
    if command == "/ra best":
        result = ReplayPreview(output, {}, {})
    elif command in {"/vp", "/dl", "/反键", "/倍速 1.2", "/cv --rate 1.2"}:
        result = output
    async with during_score() as event:
        lookup = await asyncio.wait_for(dispatch(command, method, result), 3)
        lookup.assert_awaited_once()
        args, kwargs = lookup.await_args
        if arg in {"set", "map"}:
            assert getattr(args[0], arg) == expected
        elif isinstance(arg, int):
            assert args[arg] == expected
        else:
            assert kwargs[arg] == expected
        assert map_context.get_last_map_id(event) == "999"
    assert map_context.get_last_map_id(event) == "1475722"
    assert await map_context.get_last_set_id(event) == "691220"


@pytest.mark.parametrize(
    ("command", "method"),
    [("/map 123", "map.draw_map_info"), ("/s 123", "score.get_score_data"), ("/ss 123", "score.draw_score_history")],
)
async def test_explicit_map_available_while_rendering(dispatch, monkeypatch, command, method):
    from PIL import Image
    from nonebot_plugin_osubot.matcher.map_context import remember_map, get_last_map_id

    group = fake_group_message_event_v11()
    remember_map(group, 999, 88)
    lookup = AsyncMock(return_value=Image.new("RGB", (1, 1)))
    monkeypatch.setattr(import_module("nonebot_plugin_osubot.matcher.getbg"), "get_bg", lookup)

    async def render(*args, **kwargs):
        await dispatch("/bg")
        await dispatch("/bg 321")
        return b"pic"

    module, function = method.split(".")
    monkeypatch.setattr(import_module(f"nonebot_plugin_osubot.matcher.{module}"), function, render)
    await asyncio.wait_for(dispatch(command), 3)
    assert [call.args[0] for call in lookup.await_args_list] == ["123", "321"]
    assert get_last_map_id(group) == "321"


@pytest.mark.parametrize(
    ("command", "method"),
    [
        ("/m 123", "map.draw_map_info"),
        ("/s 123", "score.get_score_data"),
        ("/ss 123", "score.draw_score_history"),
        ("/预览 123", "preview.render_preview"),
        ("/au 123", "audio.get_preview_audio"),
        ("/bm 45", "map.draw_bmap_info"),
    ],
)
async def test_selection_precedes_binding_lookup(dispatch, monkeypatch, command, method):
    from PIL import Image
    from nonebot_plugin_osubot.matcher import audio, map_context, preview, utils

    event = fake_group_message_event_v11()
    map_context.remember_map(event, 999, 888)
    binding = utils.find_binding
    seen = []

    async def delayed_binding(*args, **kwargs):
        context = await map_context.resolve_map_context(event)
        seen.append((context.map_id, context.set_id))
        await dispatch("/bg 321", "getbg.get_bg", Image.new("RGB", (1, 1)))
        return await binding(*args, **kwargs)

    monkeypatch.setattr(utils, "find_binding", delayed_binding)
    for module in (audio, preview):
        monkeypatch.setattr(module, "osu_api", AsyncMock(return_value={"beatmapset_id": 45, "mode_int": 0}))
    rendered = await asyncio.wait_for(dispatch(command, method, self_id=2), 3)
    rendered.assert_awaited_once()
    assert seen == [(None, "45") if command == "/bm 45" else ("123", None)]
    assert map_context.get_last_map_id(event) == "321"


@pytest.mark.parametrize("command", ["/rs", "/ps", "/bs"])
async def test_multi_score_list_leaves_prior_selection_available(during_score, dispatch, monkeypatch, command):
    from PIL import Image
    from nonebot_plugin_osubot.draw import bp
    from nonebot_plugin_osubot.matcher.map_context import get_last_map_id

    pr = import_module("nonebot_plugin_osubot.matcher.pr")
    async with during_score() as event:
        rows = pr.get_user_scores.return_value * 2
        monkeypatch.setattr(pr, "get_user_scores", AsyncMock(return_value=rows))
        monkeypatch.setattr(bp, "select_bp_scores", AsyncMock(return_value=(rows, rows)))
        monkeypatch.setattr(pr, "draw_pfm", AsyncMock(return_value=b"list"))
        monkeypatch.setattr(bp, "draw_pfm", AsyncMock(return_value=b"list"))
        await asyncio.wait_for(dispatch(command), 3)
        lookup = await asyncio.wait_for(dispatch("/bg", "getbg.get_bg", Image.new("RGB", (1, 1))), 3)
        lookup.assert_awaited_once_with("1475722")
    assert get_last_map_id(event) == "1475722"
