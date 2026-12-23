import json
from pathlib import Path

import pytest

quiz = pytest.importorskip("quiz")
QUIZZES = json.loads((Path(quiz.__file__).parent / "quizzes.json").read_text())


@pytest.mark.parametrize("key", QUIZZES)
def test_quiz_is_answerable(key):
    d = QUIZZES[key]
    db = quiz.matchup.load_animals()
    assert len(d["title"]) == 2 and len(d["rounds"]) >= 7
    for r in d["rounds"]:
        if d["mode"] == "versus":
            a, b = (db[k][r["field"]] for k in r["pair"])
            assert a and b and abs(a - b) / max(a, b) >= 0.1        # one clear answer
        elif d["mode"] == "truefalse":
            assert r["claim"] and r["why"] and isinstance(r["true"], bool) and d["sources"]
        else:
            assert r["animal"] in quiz.photos.PHOTOS
