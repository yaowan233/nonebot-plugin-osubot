from io import BytesIO
from xml.etree import ElementTree

from PIL import Image
import pytest


def _players(count: int, team: str = "none") -> list[dict]:
    return [
        {
            "user_id": index + 1,
            "name": f"Player {index + 1}",
            "avatar_data": None,
            "team": team,
            "passed": True,
            "score": 1_000_000 - index * 50_000,
            "accuracy": 99.5 - index * 0.4,
            "combo": 1200 - index * 50,
            "mods": ["HD"] if index % 2 == 0 else [],
        }
        for index in range(count)
    ]


def _game(index: int, *, team: bool, players_per_side: int = 4) -> dict:
    if team:
        red = _players(players_per_side, "red")
        blue = _players(players_per_side, "blue")
        players = sorted([*red, *blue], key=lambda player: player["score"], reverse=True)
    else:
        players = _players(players_per_side)
        red = []
        blue = []
    return {
        "index": index,
        "map_id": 1000 + index,
        "title": f"Tournament Map {index}",
        "version": "Insane",
        "creator": "mapper",
        "cover_data": None,
        "stars": 6.42,
        "winner": "red" if team else "none",
        "red_score": sum(player["score"] for player in red),
        "blue_score": sum(player["score"] for player in blue),
        "players": players,
        "red_players": red,
        "blue_players": blue,
    }


def _payload(*, team: bool, game_count: int, players_per_side: int) -> dict:
    return {
        "match_id": "123456",
        "title": "OSUBOT Summer Cup Finals" if team else "Weekend Lobby",
        "team_type": "team-vs" if team else "head-to-head",
        "is_team": team,
        "red_name": "Crimson Nova",
        "blue_name": "Azure Echo",
        "red_wins": game_count,
        "blue_wins": 0,
        "game_count": game_count,
        "player_count": players_per_side if not team else players_per_side * 2,
        "team_size": players_per_side,
        "duration": "1h 38m",
        "time_range": "2026/09/02 19:30—21:08",
        "complete": True,
        "page_index": 1,
        "page_count": 1,
        "games": [_game(index + 1, team=team, players_per_side=players_per_side) for index in range(game_count)],
    }


def test_match_svg_team_layout_and_dynamic_height():
    from nonebot_plugin_osubot.draw.match_svg import build_match_svg

    data = _payload(team=True, game_count=3, players_per_side=4)
    data.update(page_index=2, page_count=4)
    data["games"][0].update(red_score=3_400_000, blue_score=3_399_999)
    data["games"][1].update(winner="blue", red_score=3_250_000)
    data["games"][2].update(winner="none")
    svg, width, height = build_match_svg(data)

    assert width == 1800
    assert height == 280 + 3 * (198 + 4 * 82 + 21) + 42
    assert svg.count('data-role="match-game"') == 3
    assert svg.count('data-role="match-player"') == 24
    assert svg.count('data-role="star-pill"') == 3
    assert "Crimson Nova" in svg
    assert "Azure Echo" in svg
    assert "团队赛战报" in svg
    assert "第 2 / 4 页" in svg
    assert "红队胜  +1" in svg
    assert "蓝队胜  +450,000" in svg
    assert "平局" in svg
    assert all(v in svg for v in ("3,399,999", "★ 6.42", "BID 1001", "Insane", "谱师 mapper", "已结束"))


def test_match_svg_h2h_layout_and_dynamic_height():
    from nonebot_plugin_osubot.draw.match_svg import build_match_svg

    data = _payload(team=False, game_count=2, players_per_side=5)
    data.update(complete=False, time_range="2026/12/02 16:30—进行中")
    data["games"][1]["players"][-1].update(passed=False, mods=["DT", "HD", "HR", "FL", "SD", "MR"])
    svg, width, height = build_match_svg(data)

    assert width == 1800
    assert height > 280 + 2 * (198 + 3 * 82 + 21) + 12
    assert svg.count('data-role="match-game"') == 2
    assert svg.count('data-role="match-player"') == 10
    assert "个人混战战报" in svg
    assert "进行中" in svg
    assert "未通过" in svg
    assert "红队" not in svg
    assert all(v in svg for v in ("#5", "Player 5", "1,000,000", "99.50%", "1,200x", ">MR<", ">HD<"))


def test_long_match_and_round_labels_wrap_and_leave_space_for_exact_score_difference():
    from nonebot_plugin_osubot.draw.match_svg import build_match_svg
    from nonebot_plugin_osubot.draw.player_card import text_width

    data = _payload(team=True, game_count=1, players_per_side=2)
    _, _, original = build_match_svg(data)
    data["title"] = "很长的房间名称" * 18 + "Finals"
    data["games"][0].update(
        title="Endless " * 14 + "Finale",
        version="超长难度" * 12 + "Ending",
        red_score=13_245_678_903,
        blue_score=6_412_375_121,
    )
    svg, _, height = build_match_svg(data)
    assert height > original
    assert all(s in svg for s in ("Finals", "Finale", "Ending", "13,245,678,903", "+6,833,303,782"))
    root = ElementTree.fromstring(svg)
    end = 0
    for role, shift in (("red-score", 0), ("match-result", 0.5), ("blue-score", 1)):
        item = root.find(f'.//*[@data-role="{role}"]')
        width = text_width(item.text, int(item.get("font-size")), font_kind=item.get("data-font"))
        left = float(item.get("x")) - width * shift
        assert left > end + 12
        end = left + width


def test_single_person_round_uses_one_set_of_columns():
    from nonebot_plugin_osubot.draw.match_svg import build_match_svg

    svg, _, _ = build_match_svg(_payload(team=False, game_count=1, players_per_side=1))

    assert svg.count(">准确率<") == 1
    assert svg.count('data-role="match-player"') == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("team", [True, False])
async def test_match_svg_raster_smoke(team: bool):
    from nonebot_plugin_osubot.draw.match_svg import render_match_svg

    payload = _payload(team=team, game_count=1, players_per_side=2)
    result = await render_match_svg(payload)

    with Image.open(BytesIO(result)) as image:
        assert image.format == "JPEG"
        assert image.size == (1800, 675 if team else 593)
