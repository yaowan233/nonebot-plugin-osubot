import math

from .schema.score import Mod, UnifiedScore, normalize_nightcore

DEFAULT_SPEED_CHANGE = {"DT": 1.5, "NC": 1.5, "HT": 0.75, "DC": 0.75}

mods_dic = {
    "CL": 0,
    "NO": 0,
    "NF": 1 << 0,
    "EZ": 1 << 1,
    "TD": 1 << 2,
    "HD": 1 << 3,
    "HR": 1 << 4,
    "SD": 1 << 5,
    "DT": 1 << 6,
    "RX": 1 << 7,
    "HT": 1 << 8,
    "NC": 1 << 9,
    "FL": 1 << 10,
    "AT": 1 << 11,
    "SO": 1 << 12,
    "RX2": 1 << 13,
    "PF": 1 << 14,
    "4K": 1 << 15,
    "5K": 1 << 16,
    "6K": 1 << 17,
    "7K": 1 << 18,
    "8K": 1 << 19,
    "FI": 1 << 20,
    "RD": 1 << 21,
    "Cinema": 1 << 22,
    "TG": 1 << 23,
    "9K": 1 << 24,
    "KC": 1 << 25,
    "1K": 1 << 26,
    "3K": 1 << 27,
    "2K": 1 << 28,
    "V2": 1 << 29,
    "MR": 1 << 30,
}


# Used only to distinguish a space-free command suffix from another bot's command.
COMPACT_MODS = frozenset(mods_dic) | frozenset(
    "NM FM AC AD AL AP AS BL BR BU CN CO CS DA DC DF DP DS FF FR GR HO IN "
    "MF MG MU NR NS OS RP SI SP SY TC TP TR WD WG WU".split()
)


def get_mods(mods: int) -> list[Mod]:
    # Avoid copying the dictionary by iterating directly and filtering
    result = [Mod(acronym=mod) for mod, bit in mods_dic.items() if mod not in ("CL", "NO") and mods & bit]
    return result + [Mod(acronym="CL")]


def gameplay_mods(mods: list[str]) -> set[str]:
    result = {name.upper() for name in mods} - {"CL", "NM", "NOMOD"}
    if "NC" in result:
        result.discard("DT")
    if "PF" in result:
        result.discard("SD")
    return result


def matches_mods(actual: list[str], operator: str, expected: list[str]) -> bool:
    active = gameplay_mods(actual)
    wanted = gameplay_mods(expected)
    if not wanted or wanted == {"FM"}:
        match = bool(active) if wanted else not active
        if operator in {"=", "==", "~", "~="}:
            return match
        if operator == "!=":
            return not match
        return (operator in {"<", "<="} if wanted else operator in {">", ">="}) and not match
    if operator == "!=":
        return active.isdisjoint(wanted)
    if operator == "==":
        return active == wanted
    if operator == ">":
        return active > wanted
    if operator == "<":
        return active < wanted
    if operator == "<=":
        return active <= wanted
    return wanted <= active


def get_mods_list(score_ls: list[UnifiedScore], mods: list[str], *, exact: bool = False) -> list[int]:
    if not mods:
        return list(range(len(score_ls)))
    return [
        i
        for i, score in enumerate(score_ls)
        if matches_mods([mod.acronym for mod in score.mods or []], "==" if exact else "=", mods)
    ]


def calc_mods(mods: list[Mod]) -> int:
    num = 0
    for mod in mods:
        num ^= mods_dic.get(mod.acronym, 0)
    return num


def clock_rate(mods: list[Mod]) -> float:
    """Return the single playback rate shared by difficulty, BPM and real-time windows."""
    default = 1.0
    for mod in normalize_nightcore(mods):
        if mod.acronym not in DEFAULT_SPEED_CHANGE:
            continue
        default = DEFAULT_SPEED_CHANGE[mod.acronym]
        if not getattr(mod, "settings", None):
            continue
        try:
            value = float(mod.settings.get("speed_change"))
        except (TypeError, ValueError):
            continue
        if math.isfinite(value) and value > 0:
            return value
    return default


def get_speed_change_label(mod: Mod) -> str | None:
    """Return a compact label only for a non-default speed-changing mod."""
    default = DEFAULT_SPEED_CHANGE.get(mod.acronym)
    if default is None or not mod.settings:
        return None
    rate = clock_rate([mod])
    if math.isclose(rate, default, abs_tol=1e-6):
        return None
    return f"{rate:.2f}×"


def get_speed_change_labels(mods: list[Mod]) -> dict[str, str]:
    """Collect visible speed labels, preserving DT settings when NC replaces DT."""
    labels = {mod.acronym: label for mod in normalize_nightcore(mods) if (label := get_speed_change_label(mod))}
    return labels
