from typing import Optional

from .utils import GM
from .schema import Beatmap
from .schema.score import Mod, UnifiedScore

OD0_MS = 80
OD10_MS = 20
AR0_MS = 1800
AR5_MS = 1200
AR10_MS = 450

OD_MS_STEP = (OD0_MS - OD10_MS) / 10
AR_MS_STEP1 = (AR0_MS - AR5_MS) / 5
AR_MS_STEP2 = (AR5_MS - AR10_MS) / 5


def modify_ar(base_ar, speed_mul, multiplier, *, clamp=True):
    ar = base_ar
    ar *= multiplier

    arms = AR0_MS - AR_MS_STEP1 * ar if ar < 5 else AR5_MS - AR_MS_STEP2 * (ar - 5)

    if clamp:
        arms = min(AR0_MS, max(AR10_MS, arms))
    arms /= speed_mul

    ar = (AR0_MS - arms) / AR_MS_STEP1 if arms > AR5_MS else 5 + (AR5_MS - arms) / AR_MS_STEP2
    return ar


def modify_od(base_od, speed_mul, multiplier, *, clamp=True):
    od = base_od
    od *= multiplier
    odms = OD0_MS - OD_MS_STEP * od
    if clamp:
        odms = min(OD0_MS, max(OD10_MS, odms))
    odms /= speed_mul
    od = (OD0_MS - odms) / OD_MS_STEP
    return od


def with_mods(mapinfo: Beatmap, scoreinfo: Optional[UnifiedScore], mods: list[Mod]):
    speed_mul = 1
    od_ar_hp_multiplier = 1
    adjusted_ar = False
    adjusted_od = False
    mode = GM[scoreinfo.ruleset_id] if scoreinfo else mapinfo.mode
    for mod in mods:
        if mod.acronym == "DA" and mod.settings:
            if mod.settings.get("circle_size") is not None:
                mapinfo.cs = mod.settings["circle_size"]
            if mod.settings.get("approach_rate") is not None:
                mapinfo.ar = mod.settings["approach_rate"]
                adjusted_ar = True
            if mod.settings.get("drain_rate") is not None:
                mapinfo.drain = mod.settings["drain_rate"]
            if mod.settings.get("overall_difficulty") is not None:
                mapinfo.accuracy = mod.settings["overall_difficulty"]
                adjusted_od = True
        if mod.acronym == "DT" or mod.acronym == "NC":
            speed_mul = 1.5
            if mod.settings and mod.settings.get("speed_change"):
                speed_mul = mod.settings["speed_change"]
            mapinfo.bpm *= speed_mul
            mapinfo.total_length /= speed_mul
        if mod.acronym in {"HT", "DC"}:
            speed_mul = 0.75
            if mod.settings and mod.settings.get("speed_change"):
                speed_mul = mod.settings["speed_change"]
            mapinfo.bpm *= speed_mul
            mapinfo.total_length /= speed_mul
        if mod.acronym == "HR":
            od_ar_hp_multiplier = 1.4
        if mod.acronym == "EZ":
            od_ar_hp_multiplier *= 0.5
    if mode == "mania":
        speed_mul = 1
    if mode not in ("mania", "taiko"):
        # DA supports extended values; only ordinary map stats use the 0–10 cap.
        mapinfo.ar = modify_ar(mapinfo.ar, speed_mul, od_ar_hp_multiplier, clamp=not adjusted_ar)
    if mode == "fruits":
        speed_mul = 1
    mapinfo.accuracy = modify_od(mapinfo.accuracy, speed_mul, od_ar_hp_multiplier, clamp=not adjusted_od)
    if mode not in ("mania", "taiko"):
        if Mod(acronym="HR") in mods:
            mapinfo.cs *= 1.3
        if Mod(acronym="EZ") in mods:
            mapinfo.cs *= 0.5
        mapinfo.cs = min(10.0, mapinfo.cs)
    mapinfo.drain *= od_ar_hp_multiplier
    mapinfo.drain = min(10.0, mapinfo.drain)
    return mapinfo
