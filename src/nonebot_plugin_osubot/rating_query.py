"""Map classic matches and lazer rooms to the rounds used by every rating metric."""

from __future__ import annotations

import re
from dataclasses import dataclass, replace

from pydantic import BaseModel

from .schema.match import normalize_mods


def parse_rating_query(text: str, previous: str | None) -> tuple[str, dict]:
    options = {}
    match_id = None
    numbers = []
    text = re.sub(r"([,，])\s*", ",", text.lower().replace("：", ":"))
    text = re.sub(r"\s*=\s*", "=", text)
    text = re.sub(r":(?=[rf]\b)", " :", text)
    for word in text.split():
        if word.isdecimal():
            numbers.append(word)
        elif token := re.fullmatch(r"(m|match|mid|r|room|rid)=?(\d+)", word):
            if match_id:
                raise ValueError("请只指定一个比赛或房间编号")
            match_id = ("r" if token[1].startswith("r") else "") + token[2]
        elif token := re.fullmatch(r"(skip|ignore|warmup|ig)[=:]?(\d+)", word):
            options["skip" if token[1] in {"skip", "warmup"} else "ignore"] = int(token[2])
        elif token := re.fullmatch(r"(?:remove=|rm=|\[)(\d+(?:,\d+)*)\]?", word):
            options["remove"] = tuple(map(int, token[1].split(",")))
            if 0 in options["remove"]:
                raise ValueError("对局序号从 1 开始")
        elif token := re.fullmatch(r"(?:easy|ez|e)=?(\d+(?:\.\d+)?)[x×]?", word):
            options["easy"] = float(token[1])
            if not 0 < options["easy"] <= 10:
                raise ValueError("EZ 倍率应大于 0 且不超过 10")
        elif word in {":r", ":f"}:
            options["deduplicate" if word == ":r" else "exclude_failed"] = True
        else:
            raise ValueError("用法：/mra m123 skip=1 ignore=1 remove=3,5 或 /mra r123")
    match_id = match_id or (numbers.pop(0) if numbers else previous)
    if not match_id or not int(match_id.lstrip("r")):
        raise ValueError("请输入比赛/多人房 ID，例如：/mra 3985712")
    for name in ("skip", "ignore"):
        if numbers and name not in options:
            options[name] = int(numbers.pop(0))
    if numbers:
        raise ValueError("额外数字只支持跳过开头和末尾的局数")
    return match_id, options


class RatingUser(BaseModel):
    id: int
    username: str


@dataclass
class RatingScore:
    user_id: int
    score: int
    mods: list[str]
    match: dict[str, str]
    passed: bool


@dataclass
class RatingGame:
    beatmap_id: int
    team_type: str
    scores: list[RatingScore]


@dataclass
class RatingData:
    match: dict
    users: list[RatingUser]
    games: list[RatingGame]


async def fetch_rating_data(match_id: str, fetch) -> RatingData:
    room = match_id.startswith("r")
    number = match_id[1:] if room else match_id
    if not number.isdecimal():
        raise ValueError("比赛或房间编号应为正整数")
    base = "https://osu.ppy.sh/api/v2"
    url = f"{base}/rooms/{number}/events" if room else f"{base}/matches/{number}"
    data = await fetch("matches", url + "?limit=100" if room else url)
    users = {u["id"]: RatingUser.model_validate(u) for u in data["users"]}
    items = {i["id"]: i for i in data.get("playlist_items", [])}
    events = list(data["events"])
    first_id = data.get("first_event_id")
    while events and first_id is not None and events[0]["id"] > first_id:
        before = events[0]["id"]
        older = await fetch("matches", f"{url}?limit=100&before={before}")
        previous = [event for event in older["events"] if event["id"] < before]
        if not previous:
            break
        events[:0] = previous
        for item in older.get("playlist_items", []):
            items.setdefault(item["id"], item)
        for user in older["users"]:
            users.setdefault(user["id"], RatingUser.model_validate(user))
    if room:
        info = data["room"]
        header = {"name": info["name"], "start_time": info["starts_at"], "end_time": info.get("ends_at")}
        ids = dict.fromkeys(e.get("playlist_item_id") for e in events if e["event_type"] == "game_completed")
        rounds = [items[i] for i in ids if i in items]
    else:
        header = data["match"]
        rounds = [e["game"] for e in events if e.get("game") and e["detail"]["type"] == "other"]
    games = []
    for game in rounds:
        if not game.get("scores"):
            continue
        details = game.get("details") or {}
        teams = details.get("teams") or {}
        team_type = (
            game.get("team_type")
            or details.get("room_type")
            or header.get("type")
            or data.get("room", {}).get("type", "")
        )
        team_type = (
            "team-vs"
            if team_type.replace("-", "_").lower()
            in {"team_versus", "team_vs", "teamvs", "tag_team_vs", "tag_team_versus"}
            else "head-to-head"
        )
        scores = []
        for row in game["scores"]:
            uid = row["user_id"]
            match = row.get("match") or {}
            team = match.get("team") or teams.get(str(uid)) or "none"
            common = normalize_mods(game.get("required_mods") if room else game.get("mods"))
            mods = list(dict.fromkeys(common + normalize_mods(row.get("mods"))))
            points = row.get("total_score") if room else row.get("score")
            if points is None:
                continue
            scores.append(
                RatingScore(uid, points, mods, {"team": team.lower()}, row.get("passed", match.get("pass", True)))
            )
            if uid not in users:
                users[uid] = RatingUser(id=uid, username=str(uid))
        if scores:
            games.append(RatingGame(game["beatmap_id"], team_type, scores))
    return RatingData(header, list(users.values()), games)


def select_games(games, *, skip=0, ignore=0, remove=(), easy=1.0, deduplicate=False, exclude_failed=False):
    if deduplicate:
        last = {g.beatmap_id: i for i, g in enumerate(games)}
        games = [g for i, g in enumerate(games) if i == last[g.beatmap_id]]
    selected = []
    for i, game in enumerate(games, 1):
        if i <= skip or i > len(games) - ignore or i in remove:
            continue
        scores = [
            replace(score, score=round(score.score * easy)) if "EZ" in score.mods and easy != 1 else score
            for score in game.scores
            if not exclude_failed or score.passed
        ]
        if scores:
            selected.append(replace(game, scores=scores))
    return selected
