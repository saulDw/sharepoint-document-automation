import json

import pytest

import music
import remix


@pytest.mark.parametrize("piece", music.PIECES)
def test_every_part_of_a_piece_is_equally_long(piece):
    p = music.PIECES[piece]()
    want = music.length(p["mel"])
    assert music.length(p["bass"]) == pytest.approx(want, abs=0.02)
    if "third" in p:
        assert music.length(p["third"]) == pytest.approx(want, abs=0.02)
    assert all(24 <= n <= 100 for part in ("mel", "bass") for _, _, n in music.parse(p[part]))


def test_kinds_and_credits_are_known():
    assert set(music.CREDIT) == set(music.PIECES)
    assert all(p in music.PIECES for ps in music.KINDS.values() for p in ps)


def test_plan_never_repeats_a_piece_within_four_videos():
    names = list(json.loads(remix.PLAN.read_text()))
    plan = [remix.make_plan(names)[n] for n in names]
    assert all(plan[i] not in plan[max(0, i - 3):i] for i in range(len(plan)))


def test_notation():
    assert music.midi("A4") == 69 and music.midi("Bb3") == 58
    assert music.parse("C4+E4:2 r:1 G4:1") == [(0.0, 2.0, 60), (0.0, 2.0, 64), (3.0, 1.0, 67)]
