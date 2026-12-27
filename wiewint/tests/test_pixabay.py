import pixabay as PX


def test_entry_takes_the_best_size_up_to_full_hd():
    v = {"large": {"url": "L", "width": 3840, "height": 2160}, "medium": {"url": "M", "width": 1920, "height": 1080},
         "small": {"url": "", "width": 0, "height": 0}}
    e = PX.entry({"videos": v, "tags": "lion", "duration": 9, "user": "u", "pageURL": "p"}, "lion")
    assert e["url"] == "M" and e["w"] == 1920 and e["user"] == "u"


def test_the_key_never_shows_in_an_error(monkeypatch):
    class R:
        status_code, text = 400, "bad key SECRET"
    monkeypatch.setattr(PX.requests, "get", lambda *a, **k: R())
    try:
        PX.search("lion", "SECRET")
    except SystemExit as e:
        assert "SECRET" not in str(e)
    else:
        raise AssertionError
