"""The Animal World Cup: an 8-animal knockout tournament, one Short per match.

    python3 tournament.py                 # print the bracket and every result
    python3 tournament.py --storyboard 1  # key frames of match 1 (for approval)
    python3 tournament.py --render 1      # render match 1 (1..7); --render all for every match

Seeding follows matchup.power (1 v 8, 4 v 5 | 2 v 7, 3 v 6), so the strongest meet late.
Each video ends on the bracket with the next match: a reason to follow the channel.
"""
from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import matchup  # noqa: E402
import photos  # noqa: E402

NAME = "ANIMAL WORLD CUP"
# preferred line-up; the last slot takes the first reserve that has all three photos
CORE = ["elephant", "hippo", "crocodile", "grizzly", "tiger", "lion", "wolf"]
RESERVES = ["gorilla", "rhino", "bull"]

# ring names for the commentator (flavour text, not stats)
NICKNAMES = {
    "lion": "the King of the Jungle",
    "tiger": "the Striped Assassin",
    "elephant": "the Walking Earthquake",
    "hippo": "the River Tank",
    "grizzly": "the Mountain Crusher",
    "crocodile": "the Iron Jaws",
    "wolf": "the Lone Hunter",
    "gorilla": "the Silverback",
    "rhino": "the Armored Truck",
    "bull": "the Raging Horns",
}
# arena per match number (announced on the bracket): home turf can flip a fight
ARENA = {1: "forest", 2: "jungle", 3: "jungle", 4: "savanna", 5: "forest", 6: "river", 7: "river"}
# two signature moves per animal for the battle text box (flavour text)
MOVES = {
    "lion": ("Mane Charge", "Paw Smash"), "tiger": ("Pounce", "Stripe Slash"),
    "elephant": ("Tusk Quake", "Trunk Slam"), "hippo": ("Jaw Crush", "River Rampage"),
    "grizzly": ("Claw Swipe", "Bear Slam"), "crocodile": ("Ambush Bite", "Death Roll"),
    "wolf": ("Fang Rush", "Hunt Dash"), "gorilla": ("Chest Pound", "Silverback Smash"),
    "rhino": ("Horn Ram", "Armor Charge"), "bull": ("Horn Charge", "Stampede"),
}
ROUND_NAMES = {0: "QUARTER-FINAL", 1: "SEMI-FINAL", 2: "FINAL"}
SPOKEN_ROUND = {0: "quarter-final", 1: "semi-final", 2: "final"}


@dataclass
class Match:
    number: int          # 1..7, the order the videos are posted in
    stage: int           # 0 quarter-final, 1 semi-final, 2 final
    index: int           # index within the stage (0-based)
    a: str               # red corner (better seed)
    b: str               # blue corner
    winner: str
    result: dict
    arena: str | None = None

    @property
    def title(self) -> str:
        return ROUND_NAMES[self.stage] + ("" if self.stage == 2 else f" {self.index + 1}")

    @property
    def spoken_title(self) -> str:
        return SPOKEN_ROUND[self.stage] + ("" if self.stage == 2 else f" {self.index + 1}")


def has_photos(sp: str) -> bool:
    return all(photos.path(sp, i).exists() and (photos.DIR / "cut" / f"{sp}_{i}.png").exists() for i in range(3))


def lineup() -> list[str]:
    extra = next((r for r in RESERVES if has_photos(r)), None)
    if extra is None:
        raise SystemExit("no 8th animal with photos yet: run photos.py fetch gorilla (or rhino/bull)")
    return CORE + [extra]


def seeds(animals: list[str]) -> list[str]:
    db = matchup.load_animals()
    return sorted(animals, key=lambda k: -matchup.power(db[k]))


def bracket(animals: list[str] | None = None) -> list[Match]:
    db = matchup.load_animals()
    s = seeds(animals or lineup())
    pairs = [(s[0], s[7]), (s[3], s[4]), (s[1], s[6]), (s[2], s[5])]
    matches, stage_players, number = [], pairs, 1
    for stage in range(3):
        winners = []
        for i, (a, b) in enumerate(stage_players):
            r = matchup.duel(db[a], db[b], ARENA[number])
            w = a if r["winner"] == db[a]["name"] else b
            matches.append(Match(number, stage, i, a, b, w, r, ARENA[number]))
            winners.append(w)
            number += 1
        stage_players = [(winners[k], winners[k + 1]) for k in range(0, len(winners) - 1, 2)]
    return matches


def next_match(matches: list[Match], m: Match) -> Match | None:
    return matches[m.number] if m.number < len(matches) else None


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--storyboard", type=int, metavar="N")
    ap.add_argument("--render", metavar="N|all")
    ap.add_argument("--no-voice", action="store_true")
    args = ap.parse_args(argv)
    ms = bracket()
    if args.storyboard or args.render:
        import montage
        todo = ([args.storyboard] if args.storyboard else
                range(1, 8) if args.render == "all" else [int(args.render)])
        for n in todo:
            montage.make_match(ms, ms[n - 1], storyboard_only=bool(args.storyboard), no_voice=args.no_voice)
        return
    for m in ms:
        print(f"{m.number}. {m.title:<16} {m.arena:<8} {m.a:>9} vs {m.b:<9} -> {m.winner}   ({m.result['reason']})")


if __name__ == "__main__":
    main()
