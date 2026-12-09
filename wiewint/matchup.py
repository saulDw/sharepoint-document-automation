"""Wie wint? Bepaalt de winnaar van een hypothetisch dierenduel volgens ons model.

Gebruik:
    python matchup.py leeuw tijger            # 1 tegen 1
    python matchup.py --groep stier olifant   # hoeveel stieren tegen 1 olifant?
    python matchup.py --groep stier olifant --aantal 50   # 50 stieren tegen 1 olifant

Het model (aannames, geen wetenschap):
    kracht = gewicht^(2/3)                 spierkracht schaalt met doorsnede ~ massa^(2/3)
           x (1 + 0.08 * wapens)           wapens: modelscore 0-10
           x (1 + 0.05 * pantser)          pantser: modelscore 0-10
           x (1 + snelheid / 200)          snelheid in km/u
           x (1 + bijtkracht / 20000)      bijtkracht in N (null = 0)
    groep  = kracht x N^samenwerking x schaalstraf
    schaalstraf: een veel kleiner dier kan een reus nauwelijks deren; onder 5% van
    het gewicht van de tegenstander daalt de effectieve kracht per dier.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

DATA = Path(__file__).with_name("animals.json")
MAX_N = 1000          # zoekgrens voor het kantelpunt
NIPT = 1.10           # krachtverhouding waaronder we "nipt" zeggen
DISCLAIMER = "volgens ons model"

FACTOREN = ("gewicht", "wapens", "pantser", "snelheid", "bijtkracht")
REDEN_TEKST = {
    "gewicht": "zwaarder is",
    "wapens": "gevaarlijkere wapens heeft",
    "pantser": "een dikkere huid of pantser heeft",
    "snelheid": "sneller is",
    "bijtkracht": "harder bijt",
}


class OnbekendDier(ValueError):
    pass


def laad_dieren(pad: Path = DATA) -> dict:
    with open(pad, encoding="utf-8") as f:
        return json.load(f)["dieren"]


def zoek(dieren: dict, sleutel: str) -> dict:
    s = sleutel.strip().lower()
    if s in dieren:
        return dieren[s]
    for k, d in dieren.items():            # ook meervoud accepteren: "stieren"
        if d["meervoud"].lower() == s:
            return dieren[k]
    raise OnbekendDier(f"Onbekend dier: {sleutel!r}. Kies uit: {', '.join(sorted(dieren))}")


def lidwoord(d: dict) -> str:
    return d.get("lidwoord", "de")


def factoren(d: dict) -> dict:
    return {
        "gewicht": d["gewicht_kg"] ** (2 / 3),
        "wapens": 1 + 0.08 * d["wapens"],
        "pantser": 1 + 0.05 * d["pantser"],
        "snelheid": 1 + d["snelheid_kmh"] / 200,
        "bijtkracht": 1 + (d["bijtkracht_N"] or 0) / 20000,
    }


def kracht(d: dict) -> float:
    return math.prod(factoren(d).values())


def schaalstraf(aanvaller: dict, verdediger: dict) -> float:
    ratio = aanvaller["gewicht_kg"] / verdediger["gewicht_kg"]
    return 1.0 if ratio >= 0.05 else math.sqrt(ratio / 0.05)


def groepskracht(d: dict, n: int, tegen: dict) -> float:
    return kracht(d) * n ** d["samenwerking"] * schaalstraf(d, tegen)


def belangrijkste_reden(winnaar: dict, verliezer: dict) -> str:
    fw, fv = factoren(winnaar), factoren(verliezer)
    return max(FACTOREN, key=lambda k: math.log(fw[k] / fv[k]))


def duel(a: dict, b: dict) -> dict:
    """1 tegen 1."""
    ka, kb = kracht(a), kracht(b)
    if math.isclose(ka, kb, rel_tol=1e-9):
        return {
            "modus": "1v1", "winnaar": None, "verliezer": None, "getal": 1.0,
            "reden": f"Gelijkspel {DISCLAIMER}: {a['naam']} en {b['naam']} zijn even sterk.",
            "kracht": {a["naam"]: round(ka, 1), b["naam"]: round(kb, 1)},
            "nipt": True, "disclaimer": DISCLAIMER,
        }
    w, v = (a, b) if ka > kb else (b, a)
    marge = max(ka, kb) / min(ka, kb)
    factor = belangrijkste_reden(w, v)
    nipt = marge < NIPT
    reden = (f"{'Nipt! ' if nipt else ''}{DISCLAIMER.capitalize()} wint {lidwoord(w)} {w['naam'].lower()}, "
             f"vooral omdat {'het' if lidwoord(w) == 'het' else 'hij'} {REDEN_TEKST[factor]}.")
    return {
        "modus": "1v1",
        "winnaar": w["naam"], "verliezer": v["naam"],
        "getal": round(marge, 2),           # krachtverhouding winnaar/verliezer
        "reden": reden, "factor": factor, "nipt": nipt,
        "kracht": {a["naam"]: round(ka, 1), b["naam"]: round(kb, 1)},
        "disclaimer": DISCLAIMER,
    }


def kantelpunt(groep: dict, eenling: dict, max_n: int = MAX_N) -> int | None:
    """Kleinste N waarvoor N x groep sterker is dan 1 x eenling (binary search).
    None als het zelfs met max_n niet lukt."""
    doel = kracht(eenling)
    if groepskracht(groep, max_n, eenling) <= doel:
        return None
    lo, hi = 1, max_n                       # groepskracht stijgt monotoon in N
    while lo < hi:
        mid = (lo + hi) // 2
        if groepskracht(groep, mid, eenling) > doel:
            hi = mid
        else:
            lo = mid + 1
    return lo


def stappen(n: int) -> list[int]:
    """Oplopende aantallen voor de video, eindigend op het kantelpunt."""
    kandidaten = [1, 2, 3, 5, 10, 20, 50, 100, 200, 500, 1000]
    return [k for k in kandidaten if k < n][-4:] + [n]


def groepsduel(groep: dict, eenling: dict, aantal: int | None = None) -> dict:
    """1 tegen N. Zonder aantal: zoek het kantelpunt."""
    n = kantelpunt(groep, eenling)
    basis = {"modus": "1vN", "groep": groep["naam"], "eenling": eenling["naam"],
             "disclaimer": DISCLAIMER}
    if aantal is not None:
        wint = groepskracht(groep, aantal, eenling) > kracht(eenling)
        w, v = (groep, eenling) if wint else (eenling, groep)
        reden = (f"{DISCLAIMER.capitalize()} winnen {aantal} {groep['meervoud']} van 1 {eenling['naam'].lower()}"
                 if wint else
                 f"{DISCLAIMER.capitalize()} wint 1 {eenling['naam'].lower()} van {aantal} {groep['meervoud']}")
        return basis | {"winnaar": w["naam"], "verliezer": v["naam"], "getal": aantal,
                        "kantelpunt": n, "reden": reden + "."}
    if n is None:
        return basis | {
            "winnaar": eenling["naam"], "verliezer": groep["naam"], "getal": None,
            "kantelpunt": None, "stappen": [],
            "reden": (f"{DISCLAIMER.capitalize()} winnen zelfs {MAX_N} {groep['meervoud']} niet van 1 "
                      f"{eenling['naam'].lower()}: ze zijn te klein om hem echt te deren."),
        }
    if n == 1:
        reden = f"{DISCLAIMER.capitalize()} wint 1 {groep['naam'].lower()} al van 1 {eenling['naam'].lower()}."
    else:
        reden = (f"{DISCLAIMER.capitalize()} heb je {n} {groep['meervoud']} nodig om 1 "
                 f"{eenling['naam'].lower()} te verslaan; met {n - 1} verliezen ze nog.")
    return basis | {"winnaar": groep["naam"], "verliezer": eenling["naam"], "getal": n,
                    "kantelpunt": n, "stappen": stappen(n), "reden": reden}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Wie wint? (volgens ons model)")
    p.add_argument("dier_a")
    p.add_argument("dier_b")
    p.add_argument("--groep", action="store_true", help="1 tegen N: hoeveel A tegen 1 B?")
    p.add_argument("--aantal", type=int, help="met --groep: test een vast aantal")
    args = p.parse_args(argv)
    dieren = laad_dieren()
    try:
        a, b = zoek(dieren, args.dier_a), zoek(dieren, args.dier_b)
    except OnbekendDier as e:
        print(json.dumps({"fout": str(e)}, ensure_ascii=False), file=sys.stderr)
        return 2
    res = groepsduel(a, b, args.aantal) if args.groep else duel(a, b)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
