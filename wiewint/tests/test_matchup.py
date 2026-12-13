import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import matchup as m  # noqa: E402

ANIMALS = m.load_animals()
FIELDS = {"name", "plural", "color", "weight_kg", "speed_kmh", "bite_N",
          "weapons", "armor", "teamwork", "uncertain", "sources"}


# --- database ---------------------------------------------------------------
@pytest.mark.parametrize("key", sorted(ANIMALS))
def test_animal_complete_with_source(key):
    d = ANIMALS[key]
    assert FIELDS <= d.keys()
    assert d["sources"], "every animal has at least one source"
    assert set(d["uncertain"]) <= FIELDS, "uncertain may only name existing fields"
    assert d["weight_kg"] > 0 and d["speed_kmh"] > 0
    assert 0 <= d["weapons"] <= 10 and 0 <= d["armor"] <= 10
    assert 0 < d["teamwork"] <= 1
    assert d["bite_N"] is None or d["bite_N"] > 0


def test_about_ten_animals():
    assert 8 <= len(ANIMALS) <= 15


# --- 1 vs 1 -------------------------------------------------------------------
def test_duel_symmetric():
    for a in ANIMALS:
        for b in ANIMALS:
            if a == b:
                continue
            assert m.duel(ANIMALS[a], ANIMALS[b])["winner"] == m.duel(ANIMALS[b], ANIMALS[a])["winner"]


def test_same_animal_draw():
    assert m.duel(ANIMALS["lion"], ANIMALS["lion"])["winner"] is None


def test_elephant_beats_lion_by_weight():
    r = m.duel(ANIMALS["lion"], ANIMALS["elephant"])
    assert r["winner"] == "Elephant"
    assert r["factor"] == "weight"


def test_reason_english_without_disclaimer():
    r = m.duel(ANIMALS["lion"], ANIMALS["tiger"])
    assert set(r) >= {"winner", "number", "reason"}
    assert "model" not in r["reason"].lower()
    assert r["reason"].endswith(".") and "wins" in r["reason"]


# --- 1 vs N -------------------------------------------------------------------
def test_tipping_point_is_minimal():
    group, single = ANIMALS["bull"], ANIMALS["elephant"]
    n = m.tipping_point(group, single)
    assert n is not None and n > 1
    assert m.group_power(group, n, single) > m.power(single)
    assert m.group_power(group, n - 1, single) <= m.power(single)


def test_tipping_point_brute_force_all_pairs():
    for a in ANIMALS.values():
        for b in ANIMALS.values():
            n = m.tipping_point(a, b, max_n=300)
            brute = next((k for k in range(1, 301) if m.group_power(a, k, b) > m.power(b)), None)
            assert n == brute


def test_group_less_than_n_times_as_strong():
    w = ANIMALS["wolf"]
    assert m.group_power(w, 10, w) < 10 * m.power(w)


def test_no_tipping_point_if_too_small():
    tiny = dict(ANIMALS["wolf"], weight_kg=0.01, teamwork=0.1)
    r = m.group_duel(tiny, ANIMALS["elephant"])
    assert r["number"] is None and r["winner"] == "Elephant"


def test_steps_end_at_tipping_point():
    r = m.group_duel(ANIMALS["bull"], ANIMALS["elephant"])
    assert r["steps"][-1] == r["number"]
    assert r["steps"] == sorted(r["steps"])


def test_fixed_count_consistent_with_tipping_point():
    group, single = ANIMALS["wolf"], ANIMALS["grizzly"]
    n = m.tipping_point(group, single)
    assert m.group_duel(group, single, n)["winner"] == "Wolf"
    assert m.group_duel(group, single, n - 1)["winner"] == "Grizzly"


# --- CLI ----------------------------------------------------------------------
def test_cli_json(capsys):
    assert m.main(["lion", "tiger"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["winner"] in {"Lion", "Tiger"}


def test_cli_plural_and_group(capsys):
    assert m.main(["bulls", "elephant", "--group"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["mode"] == "1vN" and isinstance(out["number"], int)


def test_cli_unknown_animal():
    assert m.main(["unicorn", "lion"]) == 2
