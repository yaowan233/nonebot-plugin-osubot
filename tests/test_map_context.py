from unittest.mock import AsyncMock, patch
from types import SimpleNamespace

import pytest
from nonebot.adapters.onebot.v11 import Message

from fake import fake_group_message_event_v11, fake_private_message_event_v11

CONTEXT_MODULE = "nonebot_plugin_osubot.matcher.map_context"


def test_group_context_is_shared_by_all_members_and_uses_latest_map():
    from nonebot_plugin_osubot.matcher.map_context import get_last_map_id, remember_map

    first = fake_group_message_event_v11(user_id=10001)
    second = fake_group_message_event_v11(user_id=10002)

    remember_map(first, 12345)

    assert get_last_map_id(first) == "12345"
    assert get_last_map_id(second) == "12345"

    remember_map(second, 54321)

    assert get_last_map_id(first) == "54321"
    assert get_last_map_id(second) == "54321"


@pytest.mark.asyncio
async def test_pending_set_lookup_keeps_newer_group_selection():
    from nonebot_plugin_osubot.matcher.map_context import get_last_map_id, get_last_set_id, remember_map

    first = fake_group_message_event_v11(user_id=10001)
    second = fake_group_message_event_v11(user_id=10002)
    remember_map(first, 123)

    async def lookup(*args, **kwargs):
        remember_map(second, 456, 654)
        return {"beatmapset_id": 321}

    with patch(f"{CONTEXT_MODULE}.osu_api", side_effect=lookup):
        assert await get_last_set_id(first) == "321"
    assert get_last_map_id(first) == "456"
    assert await get_last_set_id(first) == "654"


def test_different_groups_have_independent_contexts():
    from nonebot_plugin_osubot.matcher.map_context import get_last_map_id, remember_map

    first = fake_group_message_event_v11(group_id=10001)
    second = fake_group_message_event_v11(group_id=10002)
    remember_map(first, 12345)

    assert get_last_map_id(first) == "12345"
    assert get_last_map_id(second) is None


def test_qq_group_openid_shares_map_between_members_only_in_that_group():
    from nonebot_plugin_osubot.matcher.map_context import get_last_map_id, remember_map

    def group_event(group, user):
        return SimpleNamespace(group_openid=group, get_session_id=lambda: f"group_{group}_{user}")

    remember_map(group_event("A", "alice"), 12345)
    assert get_last_map_id(group_event("A", "bob")) == "12345"
    assert get_last_map_id(group_event("B", "alice")) is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("has_map", "arguments", "expected_map", "expected_set"),
    [(True, "--rate 1.2", 123, 456), (False, "--fln", None, 456), (True, "--set 999 --fln", None, 999)],
)
async def test_groupmate_converts_current_map_or_set(tmp_path, has_map, arguments, expected_map, expected_set):
    from nonebot_plugin_alconna import UniMessage
    from nonebot_plugin_osubot.matcher import map_convert
    from nonebot_plugin_osubot.matcher.map_context import get_last_map_id, get_last_set_id, remember_map, remember_set

    first = fake_group_message_event_v11(user_id=1)
    second = fake_group_message_event_v11(user_id=2)
    if has_map:
        remember_map(first, 123, 456)
    else:
        remember_set(first, 456)
    output = tmp_path / "converted.osz"
    output.touch()
    with (
        patch.object(map_convert, "osu_api", new=AsyncMock(return_value={"beatmapset_id": 456})),
        patch.object(map_convert, "Beatmap", side_effect=SimpleNamespace),
        patch.object(map_convert, "get_beatmapsets_info", new=AsyncMock()),
        patch.object(map_convert, "convert_mania_map", new=AsyncMock(return_value=output)) as convert,
        patch.object(UniMessage, "send", new=AsyncMock()),
    ):
        await map_convert._convert(second, UniMessage.text(arguments))
    options = convert.await_args.args[0]
    assert (options.map, options.set) == (expected_map, expected_set)
    assert get_last_map_id(first) == (str(expected_map) if expected_map else None)
    assert await get_last_set_id(first) == str(expected_set)


@pytest.mark.parametrize(("other_user", "other_bot"), [(10002, 1), (10001, 2)])
def test_private_contexts_remain_scoped_by_user_and_bot(other_user, other_bot):
    from nonebot_plugin_osubot.matcher.map_context import get_last_map_id, remember_map

    first = fake_private_message_event_v11(self_id=1, user_id=10001, original_message=Message("test"))
    second = fake_private_message_event_v11(self_id=other_bot, user_id=other_user, original_message=Message("test"))
    remember_map(first, 12345)

    assert get_last_map_id(first) == "12345"
    assert get_last_map_id(second) is None


@pytest.mark.asyncio
async def test_shared_context_resolves_and_caches_set_id():
    from nonebot_plugin_osubot.matcher.map_context import get_last_set_id, remember_map

    first = fake_group_message_event_v11(user_id=10001)
    second = fake_group_message_event_v11(user_id=10002)
    remember_map(first, 12345)

    with patch(f"{CONTEXT_MODULE}.osu_api", new=AsyncMock(return_value={"beatmapset_id": 67890})) as api:
        assert await get_last_set_id(second) == "67890"
        assert await get_last_set_id(second) == "67890"

    api.assert_awaited_once_with("map", map_id=12345)


@pytest.mark.asyncio
async def test_set_id_is_resolved_from_last_map():
    from nonebot_plugin_osubot.matcher.map_context import get_last_set_id, remember_map

    event = fake_group_message_event_v11()
    remember_map(event, 12345)

    with patch(f"{CONTEXT_MODULE}.osu_api", new=AsyncMock(return_value={"beatmapset_id": 67890})) as api:
        assert await get_last_set_id(event) == "67890"
        assert await get_last_set_id(event) == "67890"

    api.assert_awaited_once_with("map", map_id=12345)


@pytest.mark.asyncio
async def test_refreshing_same_map_preserves_known_set():
    from nonebot_plugin_osubot.matcher.map_context import get_last_map_id, get_last_set_id, remember_map, remember_set

    event = fake_group_message_event_v11()
    remember_map(event, 12345, 67890)

    remember_map(event, 12345)
    remember_set(event, 67890)

    assert get_last_map_id(event) == "12345"
    assert await get_last_set_id(event) == "67890"


def test_recording_different_map_or_set_discards_stale_relation():
    from nonebot_plugin_osubot.matcher.map_context import get_last_map_id, remember_map, remember_set

    event = fake_group_message_event_v11()
    remember_map(event, 12345, 67890)

    remember_map(event, 54321)
    remember_set(event, 9876)

    assert get_last_map_id(event) is None
