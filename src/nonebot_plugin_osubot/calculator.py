"""Project adapter for the osu-tools decoder and official ruleset calculators."""

import json
import threading
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from nonebot.log import logger
from osu_tools import OsuCalculator

from .beatmap_validation import validate_beatmap


@dataclass(frozen=True)
class MapAttributes:
    mode: int
    cs: float
    ar: float
    od: float
    hp: float
    bpm: float
    n_objects: int
    n_circles: int
    n_sliders: int
    n_spinners: int
    n_holds: int
    radius: float | None = None
    preempt_ms: float | None = None
    great_window_ms: float | None = None


class CachedOsuCalculator(OsuCalculator):
    """Keep .NET objects serialized and include mod settings in cache identities."""

    def __init__(self):
        self._calculation_lock = threading.RLock()
        self._reading_at: float | None = None
        self._include_map_attributes = False
        # osu-tools reuses the prepared .NET objects for each file revision and mod configuration.
        self._mania_playable = lru_cache(maxsize=16)(
            lambda working, mods: working.GetPlayableBeatmap(self.rulesets[3].RulesetInfo, mods)
        )
        self._score_attributes = lru_cache(maxsize=16)(self._playable_attributes)
        super().__init__(prepared_cache_size=128, max_workers=1)

    def calculate_many(self, requests, *, reading_at: float | None = None, include_map_attributes: bool = False):
        requests = list(requests)
        checked = set()
        for request in requests:
            path = self._get_request_value(request, "file_path", None)
            mode = int(self._get_request_value(request, "mode", 0))
            if path and (str(path), mode) not in checked:
                validate_beatmap(path, mode)
                checked.add((str(path), mode))
        with self._calculation_lock:
            # Only the highlighted map result needs the extra standard-mode calculation.
            self._reading_at = reading_at
            self._include_map_attributes = include_map_attributes
            try:
                results = super().calculate_many(requests)
            finally:
                self._reading_at = None
                self._include_map_attributes = False
            for result in results:
                if not result.is_success:
                    raise ValueError(result.error)
            return results

    def _load_working_beatmap(self, abs_path, ruleset):
        if ruleset != self.rulesets[3]:
            return super()._load_working_beatmap(abs_path, ruleset)
        # Keep the source chart until GetPlayableBeatmap can apply key mods.
        # Converting before mods creates columns outside the requested layout.
        stream = self.FileStream(abs_path, self.FileMode.Open, self.FileAccess.Read, self.FileShare.Read)
        try:
            reader = self.LineBufferedReader(stream)
            try:
                beatmap = self.LegacyBeatmapDecoder().Decode(reader)
            finally:
                reader.Dispose()
        finally:
            stream.Dispose()
        return beatmap, self.FlatWorkingBeatmap(beatmap), beatmap.BeatmapInfo.Ruleset.OnlineID

    def _filter_mods_for_converted_mania(self, mods):
        # osu-tools-py removes key mods here. The native converter needs them
        # to build the same playable objects as the keys shown on the card.
        return mods

    def _mods_cache_key(self, mods):
        return tuple(
            json.dumps(
                {
                    "acronym": self._get_mod_acronym(mod),
                    "settings": (mod.get("settings") if isinstance(mod, dict) else getattr(mod, "settings", None)),
                },
                sort_keys=True,
            )
            for mod in (mods or [])
        )

    def _parse_mods(self, mod_list, ruleset):
        parsed = super()._parse_mods(mod_list, ruleset)
        for source in mod_list or []:
            settings = source.get("settings") if isinstance(source, dict) else getattr(source, "settings", None)
            if not settings:
                continue
            acronym = self._get_mod_acronym(source)
            target = next((m for m in parsed if str(m.Acronym).upper() == acronym.upper()), None)
            if target is None:
                raise ValueError(f"不支持 Mod 参数：{acronym}")
            for name, value in settings.items():
                if value is None:
                    continue
                prop = "".join(part.title() for part in name.split("_"))
                bindable = getattr(target, prop, None)
                if bindable is None or not hasattr(bindable, "Value"):
                    raise ValueError(f"不支持 Mod 参数：{acronym}.{name}")
                bindable.Value = value
        return parsed

    def _calculate_prepared(self, **kwargs):
        if kwargs["mode"] == 3:
            kwargs["beatmap"] = self._mania_playable(kwargs["working_beatmap"], kwargs["csharp_mods"])
        result = super()._calculate_prepared(**kwargs)
        result.pp_difficulty = 0.0
        result.pp_reading = 0.0
        if self._include_map_attributes:
            try:
                result.map_attributes = self._score_attributes(
                    kwargs["mode"], kwargs["beatmap"], kwargs["working_beatmap"], kwargs["csharp_mods"]
                )
            except Exception as exc:
                logger.debug("成绩图物件参数不可用: {}", exc)
        if kwargs["mode"] not in {1, 3} and not (kwargs["mode"] == 0 and kwargs["acc"] == self._reading_at):
            return result
        # The public wrapper omits Difficulty and Reading. Reuse the same
        # ruleset, prepared difficulty and generated hit statistics.
        score = self.ScoreInfo()
        score.Ruleset = kwargs["ruleset"].RulesetInfo
        score.BeatmapInfo = kwargs["working_beatmap"].BeatmapInfo
        score.Mods = kwargs["csharp_mods"].ToArray()
        score.Accuracy = kwargs["acc"] / 100
        score.MaxCombo = kwargs["combo"] if kwargs["combo"] is not None else result.max_combo
        score.LegacyTotalScore = kwargs["legacy_total_score"] or 0
        for name, count in result.stats_used.items():
            if count > 0:
                score.Statistics[getattr(self.HitResult, name)] = count
        attributes = kwargs["ruleset"].CreatePerformanceCalculator().Calculate(score, kwargs["diff_attr"])
        result.pp_difficulty = float(getattr(attributes, "Difficulty", 0.0))
        result.pp_reading = float(getattr(attributes, "Reading", 0.0))
        result.effective_miss_count = getattr(attributes, "EffectiveMissCount", None)
        return result

    def map_attributes(self, path, mode, mods=()):
        validate_beatmap(path, mode)
        with self._calculation_lock:
            ruleset = self.rulesets[mode]
            beatmap, working, _ = self._load_working_beatmap(str(Path(path).resolve()), ruleset)
            return self._playable_attributes(mode, beatmap, working, self._parse_mods(list(mods), ruleset))

    def _playable_attributes(self, mode, beatmap, working, mods):
        playable = (
            self._mania_playable(working, mods)
            if mode == 3
            else working.GetPlayableBeatmap(self.rulesets[mode].RulesetInfo, mods)
        )
        # Read the modded ruleset's actual geometry and Great window before
        # clock scaling. Spinners, drum rolls and banana showers have no such window.
        names = []
        sample = None
        for obj in playable.HitObjects:
            name = str(obj.GetType().Name)
            names.append(name)
            if sample is not None:
                continue
            if name == "Slider":
                sample = obj.HeadCircle
            elif name == "HoldNote":
                sample = obj.Head
            elif name in {"HitCircle", "Hit", "Fruit", "JuiceStream", "Note"}:
                sample = obj
        radius = getattr(sample, "Radius", None)
        if mode == 2 and sample is not None:
            radius = sample.OBJECT_RADIUS * sample.Scale
        windows = getattr(sample, "HitWindows", None)
        great = windows.WindowFor(self.HitResult.Great) if windows is not None and mode != 2 else None
        holds = names.count("HoldNote")
        circles = sum(name in {"HitCircle", "Hit", "Fruit", "Note"} for name in names)
        sliders = sum(name in {"Slider", "DrumRoll", "JuiceStream"} for name in names)
        difficulty = playable.Difficulty if mode == 3 else beatmap.Difficulty
        return MapAttributes(
            mode,
            float(
                playable.GetType().GetProperty("TotalColumns").GetValue(playable)
                if mode == 3
                else difficulty.CircleSize
            ),
            float(difficulty.ApproachRate),
            float(difficulty.OverallDifficulty),
            float(difficulty.DrainRate),
            60000.0 / beatmap.GetMostCommonBeatLength(),
            len(names),
            circles,
            sliders,
            len(names) - circles - sliders - holds,
            holds,
            radius,
            getattr(sample, "TimePreempt", None),
            great or None,
        )

    def stars(self, path, mode, mods):
        validate_beatmap(path, mode)
        with self._calculation_lock:
            ruleset = self.rulesets[mode]
            _, working, _ = self._load_working_beatmap(str(Path(path).resolve()), ruleset)
            return float(
                ruleset.CreateDifficultyCalculator(working).Calculate(self._parse_mods(mods, ruleset)).StarRating
            )
