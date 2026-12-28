import json
from pathlib import Path

import pytest

quiz = pytest.importorskip("quiz")
QUIZZES = json.loads((Path(quiz.__file__).parent / "quizzes.json").read_text())


@pytest.mark.parametrize("key", QUIZZES)
def test_quiz_is_answerable(key):
    d = QUIZZES[key]
    db = quiz.matchup.load_animals()
    assert len(d["title"]) == 2
    if d["mode"] == "edition":
        clips = json.loads((Path(quiz.__file__).parent / "clips.json").read_text())
        assert len(d["rounds"]) == len(quiz.EDITION) == 3
        for r, (dur, think) in zip(d["rounds"], quiz.EDITION):
            assert r["name"] and think < dur <= quiz.story.SHOT_MAX and r["at"] + dur <= clips[r["clip"]]["duration"]
        return
    assert len(d["rounds"]) >= 7
    for r in d["rounds"]:
        if d["mode"] == "versus":
            a, b = (db[k][r["field"]] for k in r["pair"])
            assert a and b and abs(a - b) / max(a, b) >= 0.1        # one clear answer
        elif d["mode"] == "truefalse":
            assert r["claim"] and r["why"] and isinstance(r["true"], bool) and d["sources"]
        else:
            assert r["animal"] in quiz.photos.PHOTOS
