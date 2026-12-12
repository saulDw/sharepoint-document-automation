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


def test_arena_home_turf_and_river():
    import matchup
    db = matchup.load_animals()
    tiger, hippo, elephant = db["tiger"], db["hippo"], db["elephant"]
    assert matchup.power(tiger, "jungle") > matchup.power(tiger)            # home turf
    assert matchup.power(elephant, "river") < matchup.power(elephant)       # out of its element
    assert matchup.power(hippo, "river") > matchup.power(hippo, "savanna")
    r = matchup.duel(elephant, hippo, "river")
    assert r["winner"] == "Hippo" and "water" in r["reason"]
    assert matchup.duel(elephant, hippo)["winner"] == "Elephant"           # no arena: unchanged


def test_tournament_script_announces_the_arena():
    ms = bracket()
    m = ms[1]                                                                # jungle
    v = montage.Video(m.a, m.b, match=m, matches=ms)
    arena = next(ln.text for ln in v.lines if ln.key == "arena")
    assert "jungle" in arena and "Home turf for the tiger" in arena
    assert any(s.kind == "arena" for s in v.segs)
