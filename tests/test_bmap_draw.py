from io import BytesIO
from unittest.mock import AsyncMock, patch

import pytest


def test_same_owner_on_every_difficulty_does_not_show_repeated_avatars():
    from nonebot_plugin_osubot.draw.bmap import _has_different_owners
    from nonebot_plugin_osubot.schema.beatmap import Gds

    owner = Gds(id=10, username="Mapper")

    assert _has_different_owners([[owner], [owner], [owner]]) is False


@pytest.fixture
def beatmapset():
    from nonebot_plugin_osubot.schema.beatmap import Gds
    from nonebot_plugin_osubot.schema.beatmapsets import BeatmapSets, BidData

    first = BidData(
        id=101,
        version="Mapper A's Hard",
        mode_int=0,
        difficulty_rating=4.2,
        total_length=120,
        max_combo=500,
        cs=4,
        ar=9,
        accuracy=8,
        drain=6,
        count_circles=300,
        count_sliders=100,
        count_spinners=1,
        playcount=1000,
        passcount=250,
        user_id=11,
        owners=[Gds(id=11, username="Mapper A")],
        top_tag_ids=[{"tag_id": 1, "count": 6}, {"tag_id": 2, "count": 4}],
    )
    second = first.model_copy(
        update={
            "id": 102,
            "version": "Collab Extra",
            "difficulty_rating": 6.3,
            "total_length": 125,
            "playcount": 800,
            "passcount": 100,
            "user_id": 22,
            "owners": [Gds(id=22, username="Mapper B"), Gds(id=33, username="Mapper C")],
            "top_tag_ids": [{"tag_id": 2, "count": 3}, {"tag_id": 80, "count": 9}],
        }
    )
    return BeatmapSets(
        id=1,
        title="Test Map",
        title_unicode="测试",
        artist="Artist",
        artist_unicode="歌手",
        creator="Set Owner",
        user_id=10,
        source="",
        bpm=180,
        ranked=1,
        ranked_date="2026-01-01T00:00:00Z",
        last_updated="2025-12-31T00:00:00Z",
        video=False,
        storyboard=False,
        genre_id=2,
        language_id=5,
        favourite_count=50,
        tags="test",
        beatmaps=[second, first],
        related_tags=[{"id": 1, "name": "skillset/alt"}, {"id": 2, "name": "streams/flow aim"}],
        related_users=[{"id": 10, "username": "Renamed"}, {"id": 42, "username": "BN"}],
        ratings=[0, 0, 0, 0, 0, 0, 0, 0, 1, 0, 1],
        current_nominations=[{"user_id": 42}],
        pack_tags=["S123", "R45"],
    )


async def _capture_draw(beatmapset):
    from nonebot_plugin_osubot.draw import bmap

    async def avatar(user_id: int) -> str:
        return f"data:avatar/{user_id}"

    with (
        patch.object(bmap, "get_beatmapsets_info", new=AsyncMock(return_value=beatmapset)),
        patch.object(bmap, "beatmap_background_data_uri", new=AsyncMock(return_value="data:cover")),
        patch.object(bmap, "_avatar_data_uri", new=AsyncMock(side_effect=avatar)),
        patch.object(bmap, "render_bmap_svg", new=AsyncMock(return_value=BytesIO(b"image"))) as render,
    ):
        result = await bmap.draw_bmap_info(beatmapset.id)

    assert result.getvalue() == b"image"
    return render.await_args.args[0]


@pytest.mark.asyncio
async def test_bmap_payload_includes_per_difficulty_owner_avatars(beatmapset):
    payload = await _capture_draw(beatmapset)
    assert payload["show_difficulty_owners"] is True
    assert [owner["username"] for owner in payload["difficulties"][0]["owners"]] == ["Mapper A"]
    assert [owner["username"] for owner in payload["difficulties"][1]["owners"]] == ["Mapper B", "Mapper C"]
    assert payload["difficulties"][1]["owners"][1]["avatar"].endswith("/33")
    info = payload["set"]
    assert info["creator"] == "Renamed"
    assert (info["genre"], info["language"]) == ("游戏音乐", "纯音乐")
    assert info["nominations"] == "BN"
    assert (info["rating"], info["rating_votes"]) == (9.0, 2)
    assert info["packs"] == ["S123", "R45"]
    assert info["community_tags"] == ["flow aim", "alt"]
    assert info["plays"] == 1800


@pytest.mark.asyncio
async def test_bmap_shows_every_difficulty_including_highest_rated_and_its_owners(beatmapset):
    from nonebot_plugin_osubot.draw.map_svg import build_bmap_svg
    from nonebot_plugin_osubot.schema.beatmap import Gds

    item = beatmapset.beatmaps[-1]
    beatmapset.beatmaps = [
        item.model_copy(
            update={
                "id": 100 + i,
                "difficulty_rating": 2 + 0.25 * i,
                "owners": [],
                "user_id": 10,
                "total_length": 60 + i,
                "top_tag_ids": [{"tag_id": 1, "count": 3}] if i == 21 else [],
            }
        )
        for i in range(21, -1, -1)
    ]
    # Only the highest difficulty has a second mapper.
    beatmapset.beatmaps[0].owners = [Gds(id=10, username="Renamed"), Gds(id=32, username="Guest")]
    beatmapset.play_count = 21999
    payload = await _capture_draw(beatmapset)
    assert [row["id"] for row in payload["difficulties"]] == list(range(100, 122))
    assert payload["show_difficulty_owners"]
    assert payload["difficulties"][-1]["owners"][-1]["avatar"] == "data:avatar/32"
    assert payload["set"]["duration"] == "1:21"
    assert payload["set"]["community_tags"] == ["alt"]
    assert payload["set"]["plays"] == 21999
    assert payload["set"]["passes"] == 5500
    svg, height = build_bmap_svg(payload)
    _, shorter = build_bmap_svg({**payload, "difficulties": payload["difficulties"][:20]})
    assert height > shorter
    assert svg.count('data-role="difficulty-row"') == 22
    assert svg.count('data-role="spectrum-node"') == 22
    assert "2.00 – 7.25" in svg
    assert ">4.62</text>" in svg
    assert ">22</text>" in svg
    assert svg.index("BID 119") < svg.index("BID 120") < svg.index("BID 121") < svg.index("玩家评价")
    assert ">7.25</text>" in svg
    assert "Renamed / Guest" in svg
    assert "显示 20 / 22" not in svg
    assert "主创" not in svg
    assert "客串" not in svg
    assert "主谱师参与" not in svg


@pytest.mark.asyncio
async def test_bmap_mixed_modes_have_their_own_columns_and_progress(beatmapset):
    from nonebot_plugin_osubot.draw.map_svg import build_bmap_svg
    from nonebot_plugin_osubot.schema.beatmap import Gds

    beatmapset.ranked = 0
    beatmapset.ranked_date = None
    beatmapset.nominations_summary = {"current": 1, "required_meta": {"main_ruleset": 2, "non_main_ruleset": 1}}
    beatmapset.hype = {"current": 4, "required": 5}
    beatmapset.pack_tags = []
    beatmapset.ratings = None
    beatmapset.beatmaps[0].mode_int = 1
    beatmapset.beatmaps[1].mode_int = 3
    beatmapset.beatmaps[1].count_sliders = 200
    beatmapset.beatmaps[1].owners = [*beatmapset.beatmaps[1].owners, Gds(id=10, username="Renamed")]
    payload = await _capture_draw(beatmapset)
    assert [item["mode"] for item in payload["difficulties"]] == [1, 3]
    svg, _ = build_bmap_svg(payload)
    assert svg.index("太鼓模式") < svg.index("键盘模式")
    assert "滚奏" in svg
    assert "4K" in svg
    assert "LN 占比" in svg
    assert "40.0%" in svg
    assert svg.count('data-role="ranking-step"') == 8
    assert "暂无评分" not in svg
    assert "BN" in svg
    assert "1 / 3" in svg
    assert "4 / 5" in svg
    assert "更新 2025.12.31" in svg


@pytest.mark.asyncio
async def test_bmap_single_difficulty_still_uses_map_card(beatmapset):
    from nonebot_plugin_osubot.draw import bmap

    beatmapset.beatmaps = [beatmapset.beatmaps[0]]
    with (
        patch.object(bmap, "get_beatmapsets_info", new=AsyncMock(return_value=beatmapset)),
        patch.object(bmap, "draw_map_info", new=AsyncMock()) as draw_map,
    ):
        await bmap.draw_bmap_info(1)
    draw_map.assert_awaited_once_with(102, [])


@pytest.mark.asyncio
async def test_bmap_reuses_the_header_for_the_host_but_keeps_guest_names(beatmapset):
    from nonebot_plugin_osubot.draw.map_svg import build_bmap_svg

    beatmapset.related_users.append({"id": 77, "username": "Another artist"})
    for item in beatmapset.beatmaps:
        item.owners = None
        item.user_id = 77
    payload = await _capture_draw(beatmapset)

    assert payload["show_difficulty_owners"]
    svg, _ = build_bmap_svg(payload)
    assert svg.count(">Another artist</text>") == 2
    assert svg.count(">Renamed</text>") == 1
    assert "收录谱包" in svg
    assert "S123" in svg
    assert ">9.00</text>" in svg
    assert "BN" in svg
    assert "游戏音乐" in svg
    assert "纯音乐" in svg


@pytest.mark.asyncio
async def test_bmap_host_only_has_no_extra_credit_or_repeated_avatars(beatmapset):
    from nonebot_plugin_osubot.draw.map_svg import build_bmap_svg

    for item in beatmapset.beatmaps:
        item.owners = []
        item.user_id = beatmapset.user_id
    payload = await _capture_draw(beatmapset)
    svg, _ = build_bmap_svg(payload)
    assert not payload["show_difficulty_owners"]
    assert "难度作者" not in svg
    assert "主谱师参与" not in svg
    assert "主创" not in svg
    assert "客串" not in svg
    assert svg.count(">Renamed</text>") == 1
