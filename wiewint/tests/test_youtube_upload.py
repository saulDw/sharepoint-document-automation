import youtube_upload as Y


def test_schedule_one_per_day_in_utc():
    t = Y.schedule(3, "2026-12-14T18:00", "Europe/Brussels")
    assert t == ["2026-12-14T17:00:00Z", "2026-12-15T17:00:00Z", "2026-12-16T17:00:00Z"]


def test_title_and_body(tmp_path):
    mp4 = tmp_path / "awc_03_hippo_gorilla.mp4"
    mp4.write_bytes(b"")
    mp4.with_suffix(".txt").write_text("🏆 Animal World Cup – Quarter-Final 3: Hippo vs Gorilla! Arena: Jungle.\n\n#animalworldcup #hippo #shorts\n")
    m = Y.video_meta(mp4)
    assert m["title"] == "Hippo vs Gorilla: who wins? 🏆 Animal World Cup Quarter-Final 3 #shorts"
    assert "hippo" in m["tags"] and len(m["title"]) <= 100
    b = Y.body(m, "2026-12-14T17:00:00Z")
    assert b["status"] == {"privacyStatus": "private", "selfDeclaredMadeForKids": False, "publishAt": "2026-12-14T17:00:00Z"}
    assert b["snippet"]["categoryId"] == "15"


def test_population_title(tmp_path):
    import youtube_upload as yu
    mp4 = tmp_path / "pop_elephant.mp4"
    mp4.write_bytes(b"")
    mp4.with_suffix(".txt").write_text("Which Country Has The Most Elephants? 🌍 Watch until #1 👇\n\n#animals #shorts\n")
    assert yu.video_meta(mp4)["title"] == "Which Country Has The Most Elephants? 🌍 #shorts"


def test_mix_keeps_cup_order_and_alternates():
    import youtube_upload as y
    posted = {"awc_05.mp4": "2026-12-28T17:00:00Z", "awc_06.mp4": "2026-12-29T17:00:00Z"}
    names = ["awc_07.mp4", "story_a.mp4", "story_b.mp4", "pop_a.mp4", "pop_b.mp4", "quiz_zoom1.mp4", "a_b_photo.mp4"]
    slots = y.free_slots(set(posted.values()), "2026-12-27T06:00", "Europe/Brussels", 12, len(names) + 3)
    assert not set(slots) & set(posted.values())
    plan = y.arrange(names, slots, posted)
    assert sorted(n for n, _ in plan) == sorted(names)
    assert dict(plan)["awc_07.mp4"] > "2026-12-29T17:00:00Z"
    f = [y.fmt_of(n) for n, _ in plan]
    assert all(a != b for a, b in zip(f, f[1:]))


def test_format_names():
    import youtube_upload as y
    assert [y.fmt_of(n) for n in ("quiz_zoom1.mp4", "quiz_truth2.mp4", "lion_tiger_photo.mp4", "pop_goat.mp4")] == [
        "quiz_zoom", "quiz_truth", "fight", "pop"]


def test_promote_story_takes_early_slot_and_moves_the_old_video_to_the_end():
    slots = Y.schedule(12, "2026-12-25T06:00", "Europe/Brussels", 12)
    names = ["story_a.mp4", "awc_02_x_y.mp4", "pop_a.mp4", "awc_03_x_y.mp4", "pop_b.mp4", "quiz_zoom1.mp4", "a_b_photo.mp4"]
    posted = dict(zip(names, slots))
    moves = Y.promote(["story_b.mp4", "story_c.mp4"], posted, slots)
    assert moves[0] == ("story_b.mp4", slots[4], "pop_b.mp4", slots[7])     # 48 h after story_a, never a cup match
    assert moves[1] == ("story_c.mp4", slots[8], None, None)                # an empty slot moves nobody


def test_replace_swaps_without_two_scheduled(monkeypatch, tmp_path):
    log = []
    monkeypatch.setattr(Y, "STATE", tmp_path / "s.json")
    monkeypatch.setattr(Y, "video_meta", lambda p: {"title": p.name})
    monkeypatch.setattr(Y, "upload_one", lambda t, p, b: log.append(("up", b["status"].get("publishAt"))) or "NEW")
    monkeypatch.setattr(Y, "set_publish", lambda t, v, at, scheduled=True: log.append((v, at)))
    st = {"a.mp4": {"id": "OLD", "publishAt": "2099-01-01T05:00:00Z"}, "b.mp4": {"id": "PUB", "publishAt": "2020-01-01T05:00:00Z"}}
    Y.replace("tok", "a.mp4", st)
    Y.replace("tok", "b.mp4", st)
    assert log == [("up", None), ("OLD", None), ("NEW", "2099-01-01T05:00:00Z")]
    assert st["a.mp4"]["id"] == "NEW" and st["a.mp4"]["old"] == ["OLD"] and st["b.mp4"]["id"] == "PUB"


def test_cleanup_only_takes_replaced_private_undated_uploads():
    live = {"new": {"privacyStatus": "private", "publishAt": "t"}, "a": {"privacyStatus": "private"},
            "b": {"privacyStatus": "public"}, "c": {"privacyStatus": "private", "publishAt": "t"}}
    assert Y.deletable({"id": "new", "old": ["a", "b", "c", "gone"]}, live) == ["a"]
    assert Y.deletable({"id": "a", "old": ["a"]}, live) == []          # the current version is not scheduled: keep all
    assert Y.deletable({"id": "new"}, live) == []


def test_promoted_quiz_keeps_a_day_from_other_quiz_games():
    slots = Y.schedule(40, "2027-01-01T06:00", "Europe/Brussels", 12)
    posted = {"quiz_zoom1.mp4": slots[1], "pop_goat.mp4": slots[0], "lion_tiger_photo.mp4": slots[2], "pop_rhino.mp4": slots[3]}
    (name, t, old, new), = Y.promote(["quiz_truth9.mp4"], posted, slots)
    assert (t, old, new) == (slots[3], "pop_rhino.mp4", slots[4])


def test_clip_and_diff_titles_are_their_own_first_line(tmp_path):
    for name, first in (("clip_a", "Why do zebras have stripes?"), ("diff_b", "Jaguar or leopard: can you tell the difference?"),
                        ("elephant_hippo_rematch_photo", "Elephant vs Hippo: the rematch you asked for")):
        mp4 = tmp_path / f"{name}.mp4"
        mp4.with_suffix(".txt").write_text(first + "\n\n#animals\n")
        assert Y.video_meta(mp4)["title"] == first + " #shorts"
