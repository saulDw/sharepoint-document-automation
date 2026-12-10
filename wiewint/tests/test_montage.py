import montage
import matchup


def test_round_winner_and_tie():
    db = matchup.load_animals()
    lion, tiger = db["lion"], db["tiger"]
    assert montage.round_winner(lion, tiger, "weight_kg") == "b"
    assert montage.round_winner(lion, tiger, "speed_kmh") == "a"
    assert montage.round_winner(lion, tiger, "bite_N") is None


def test_script_uses_real_numbers_and_no_disclaimer():
    db = matchup.load_animals()
    lion, tiger = db["lion"], db["tiger"]
    lines = montage.script(lion, tiger, matchup.duel(lion, tiger))
    text = " ".join(ln.text for ln in lines)
    assert "190 versus 220 kilos. Point tiger!" in text
    assert "about 4,400 each. It's a tie!" in text
    assert "model" not in text.lower()
    assert lines[-1].text == "Disagree? Tell us in the comments!"


def test_loser_ends_at_zero_hp():
    v = montage.Video("lion", "tiger")
    end = v.segs[-1].end
    loser = "a" if v.winner == "b" else "b"
    assert v.hp(loser, end) == 0
    assert v.hp(v.winner, end) > 0
