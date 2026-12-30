from types import SimpleNamespace


def test_game_mods_accept_strings_dicts_and_objects(after_nonebot_init):
    from nonebot_plugin_osubot.schema.match import Game

    game = Game.model_validate(
        {
            "beatmap_id": 123,
            "beatmap": {"id": 123},
            "scores": [],
            "team_type": "head-to-head",
            "mods": ["HD", {"acronym": "DT"}, SimpleNamespace(acronym="HR")],
            "unknown": "ignored",
        }
    )
    assert game.mods == ["HD", "DT", "HR"]
    assert "unknown" not in game.model_dump()


def test_draw_team_keeps_extra_fields(after_nonebot_init):
    from nonebot_plugin_osubot.schema.draw_info import Team

    team = Team.model_validate({"name": "team", "id": 42})
    assert team.model_dump()["id"] == 42
