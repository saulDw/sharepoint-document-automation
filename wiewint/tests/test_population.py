import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import population  # noqa: E402


def test_every_country_has_a_source_and_year():
    for animal, d in json.loads(population.DATA.read_text()).items():
        for c in d["countries"]:
            assert c["source"] and c["year"] and c["count"] > 0, (animal, c["name"])


def test_countries_count_up_to_number_one():
    d = population.load("elephant")
    counts = [c["count"] for c in d["countries"]]
    assert counts == sorted(counts)
    kinds = [s.kind for s in population.Video("elephant").segs]
    assert kinds[0] == "hook" and kinds[-3:] == ["last", "overview", "cta"]
    assert kinds.count("tower") == len(counts) - 1


def test_nice_grid_step():
    assert population.nice_step(1000) == 500
    assert population.nice_step(131909) == 50000
