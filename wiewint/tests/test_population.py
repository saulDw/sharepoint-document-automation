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
    lines = population.script(d)
    assert lines[-2].text.startswith("And number one") and d["countries"][-1]["name"] in lines[-2].text
    assert len(lines) == len(counts) + 2
