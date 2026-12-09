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
    scene.render_instellingen(0.25, 9999)
    kf = scene.bouw(D["stier"], D["olifant"])
    s = bpy.context.scene
    assert (s.render.resolution_x, s.render.resolution_y, s.render.fps) == (1080, 1920, 30)
    assert s.camera is not None
    assert len([o for o in s.objects if o.name.startswith("balk_")]) == 2 * (len(scene.STATS) - 1)  # bijtkracht n.v.t.
    volgorde = [kf[k] for k in ("hook", "stats", "botsing", "ko", "uitslag", "einde")]
    assert volgorde == sorted(volgorde)
    assert kf["einde"] < 40 * 30


@pytest.mark.parametrize("sleutel", sorted(D))
def test_elk_dier_heeft_een_model(sleutel):
    import dieren3d
    scene.leeg_maken()
    root, L, H = dieren3d.bouw_dier(sleutel, D[sleutel], {"__maak__": scene.materiaal})
    assert len(root.children) >= 5 and L > 0 and H > 0


def test_schaal_respecteert_vak_en_verhouding():
    sch = scene.dier_schalen(D["wolf"], D["olifant"], {"a": (2.0, 1.5), "b": (3.4, 2.6)})
    assert sch["a"] < sch["b"]
    assert 3.4 * sch["b"] <= scene.DIER_MAX_L + 1e-9 and 2.6 * sch["b"] <= scene.DIER_MAX_H + 1e-9
