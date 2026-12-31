import json
from pathlib import Path

import numpy as np

import speak
import voice

HERE = Path(__file__).resolve().parent.parent


def test_the_shorts_use_the_narrator_the_user_chose():
    assert voice.VOICE == "narrator_A" and (HERE / "voices" / "narrator_A.wav").exists()
    for f in ("stories.json", "quizzes.json"):
        assert not [k for k, d in json.loads((HERE / f).read_text()).items() if "voice" in d]


def test_word_times_come_from_the_take_and_survive_a_misheard_word():
    heard = [("The", 0.1), ("shark", 0.4), ("wade", 0.9), ("800", 1.5), ("kilos", 2.6)]
    asr = lambda *a, **k: {"chunks": [{"text": w, "timestamp": (t, t + 0.2)} for w, t in heard]}
    ws, match = speak.align("The shark weighed eight hundred kilos.", np.zeros(24000 * 3), 24000, asr)
    assert [w[0] for w in ws] == "The shark weighed eight hundred kilos.".split()
    assert ws[1][1] == 0.4 and ws[-1][1] == 2.6 and 0.9 < ws[3][1] <= ws[4][1] < 2.6
    assert 0.8 < match < 1


def test_trim_keeps_the_words():
    a = np.r_[np.zeros(24000), np.full(24000, 0.2), np.zeros(24000)]
    assert 24000 <= len(speak.trim(a, 24000)) < 30000


def test_numbers_count_as_the_same_word_however_they_are_written():
    assert speak.norm("45") == speak.norm("forty-five") and speak.norm("4,400.") == "fourthousandfourhundred"
