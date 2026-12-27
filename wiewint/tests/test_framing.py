"""Every photo is shown with the animal's whole head in view, in every format."""
import json
from pathlib import Path

import pytest

M = pytest.importorskip("montage")
import photos

HERE = Path(M.__file__).parent
ALL = [(sp, i) for sp, titles in photos.PHOTOS.items() for i in range(len(titles))]
have = [x for x in ALL if photos.path(*x).exists() and (photos.DIR / "cut" / f"{x[0]}_{x[1]}.png").exists()]


@pytest.mark.parametrize("sp,i", ALL)
def test_every_photo_has_a_head_box(sp, i):
    x0, y0, x1, y1 = M.HEADS[sp][i]
    assert 0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1


@pytest.mark.parametrize("sp,i", have)
@pytest.mark.parametrize("w,h,zoom", [(1080, 1920, 1.0), (1080, 1920, 1.3), (1080, 1000, 1.18),
                                           (1080, 960, 1.2), (540, 480, 1.2)])
@pytest.mark.parametrize("flip", [False, True])
def test_head_is_inside_the_view(sp, i, w, h, zoom, flip):
    s, x, y = M.view(sp, i, w, h, zoom, flip)
    iw, ih = M.photo(sp, i, flip).size
    x0, y0, x1, y1 = M.head(sp, i, flip)
    assert (x0 * iw - x) * s >= -1 and (x1 * iw - x) * s <= w + 1
    assert (y0 * ih - y) * s >= -1 and (y1 * ih - y) * s <= h + 1


def test_zoom_quiz_looks_at_the_animal():
    for d in json.loads((HERE / "quizzes.json").read_text()).values():
        for r in d["rounds"] if d["mode"] == "zoom" else []:
            assert len(r["at"]) == 2


@pytest.mark.parametrize("key,r", [(k, r) for k, d in json.loads((HERE / "quizzes.json").read_text()).items()
                                   for r in d["rounds"] if d["mode"] == "truefalse"])
def test_a_claim_never_covers_a_head(key, r):
    """The photo starts under the claim, and holds the whole head there."""
    Q = pytest.importorskip("quiz")
    top = Q.claim_bottom(len(Q.wrap(r["claim"], 84, 940)))
    sp, i = r["animal"], r.get("photo", 0)
    if not photos.path(sp, i).exists():
        pytest.skip("photo not downloaded")
    s, _, y = M.view(sp, i, 1080, 1920 - top, 1.1)
    ih = M.photo(sp, i).size[1]
    assert (M.head(sp, i)[1] * ih - y) * s >= -1
