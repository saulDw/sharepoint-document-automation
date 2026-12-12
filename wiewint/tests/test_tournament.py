import tournament as T
import montage


def bracket():
    return T.bracket(T.CORE + ["gorilla"])


def test_bracket_shape_and_seeding():
    ms = bracket()
    assert [m.stage for m in ms] == [0, 0, 0, 0, 1, 1, 2]
    assert [m.number for m in ms] == list(range(1, 8))
    top = T.seeds(T.CORE + ["gorilla"])[0]
    assert ms[0].a == top                      # 1st seed opens against the 8th
    for m in ms[4:]:                           # later rounds are played by earlier winners
        assert {m.a, m.b} <= {x.winner for x in ms if x.number < m.number}


def test_tournament_script_has_ring_names_and_next_match():
    ms = bracket()
    v = montage.Video(ms[0].a, ms[0].b, match=ms[0], matches=ms)
    text = " ".join(ln.text for ln in v.lines)
    assert "Red corner" in text and "Weight: Elephant!" in text and T.NICKNAMES[ms[0].a] in text
    assert "Next up:" in text and "goes through" in text
    final = montage.Video(ms[6].a, ms[6].b, match=ms[6], matches=ms)
    assert "champion" in " ".join(ln.text for ln in final.lines)
