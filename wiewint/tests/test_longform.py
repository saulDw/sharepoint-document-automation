import json

import numpy as np
import pytest

from longform import doc, maps

FILMS = sorted(p.stem for p in doc.HERE.glob("*.json"))


@pytest.fixture(params=FILMS)
def film(request):
    return doc.Film(request.param, speech=False)         # estimated timing: also proves that every `on` word is really spoken


def test_length_and_quiet_hooks(film):
    assert 8 * 60 < film.total < 16 * 60
    chapters = [g.start for g in film.segs for o in g.scene.get("over", []) if o["kind"] == "chapter"]
    assert len(chapters) >= 4
    assert max(np.diff([0] + chapters + [film.total])) < 240       # a new chapter at least every four minutes
    say = " ".join(g.scene["say"] for g in film.segs).lower()
    for loud in ("remember that", "stay for the end", "stay until", "you have five seconds", "here is the twist", "chapter one"):
        assert loud not in say                                       # hooks are subtle (user, 2026-12-31)


def test_every_overlay_word_and_shot_order(film):
    for g in film.segs:
        assert g.cuts == sorted(g.cuts) and g.cuts[-1] < g.dur
        for o in g.scene.get("over", []):
            if "on" in o:
                doc.word_at(g.line, o["on"])
            if "off" in o:
                assert doc.word_at(g.line, o["off"], o.get("offnth", 0)) > (doc.word_at(g.line, o["on"]) if "on" in o else 0)


def test_no_shot_drags_on(film):
    for g in film.segs:
        ends = g.cuts[1:] + [g.dur]
        for q, a, b in zip(g.scene["shots"], g.cuts, ends):
            assert b - a < 21, (g.scene["say"][:40], b - a)


def test_clips_are_long_enough(film):
    cat = json.loads((doc.ROOT / "clips.json").read_text())
    for g in film.segs:
        ends = g.cuts[1:] + [g.dur + doc.FADE]
        for q, a, b in zip(g.scene["shots"], g.cuts, ends):
            for p in [q] if "clip" in q else []:
                assert p["at"] + (b - a) * 1.12 <= cat[p["clip"]]["duration"] + 0.5, (p, round(b - a, 1), cat[p["clip"]]["duration"])


def test_facts_have_sources(film):
    assert len(film.d["sources"]) >= 8


def test_mercator_and_word_times():
    x, y = maps.merc(0, 0, 0)
    assert (x, y) == (128, pytest.approx(128))
    from voice import Line
    ln = Line("x", "One two two", words=[("One", 0, 1), ("two", 1, 2), ("two", 2, 3)])
    assert doc.word_at(ln, "two") == 1 and doc.word_at(ln, "two", 1) == 2
    with pytest.raises(KeyError):
        doc.word_at(ln, "three")


def test_description_fits_youtube(film):
    assert len(doc.description(film).encode()) < 5000           # a longer one is cut off, and the credits stand at the end


def test_no_claimed_music(film):
    """Our Bach prelude gets a Content ID claim on YouTube (a Short was blocked worldwide, 2027-01-01)."""
    assert "bach_prelude" not in {s.get("music") for s in film.d["scenes"]}
