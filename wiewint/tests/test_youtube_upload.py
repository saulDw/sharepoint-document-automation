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
