import matchup
import rematch


def test_the_script_names_the_winner_of_the_new_arena():
    d, db = rematch.load(), matchup.load_animals()
    r = matchup.duel(db[d["a"]], db[d["b"]], d["arena"])
    assert r["winner"].lower() in d["result"].split("!")[0].lower()
    assert r["number"] > 1.5                         # no winner that only the arena makes


def test_numbers_match_the_animal_data():
    d, db = rematch.load(), matchup.load_animals()
    tags = " ".join(s["tag"] for s in d["film"])
    for sp in (d["a"], d["b"]):
        assert f"{db[sp]['weight_kg']:,}" in tags and f"{db[sp]['speed_kmh']:g}" in tags


def test_description_credits_footage_and_photos():
    t = rematch.description(rematch.load())
    assert "Pixabay" in t and "CC BY-SA" in t and t.splitlines()[0] == rematch.load()["title"]
