import json
from pathlib import Path

import numpy as np
import pytest

story = pytest.importorskip("story")
STORIES = json.loads((Path(story.__file__).parent / "stories.json").read_text())


@pytest.mark.parametrize("key", STORIES)
def test_story_is_complete(key):
    d = STORIES[key]
    assert d["sources"] and d["structure"] and d["title"] and d["summary"]
    names = [s["image"] for s in d["scenes"]]
    assert len(names) == len(set(names))
    for s in d["scenes"]:
        if "duo" in s:                                # two real photos, one above the other
            assert s["say"] and len(s["duo"]) == 2
            assert all(("clip" in p or p["photo"] in d["photos"]) and p["label"] and len(p["cam"]) == 2 for p in s["duo"])
            continue
        if "shots" in s:                              # moving footage
            assert s["say"] and all({"clip", "at"} <= set(p) for p in s["shots"])
            continue
        if "photo" in s:                              # real photo with a camera path
            assert s["say"] and s["photo"] in d["photos"] and len(s["cam"]) == 2
            assert all(0 <= v <= 1 for box in s["cam"] for v in box)
            continue
        retouched = s.get("layer") == "flat" and "src" in s      # hand-made picture without the animal
        assert s["say"] and (s.get("prompt") or retouched or s["src"] in names)
        x0, y0, x1, y1 = s.get("crop", [0, 0, 1, 1])
        assert abs((x1 - x0) - (y1 - y0)) < 1e-6      # keeps the 9:16 shape


def test_structures_are_not_reused():
    st = [d["structure"] for d in STORIES.values()]
    assert len(st) == len(set(st))


def test_affine_keeps_the_anchor():
    m = story.affine(100, 200, 1.3, angle=20)
    assert m @ [100, 200, 1] == pytest.approx([100, 200])


def test_description_has_sources():
    for d in STORIES.values():
        txt = story.description(d)
        assert all(s in txt for s in d["sources"]) and len(txt) < 5000


def test_camera_box_stays_inside_the_photo():
    for p in (0, 0.5, 1):
        x, y, h = story.cam_box([[0, 0, 1], [1, 1, 0.4]], p, 1920, 1280)
        w = h * story.W / story.H
        assert w / 2 - 1e-6 <= x <= 1920 - w / 2 + 1e-6 and h / 2 - 1e-6 <= y <= 1280 - h / 2 + 1e-6


def test_photo_story_does_not_claim_ai_pictures():
    txt = story.description(STORIES["gustave"])
    assert "made with AI" not in txt and "Real photos" in txt and "AI narrator" in txt


def test_footage_scenes_use_known_clips_and_credit_them():
    cat = json.loads((story.HERE / "clips.json").read_text())
    for key, d in json.loads((story.HERE / "stories.json").read_text()).items():
        shots = story.all_shots(d)
        for q in shots:
            assert q["at"] + 2 <= cat[q["clip"]]["duration"], (key, q)
        if shots:
            assert cat[shots[0]["clip"]]["page"] in story.description(d, key)


def test_a_shot_never_runs_past_its_clip():
    """A clip that is too short freezes on its last frame: about 3 s per shot, 6.5 s in a duo."""
    cat = json.loads((story.HERE / "clips.json").read_text())
    for key, d in STORIES.items():
        for s in d["scenes"]:
            for q in s.get("shots", []) + [p for p in s.get("duo", []) if "clip" in p]:
                assert q["at"] + (6.5 if "duo" in s else 3) <= cat[q["clip"]]["duration"], (key, s["image"], q)


def test_heartbeats_are_heard_at_the_real_speed():
    assert story.pulse(1260, 1, 60)[1] == pytest.approx(1260, rel=1e-3)
    assert story.pulse([1260, 50], 0, 10)[0] == pytest.approx(1260) and story.pulse([1260, 50], 1, 10)[0] == pytest.approx(50)
    x = np.abs(story.heart(70, 10))
    assert 0 < x.max() < 3 and len(x) == int(10.5 * story.voice.SR)


def test_the_heartbeat_video_ends_where_it_starts():
    d = story.load("hummingbird_heart")
    a, b = d["scenes"][0], d["scenes"][-1]
    assert a["shots"][0]["clip"] == b["shots"][0]["clip"] and a["beat"] == b["beat"][1]
    assert a["shots"][0]["cam"][0] == b["shots"][0]["cam"][1]
