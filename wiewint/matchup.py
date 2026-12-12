"""Who wins? Decides the winner of a hypothetical animal fight.

Usage:
    python matchup.py lion tiger                    # 1 vs 1
    python matchup.py --group bull elephant         # how many bulls vs 1 elephant?
    python matchup.py --group bull elephant --count 50   # 50 bulls vs 1 elephant

The model (our own take, not science):
    power = weight^(2/3)                 muscle force scales with cross-section ~ mass^(2/3)
          x (1 + 0.08 * weapons)         weapons: model score 0-10
          x (1 + 0.05 * armor)           armor: model score 0-10
          x (1 + speed / 200)            speed in km/h
          x (1 + bite / 20000)           bite force in N (null = 0)
    group = power x N^teamwork x scale_penalty
    scale_penalty: a much smaller animal can barely hurt a giant; below 5% of the
    opponent's weight the effective power per animal drops.
    arena (optional, MODEL SCORES): x1.25 on home turf (habitat); at the river semi-aquatic
    animals get x1.5 and land animals x0.8; semi-aquatic animals on land x0.85.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

DATA = Path(__file__).with_name("animals.json")
MAX_N = 1000          # search limit for the tipping point
CLOSE = 1.10          # power ratio below which we call it "close"

FACTORS = ("weight", "weapons", "armor", "speed", "bite", "arena")
ARENAS = ("savanna", "river", "jungle", "forest")
HOME, WATER, DRY_FEET, ON_LAND = 1.25, 1.5, 0.8, 0.85     # model scores, see the docstring
REASON_TEXT = {
    "weight": "it's heavier",
    "weapons": "it has deadlier weapons",
    "armor": "its thick hide protects it",
    "speed": "it's faster",
    "bite": "it bites harder",
    "arena": "the {arena} is its home turf",
}


class UnknownAnimal(ValueError):
    pass


def load_animals(path: Path = DATA) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)["animals"]


def find(animals: dict, key: str) -> dict:
    s = key.strip().lower()
    if s in animals:
        return animals[s]
    for k, d in animals.items():            # also accept names and plurals: "bulls"
        if s in (d["name"].lower(), d["plural"].lower()):
            return animals[k]
    raise UnknownAnimal(f"Unknown animal: {key!r}. Choose from: {', '.join(sorted(animals))}")


def arena_factor(d: dict, arena: str | None) -> float:
    if not arena:
        return 1.0
    aquatic = d.get("aquatic", False)
    if arena == "river":
        return WATER if aquatic else DRY_FEET
    return (HOME if d.get("habitat") == arena else 1.0) * (ON_LAND if aquatic else 1.0)


def factors(d: dict, arena: str | None = None) -> dict:
    return {
        "weight": d["weight_kg"] ** (2 / 3),
        "weapons": 1 + 0.08 * d["weapons"],
        "armor": 1 + 0.05 * d["armor"],
        "speed": 1 + d["speed_kmh"] / 200,
        "bite": 1 + (d["bite_N"] or 0) / 20000,
        "arena": arena_factor(d, arena),
    }


def power(d: dict, arena: str | None = None) -> float:
    return math.prod(factors(d, arena).values())


def scale_penalty(attacker: dict, defender: dict) -> float:
    ratio = attacker["weight_kg"] / defender["weight_kg"]
    return 1.0 if ratio >= 0.05 else math.sqrt(ratio / 0.05)


def group_power(d: dict, n: int, opponent: dict) -> float:
    return power(d) * n ** d["teamwork"] * scale_penalty(d, opponent)


def main_reason(winner: dict, loser: dict, arena: str | None = None) -> str:
    fw, fl = factors(winner, arena), factors(loser, arena)
    return max(FACTORS, key=lambda k: math.log(fw[k] / fl[k]))


def reason_text(factor: str, arena: str | None) -> str:
    if factor == "arena" and arena == "river":
        return "it's at home in the water"
    return REASON_TEXT[factor].format(arena=arena)


def duel(a: dict, b: dict, arena: str | None = None) -> dict:
    """1 vs 1, optionally in an arena (savanna, river, jungle, forest)."""
    pa, pb = power(a, arena), power(b, arena)
    if math.isclose(pa, pb, rel_tol=1e-9):
        return {
            "mode": "1v1", "winner": None, "loser": None, "number": 1.0,
            "reason": f"It's a draw: the {a['name'].lower()} and the {b['name'].lower()} are equally strong.",
            "power": {a["name"]: round(pa, 1), b["name"]: round(pb, 1)},
            "close": True, "arena": arena,
        }
    w, l = (a, b) if pa > pb else (b, a)
    margin = max(pa, pb) / min(pa, pb)
    factor = main_reason(w, l, arena)
    close = margin < CLOSE
    reason = f"{'Close call! ' if close else ''}The {w['name'].lower()} wins, mainly because {reason_text(factor, arena)}."
    return {
        "mode": "1v1",
        "winner": w["name"], "loser": l["name"],
        "number": round(margin, 2),          # power ratio winner/loser
        "reason": reason, "factor": factor, "close": close, "arena": arena,
        "power": {a["name"]: round(pa, 1), b["name"]: round(pb, 1)},
    }


def tipping_point(group: dict, single: dict, max_n: int = MAX_N) -> int | None:
    """Smallest N for which N x group is stronger than 1 x single (binary search).
    None if even max_n is not enough."""
    target = power(single)
    if group_power(group, max_n, single) <= target:
        return None
    lo, hi = 1, max_n                       # group power rises monotonically with N
    while lo < hi:
        mid = (lo + hi) // 2
        if group_power(group, mid, single) > target:
            hi = mid
        else:
            lo = mid + 1
    return lo


def steps(n: int) -> list[int]:
    """Rising counts for the video, ending at the tipping point."""
    candidates = [1, 2, 3, 5, 10, 20, 50, 100, 200, 500, 1000]
    return [k for k in candidates if k < n][-4:] + [n]


def group_duel(group: dict, single: dict, count: int | None = None) -> dict:
    """1 vs N. Without a count: find the tipping point."""
    n = tipping_point(group, single)
    g, s = group["plural"].lower(), single["name"].lower()
    base = {"mode": "1vN", "group": group["name"], "single": single["name"]}
    if count is not None:
        wins = group_power(group, count, single) > power(single)
        w, l = (group, single) if wins else (single, group)
        reason = f"{count} {g} beat 1 {s}." if wins else f"1 {s} beats {count} {g}."
        return base | {"winner": w["name"], "loser": l["name"], "number": count,
                       "tipping_point": n, "reason": reason}
    if n is None:
        return base | {
            "winner": single["name"], "loser": group["name"], "number": None,
            "tipping_point": None, "steps": [],
            "reason": f"Not even {MAX_N} {g} can beat 1 {s}: they're too small to really hurt it.",
        }
    if n == 1:
        reason = f"1 {group['name'].lower()} already beats 1 {s}."
    else:
        reason = f"It takes {n} {g} to beat 1 {s}; with {n - 1} they still lose."
    return base | {"winner": group["name"], "loser": single["name"], "number": n,
                   "tipping_point": n, "steps": steps(n), "reason": reason}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Who wins?")
    p.add_argument("animal_a")
    p.add_argument("animal_b")
    p.add_argument("--group", action="store_true", help="1 vs N: how many A vs 1 B?")
    p.add_argument("--count", type=int, help="with --group: test a fixed count")
    args = p.parse_args(argv)
    animals = load_animals()
    try:
        a, b = find(animals, args.animal_a), find(animals, args.animal_b)
    except UnknownAnimal as e:
        print(json.dumps({"error": str(e)}), file=sys.stderr)
        return 2
    res = group_duel(a, b, args.count) if args.group else duel(a, b)
    print(json.dumps(res, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
