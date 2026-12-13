import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import matchup  # noqa: E402
import voice  # noqa: E402

D = matchup.load_animals()
FIELDS = ["weight_kg", "speed_kmh", "bite_N", "weapons", "armor"]


def test_script_english_no_disclaimer():
    r = matchup.duel(D["lion"], D["tiger"])
    lines = voice.script(D["lion"], D["tiger"], r, FIELDS)
    text = " ".join(ln.text for ln in lines)
    assert lines[0].text == "Lion versus Tiger. Who wins?"
    assert "model" not in text.lower()
    assert lines[-1].key == "cta" and "comments" in lines[-1].text


def test_stat_lines_skip_missing_bite_for_two_herbivores():
    r = matchup.duel(D["elephant"], D["rhino"])
    keys = [ln.key for ln in voice.script(D["elephant"], D["rhino"], r, FIELDS)]
    assert "stat:bite_N" not in keys and "stat:weight_kg" in keys


def test_word_times_cover_clip_in_order():
    ws = voice.word_times("Lion versus tiger. Who wins?", 2.0)
    assert [w for w, _, _ in ws] == ["Lion", "versus", "tiger.", "Who", "wins?"]
    assert ws[0][1] >= 0 and ws[-1][2] <= 2.0
    assert all(a[2] <= b[1] + 1e-9 for a, b in zip(ws, ws[1:]))


def test_chunks_break_on_punctuation():
    ws = voice.word_times("Lion versus tiger. Who wins?", 2.0)
    assert [c[0] for c in voice.chunks(ws)] == ["Lion versus tiger.", "Who wins?"]


def test_mix_normalized():
    import numpy as np
    out = voice.mix(1.0, [(0.1, voice.sfx_impact(), 1.0), (0.2, voice.sfx_ding(), 1.0)])
    assert 0.8 < float(np.max(np.abs(out))) <= 0.9


def test_group_script_steps_end_at_tipping_point():
    r = matchup.group_duel(D["wolf"], D["grizzly"])
    lines = voice.group_script(D["wolf"], D["grizzly"], r, FIELDS)
    steps = [ln.text for ln in lines if ln.key.startswith("step:")]
    assert lines[0].text == "How many wolves does it take to beat one grizzly?"
    assert steps[0] == "One wolf? Not enough!"
    assert steps[-1] == f"{r['tipping_point']} wolves!"
