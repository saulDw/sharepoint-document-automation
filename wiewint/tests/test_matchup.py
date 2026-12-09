import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import matchup as m  # noqa: E402

DIEREN = m.laad_dieren()
VELDEN = {"naam", "meervoud", "kleur", "gewicht_kg", "snelheid_kmh", "bijtkracht_N",
          "wapens", "pantser", "samenwerking", "onzeker", "bronnen"}


# --- database ---------------------------------------------------------------
@pytest.mark.parametrize("sleutel", sorted(DIEREN))
def test_dier_volledig_en_met_bron(sleutel):
    d = DIEREN[sleutel]
    assert VELDEN <= d.keys()
    assert d["bronnen"], "elk dier heeft minstens één bron"
    assert set(d["onzeker"]) <= VELDEN, "onzeker mag alleen bestaande velden noemen"
    assert d["gewicht_kg"] > 0 and d["snelheid_kmh"] > 0
    assert 0 <= d["wapens"] <= 10 and 0 <= d["pantser"] <= 10
    assert 0 < d["samenwerking"] <= 1
    assert d["bijtkracht_N"] is None or d["bijtkracht_N"] > 0


def test_ongeveer_tien_dieren():
    assert 8 <= len(DIEREN) <= 15


# --- 1 tegen 1 --------------------------------------------------------------
def test_duel_symmetrisch():
    for a in DIEREN:
        for b in DIEREN:
            if a == b:
                continue
            r1 = m.duel(DIEREN[a], DIEREN[b])
            r2 = m.duel(DIEREN[b], DIEREN[a])
            assert r1["winnaar"] == r2["winnaar"]


def test_zelfde_dier_gelijkspel():
    r = m.duel(DIEREN["leeuw"], DIEREN["leeuw"])
    assert r["winnaar"] is None


def test_olifant_wint_van_leeuw_door_gewicht():
    r = m.duel(DIEREN["leeuw"], DIEREN["olifant"])
    assert r["winnaar"] == "Olifant"
    assert r["factor"] == "gewicht"


def test_reden_zegt_volgens_ons_model():
    r = m.duel(DIEREN["leeuw"], DIEREN["tijger"])
    assert "volgens ons model" in r["reden"].lower()
    assert set(r) >= {"winnaar", "getal", "reden"}


# --- 1 tegen N --------------------------------------------------------------
def test_kantelpunt_is_minimaal():
    groep, een = DIEREN["stier"], DIEREN["olifant"]
    n = m.kantelpunt(groep, een)
    assert n is not None and n > 1
    assert m.groepskracht(groep, n, een) > m.kracht(een)
    assert m.groepskracht(groep, n - 1, een) <= m.kracht(een)


def test_kantelpunt_brute_force_alle_paren():
    for a in DIEREN.values():
        for b in DIEREN.values():
            n = m.kantelpunt(a, b, max_n=300)
            brute = next((k for k in range(1, 301)
                          if m.groepskracht(a, k, b) > m.kracht(b)), None)
            assert n == brute


def test_groep_minder_dan_n_keer_zo_sterk():
    w = DIEREN["wolf"]
    assert m.groepskracht(w, 10, w) < 10 * m.kracht(w)


def test_geen_kantelpunt_als_te_klein():
    klein = dict(DIEREN["wolf"], gewicht_kg=0.01, samenwerking=0.1)
    r = m.groepsduel(klein, DIEREN["olifant"])
    assert r["getal"] is None and r["winnaar"] == "Olifant"


def test_stappen_eindigen_op_kantelpunt():
    r = m.groepsduel(DIEREN["stier"], DIEREN["olifant"])
    assert r["stappen"][-1] == r["getal"]
    assert r["stappen"] == sorted(r["stappen"])


def test_vast_aantal_consistent_met_kantelpunt():
    groep, een = DIEREN["wolf"], DIEREN["grizzlybeer"]
    n = m.kantelpunt(groep, een)
    assert m.groepsduel(groep, een, n)["winnaar"] == "Wolf"
    assert m.groepsduel(groep, een, n - 1)["winnaar"] == "Grizzlybeer"


# --- CLI ----------------------------------------------------------------------
def test_cli_json(capsys):
    assert m.main(["leeuw", "tijger"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["winnaar"] in {"Leeuw", "Tijger"}


def test_cli_meervoud_en_groep(capsys):
    assert m.main(["stieren", "olifant", "--groep"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["modus"] == "1vN" and isinstance(out["getal"], int)


def test_cli_onbekend_dier():
    assert m.main(["eenhoorn", "leeuw"]) == 2
