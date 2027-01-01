import json
import re

import numpy as np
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


def test_music_stays_far_below_the_voice():
    """The user, 2026-12-31: "much too loud, it drowns the voice"."""
    sr, rng = music.voice.SR, np.random.default_rng(1)
    voice = np.concatenate([rng.normal(0, 0.12, 4 * sr), np.zeros(3 * sr), rng.normal(0, 0.12, 4 * sr)]).astype(np.float32)
    bed = np.sin(np.arange(len(voice)) * 440 * 2 * np.pi / sr).astype(np.float32)
    added = music.under(voice, bed) - voice
    db = lambda x: 20 * np.log10(np.sqrt(np.mean(x ** 2)) / 0.12)
    assert db(added[sr:3 * sr]) < -25 and -24 < db(added[5 * sr:6 * sr]) < -17


def test_no_video_uses_music_that_content_id_blocks():
    plan = json.loads((music.HERE / "music_plan.json").read_text())
    used = set(plan.values()) | {p for k in music.KINDS.values() for p in k}
    used |= {v for f in (music.HERE / "longform").glob("*.json") for v in re.findall(r'"music": "(\w+)"', f.read_text())}
    assert not used & music.BLOCKED
