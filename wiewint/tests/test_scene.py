import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
bpy = pytest.importorskip("bpy")
import matchup  # noqa: E402
import scene  # noqa: E402

D = matchup.laad_dieren()


def test_onzekere_waarde_krijgt_tilde():
    fmt = dict((k, f) for k, _, f in scene.STATS)
    assert scene.waarde_tekst("bijtkracht_N", fmt["bijtkracht_N"], D["leeuw"]).startswith("~")
    assert not scene.waarde_tekst("gewicht_kg", fmt["gewicht_kg"], D["leeuw"]).startswith("~")


def test_ontbrekende_waarde_is_streepje():
    fmt = dict((k, f) for k, _, f in scene.STATS)
    assert scene.waarde_tekst("bijtkracht_N", fmt["bijtkracht_N"], D["olifant"]) == "–"


def test_scene_bouwt_zonder_render():
    scene.leeg_maken()
    scene.render_instellingen(0.25, scene.DUUR_TEST)
    kf = scene.bouw(D["stier"], D["olifant"])
    s = bpy.context.scene
    assert (s.render.resolution_x, s.render.resolution_y, s.render.fps) == (1080, 1920, 30)
    assert s.camera is not None
    assert len([o for o in s.objects if o.name.startswith("balk_")]) == 2 * (len(scene.STATS) - 1)  # bijtkracht n.v.t.
    assert all(0 <= f < scene.DUUR_TEST for f in kf.values())
