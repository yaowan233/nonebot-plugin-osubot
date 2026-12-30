from io import BytesIO
from xml.etree import ElementTree

import pytest
from PIL import Image


def _players(count: int) -> list[dict]:
    players = []
    for index in range(count):
        wins = max(1, 8 - index)
        losses = 2 + index
        played = wins + losses
        players.append(
            {
                "user_id": index + 1,
                "name": f"player-{index + 1}",
                "avatar_data": None,
                "team": "red" if index % 2 == 0 else "blue",
                "rating": 2.5 - index * 0.1,
                "total_score": 8_000_000 - index * 250_000,
                "average_score": 700_000 - index * 10_000,
                "wins": wins,
                "losses": losses,
                "played": played,
                "win_rate": wins / played,
                "record_text": f"{wins}W—{losses}L · {wins / played:.1%}",
                "top1_count": max(0, 5 - index),
                "top1_rate": max(0, 5 - index) / played,
            }
        )
    return players


def _data(team_type: str, count: int = 8) -> dict:
    players = _players(count)
    return {
        "match_id": "12345",
        "title": "OSUBOT Summer Cup Finals",
        "time_range": "2026/09/02 19:30—21:08",
        "team_type": team_type,
        "algorithm": "OSUPLUS",
        "game_count": 12,
        "player_count": len(players),
        "players": players,
        "mvp": players[0],
        "max_top1_count": max(player["top1_count"] for player in players),
        "max_total_score": max(player["total_score"] for player in players),
        "average_rating": sum(player["rating"] for player in players) / len(players),
        "red_name": "Crimson Nova",
        "blue_name": "Azure Echo",
        "red_wins": 7,
        "blue_wins": 5,
        "red_players": [player for player in players if player["team"] == "red"],
        "blue_players": [player for player in players if player["team"] == "blue"],
        "team_size": count // 2,
    }


@pytest.mark.parametrize(
    ("team_type", "count", "expected_height"),
    [("team-vs", 8, 1122), ("team-vs", 16, 1678), ("head-to-head", 8, 1122), ("head-to-head", 9, 1261)],
)
def test_rating_svg_uses_dynamic_layout_height(team_type: str, count: int, expected_height: int):
    from nonebot_plugin_osubot.draw.rating_svg import build_rating_svg

    svg, height = build_rating_svg(_data(team_type, count))

    assert height == expected_height
    assert f'height="{expected_height}"' in svg
    assert "OSUBOT Summer Cup Finals" in svg
    assert "player-1" in svg
    assert 'data-font="torus"' in svg
    assert svg.count('data-role="match-mvp"') == 1
    assert svg.count('data-role="rating-player"') == count
    assert all(s in svg for s in ("本场 MVP", "OSUPLUS", "MP 12345", "2.50", "8,000,000", "700,000"))
    if team_type == "team-vs":
        assert all(s in svg for s in ("Crimson Nova", "Azure Echo", "8W—2L", "80.0%", "胜率"))
    else:
        assert all(s in svg for s in ("5 / 10", "50.0%", "最高评分", "最多 TOP 1", "平均评分", "最高总分"))
        assert "Crimson Nova" not in svg


def test_rating_keeps_global_ranks_and_aligns_cards_with_uneven_rosters():
    from nonebot_plugin_osubot.draw.rating_svg import build_rating_svg

    data = _data("team-vs", 5)
    data["players"][0]["name"] = "VeryLongContestantName" * 2 + "End"
    data["players"][1]["team"] = "red"
    data["red_players"] = [p for p in data["players"] if p["team"] == "red"]
    data["blue_players"] = [p for p in data["players"] if p["team"] == "blue"]
    svg, height = build_rating_svg(data)
    cards = ElementTree.fromstring(svg).findall('.//*[@data-role="rating-player"]')
    assert [c.get("data-rank") for c in cards] == ["1", "4", "2", "3", "5"]
    rects = [c.find("{*}rect") for c in cards]
    assert rects[0].get("height") == rects[1].get("height")
    assert float(rects[0].get("height")) > float(rects[-1].get("height"))
    assert float(rects[-1].get("y")) + float(rects[-1].get("height")) < height
    assert "End" in "".join(cards[0].itertext())


def test_rating_centers_unpaired_individual_and_preserves_first_place_rate():
    from nonebot_plugin_osubot.draw.rating_svg import build_rating_svg

    data = _data("head-to-head", 5)
    svg, _ = build_rating_svg(data)
    root = ElementTree.fromstring(svg)
    last = root.findall('.//*[@data-role="rating-player"]')[-1]
    rect = last.find("{*}rect")
    assert 2 * float(rect.get("x")) + float(rect.get("width")) == float(root.get("width"))
    assert "1 / 10" in "".join(last.itertext())
    assert "10.0%" in "".join(last.itertext())


@pytest.mark.asyncio
@pytest.mark.parametrize("team_type", ["team-vs", "head-to-head"])
async def test_rating_svg_renders_without_browser(team_type: str):
    from nonebot_plugin_osubot.draw.rating_svg import render_rating_svg

    result = await render_rating_svg(_data(team_type))

    assert isinstance(result, BytesIO)
    with Image.open(result) as image:
        assert image.format == "JPEG"
        assert image.size == (1800, 1122)


@pytest.mark.asyncio
async def test_draw_rating_card_delegates_to_native_renderer(monkeypatch):
    from nonebot_plugin_osubot.draw import rating

    prepared = _data("team-vs")

    async def fake_prepare(data):
        assert data is prepared
        return data

    async def fake_render(data):
        assert data is prepared
        return BytesIO(b"native-rating")

    monkeypatch.setattr(rating, "_prepare_rating_data", fake_prepare, raising=False)
    monkeypatch.setattr(rating, "render_rating_svg", fake_render, raising=False)

    assert await rating.draw_rating_card(prepared) == b"native-rating"


@pytest.mark.asyncio
@pytest.mark.parametrize("room", [False, True])
async def test_rating_all_totals_use_only_retained_rounds(room, monkeypatch):
    from importlib import import_module
    from unittest.mock import AsyncMock

    rating = import_module("nonebot_plugin_osubot.draw.rating")
    users = [{"id": 1, "username": "red"}, {"id": 2, "username": "blue"}]
    stamp = "2026-01-01T00:00:00Z"
    raw = {"users": users, "match": {"start_time": stamp, "name": "Test"}, "events": []}
    if room:
        raw.update(
            room={"name": "Test", "starts_at": stamp, "ends_at": "2026-01-01T01:30:00Z", "type": "team_versus"},
            playlist_items=[],
        )
    for i in range(1, 6):
        scores = [
            {"user_id": 1, "score": i * 10000, "mods": ["EZ"], "match": {"team": "red"}},
            {"user_id": 2, "score": 50000, "mods": [], "match": {"team": "blue"}},
        ]
        if room:
            raw["events"].append({"id": i, "event_type": "game_completed", "playlist_item_id": i})
            raw["playlist_items"].append(
                {
                    "id": i,
                    "beatmap_id": i,
                    "details": {"teams": {"1": "red", "2": "blue"}},
                    "scores": [
                        {
                            "user_id": s["user_id"],
                            "total_score": s["score"],
                            "mods": [{"acronym": x} for x in s["mods"]],
                        }
                        for s in scores
                    ],
                }
            )
        else:
            raw["events"].append(
                {"detail": {"type": "other"}, "game": {"beatmap_id": i, "team_type": "team-vs", "scores": scores}}
            )
    api = AsyncMock(return_value=raw)
    monkeypatch.setattr(rating, "api_info", api)
    monkeypatch.setattr(rating, "draw_rating_card", AsyncMock(return_value=b"img"))
    _, data = await rating.draw_rating(
        "r123" if room else "123", return_data=True, skip=1, ignore=1, remove=(3,), easy=2.0
    )
    assert ("/rooms/123/events" if room else "/matches/123") in api.await_args.args[1]
    assert data["time_range"] == ("2026/01/01 00:00—01:30" if room else "2026/01/01 00:00—进行中")
    assert data["game_count"] == 2
    assert data["red_wins"] == data["blue_wins"] == 1
    assert data["red_players"][0]["total_score"] == 120000
    assert data["red_players"][0]["played"] == 2


@pytest.mark.asyncio
async def test_classic_match_includes_earlier_events_without_duplicates():
    from unittest.mock import AsyncMock
    from nonebot_plugin_osubot.rating_query import fetch_rating_data

    def event(i):
        return {
            "id": i,
            "detail": {"type": "other"},
            "game": {"beatmap_id": i, "scores": [{"user_id": i, "score": 100}]},
        }

    page = {"match": {}, "first_event_id": 1, "users": [], "events": [event(2), event(3)]}
    earlier = {"events": [event(1), event(2)], "users": [{"id": 1, "username": "earlier"}]}
    fetch = AsyncMock(side_effect=[page, earlier])
    data = await fetch_rating_data("123", fetch)
    assert [g.beatmap_id for g in data.games] == [1, 2, 3]
    assert data.users[0].username == "earlier"
    assert "before=2" in fetch.await_args.args[1]


@pytest.mark.asyncio
async def test_rating_draws_do_not_count_as_losses_and_ez_is_applied_once():
    from unittest.mock import AsyncMock
    from nonebot_plugin_osubot.draw.rating import PlayerMatchStats
    from nonebot_plugin_osubot.rating_query import fetch_rating_data, select_games

    game = {
        "beatmap_id": 1,
        "team_type": "team-vs",
        "mods": ["EZ"],
        "scores": [
            {"user_id": 1, "score": 5000, "match": {"team": "red", "pass": True}, "mods": ["HD"]},
            {"user_id": 2, "score": 5000, "match": {"team": "blue", "pass": True}},
            {"user_id": 3, "score": 2000, "match": {"team": "red", "pass": False}},
        ],
    }
    raw = {"users": [], "match": {}, "events": [{"detail": {"type": "other"}, "game": game}]}
    data = await fetch_rating_data("123", AsyncMock(return_value=raw))
    for _ in range(2):
        games = select_games(data.games, easy=2, exclude_failed=True)
        assert [row.score for row in games[0].scores] == [10000, 10000]
        assert PlayerMatchStats(data.users[0], games).win_and_lose == (0, 0, 1)


@pytest.mark.asyncio
async def test_rating_excludes_failed_scores_without_discarding_the_opponent(monkeypatch):
    from importlib import import_module
    from unittest.mock import AsyncMock

    rating = import_module("nonebot_plugin_osubot.draw.rating")

    def game(i, red, blue, blue_passed):
        scores = [
            {"user_id": 1, "score": red, "match": {"team": "red", "pass": True}},
            {"user_id": 2, "score": blue, "match": {"team": "blue", "pass": blue_passed}},
        ]
        return {"detail": {"type": "other"}, "game": {"beatmap_id": i, "team_type": "team-vs", "scores": scores}}

    raw = {
        "match": {"name": "Test", "start_time": "2026-01-01T00:00:00Z"},
        "users": [],
        "events": [game(1, 10000, 20000, True), game(2, 12000, 1000, False)],
    }
    monkeypatch.setattr(rating, "api_info", AsyncMock(return_value=raw))
    monkeypatch.setattr(rating, "draw_rating_card", AsyncMock(return_value=b"img"))
    _, result = await rating.draw_rating("123", exclude_failed=True, return_data=True)
    assert (result["game_count"], result["red_wins"], result["blue_wins"]) == (2, 1, 1)
    red, blue = result["red_players"][0], result["blue_players"][0]
    assert (red["total_score"], red["played"], blue["total_score"], blue["played"]) == (22000, 2, 20000, 1)
