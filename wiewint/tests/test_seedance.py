import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import matchup  # noqa: E402
import seedance as sd  # noqa: E402

D = matchup.laad_dieren()
MODELLEN = [
    {"id": "bytedance/seedance-2.0", "supported_durations": [5, 10]},
    {"id": "bytedance/seedance-2.5-flash", "supported_durations": [5, 10],
     "pricing_skus": {"duration_seconds_without_audio": "0.05"}},
    {"id": "bytedance/seedance-2.5-20260807", "supported_durations": [5, 10, 15]},
    {"id": "bytedance/seedance-2.5", "supported_durations": [4, 8, 12],
     "pricing_skus": {"duration_seconds_without_audio": "0.11", "duration_seconds_with_audio": "0.22"}},
]


def test_kies_model_voorkeur_en_flash():
    assert sd.kies_model(MODELLEN)["id"] == "bytedance/seedance-2.5"
    assert sd.kies_model(MODELLEN, flash=True)["id"] == "bytedance/seedance-2.5-flash"
    with pytest.raises(sd.SeedanceFout):
        sd.kies_model([{"id": "google/veo-3.1"}])


def test_duur_en_kosten():
    m = sd.kies_model(MODELLEN)
    assert sd.kies_duur(m, 10) == 12      # gelijke afstand -> langste
    assert sd.kies_duur(m, 9) == 8
    assert sd.schat_kosten(m, 8, audio=False) == 0.88
    assert sd.schat_kosten(m, 8, audio=True) == 1.76
    assert sd.schat_kosten({"id": "x"}, 8, False) is None


def test_prompt_veilig_en_zonder_tekst():
    p = sd.bouw_prompt(D["leeuw"], D["tijger"], matchup.duel(D["leeuw"], D["tijger"]))
    assert "NO blood" in p and "NO text" in p and "NO numbers" in p
    assert "Tijger wins" in p


def test_prompt_groep():
    u = matchup.groepsduel(D["stier"], D["olifant"])
    p = sd.bouw_prompt(D["stier"], D["olifant"], u)
    assert f"{u['getal']} cartoon stieren" in p


def test_request_met_startframe(tmp_path):
    img = tmp_path / "s.png"
    img.write_bytes(b"\x89PNG fake")
    req = sd.bouw_request("bytedance/seedance-2.5", "x", 8, img, audio=False)
    assert req["aspect_ratio"] == "9:16" and req["duration"] == 8
    fi = req["frame_images"][0]
    assert fi["frame_type"] == "first_frame" and fi["image_url"]["url"].startswith("data:image/png;base64,")


def test_get_weigert_vreemde_url():
    with pytest.raises(sd.SeedanceFout):
        sd._get("https://evil.example.com/api/v1/videos/x")


def test_kostengrens_stopt_zonder_indienen(monkeypatch, capsys):
    monkeypatch.setattr(sd, "modellen", lambda: MODELLEN)
    monkeypatch.setattr(sd, "genereer", lambda *a, **k: pytest.fail("mag niet indienen"))
    assert sd.main(["leeuw", "tijger", "--duur", "12", "--max-kosten", "1"]) == 4


def test_dry_run(monkeypatch, capsys):
    monkeypatch.setattr(sd, "modellen", lambda: MODELLEN)
    assert sd.main(["leeuw", "tijger", "--dry-run"]) == 0
    assert '"geschatte_kosten_usd"' in capsys.readouterr().out
