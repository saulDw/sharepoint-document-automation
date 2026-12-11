"""Optionele AI-laag: Seedance (ByteDance) via de OpenRouter video-API.

Onze Blender-render blijft de basis ("shot planner"): een still uit de scène gaat als eerste
frame naar Seedance, dat er een gestileerde animatie van maakt. Cijfers, balken en captions
zet ffmpeg er later altijd zelf overheen -- de AI tekent nooit tekst of getallen.

    python seedance.py leeuw tijger --start out/stap2/sb_0026.png --dry-run   # toon request + kosten
    python seedance.py leeuw tijger --start still.png --max-kosten 2           # echt genereren

API-sleutel: OPENROUTER_API_KEY, of opgeslagen als netwerksecret (de proxy vult hem dan in).
Docs: https://openrouter.ai/docs/api_reference/videos
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import time
from pathlib import Path

import requests

HIER = Path(__file__).resolve().parent
sys.path.insert(0, str(HIER))
import matchup  # noqa: E402

API = "https://openrouter.ai/api/v1"
VOORKEUR = "seedance-2.5"          # eerste model-id dat dit bevat (niet de -flash variant tenzij --flash)
POLL_S, MAX_POLLS = 15, 60         # max 15 minuten wachten
TERMINAAL = {"completed", "failed", "cancelled", "expired"}

STIJL = (
    "Stylized low-poly 3D animation, bright flat colors, clean studio background, vertical 9:16, "
    "playful cartoon fight: the animals bump, jump and shake, comic impact stars, "
    "the loser gets dizzy and falls over (K.O.). "
    "NO blood, NO wounds, NO gore, NO biting flesh, NO death. "
    "NO text, NO letters, NO numbers, NO captions, NO logos, NO watermark."
)


class SeedanceFout(RuntimeError):
    pass


# ----------------------------------------------------------------------------- puur (testbaar)
def bouw_prompt(a: dict, b: dict, uitslag: dict) -> str:
    winnaar = uitslag.get("winner")
    if uitslag.get("mode") == "1vN":
        n = uitslag.get("number") or 2
        actie = (f"A group of {n} cartoon {a['plural'].lower()} ({a['name']}) faces one big {b['name']}. "
                 f"In the end the {winnaar} side wins.")
    else:
        actie = (f"A cartoon {a['name']} (left) faces a cartoon {b['name']} (right). "
                 + (f"In the end the {winnaar} wins." if winnaar else "It ends in a draw."))
    return f"{actie} Keep the camera, layout and colors of the first frame. {STIJL}"


def kies_model(modellen: list[dict], flash: bool = False) -> dict:
    kandidaten = [m for m in modellen if VOORKEUR in m["id"] and (("flash" in m["id"]) == flash)]
    if not kandidaten:
        ids = ", ".join(m["id"] for m in modellen if "seedance" in m["id"]) or "geen"
        raise SeedanceFout(f"Geen {VOORKEUR}{' flash' if flash else ''}-model gevonden. Seedance-modellen: {ids}")
    return sorted(kandidaten, key=lambda m: len(m["id"]))[0]      # kortste = alias zonder datum


def kies_duur(model: dict, gewenst: int) -> int:
    opties = model.get("supported_durations") or [gewenst]
    return min(opties, key=lambda d: (abs(d - gewenst), -d))


def schat_kosten(model: dict, duur: int, audio: bool) -> float | None:
    """Kosten in USD op basis van pricing_skus per seconde; None als het model geen prijs per seconde geeft."""
    skus = model.get("pricing_skus") or {}
    sleutel = "duration_seconds_with_audio" if audio else "duration_seconds_without_audio"
    prijs = skus.get(sleutel) or skus.get("duration_seconds")
    return round(float(prijs) * duur, 2) if prijs is not None else None


def data_url(pad: Path) -> str:
    mime = "image/png" if pad.suffix.lower() == ".png" else "image/jpeg"
    return f"data:{mime};base64,{base64.b64encode(pad.read_bytes()).decode()}"


def bouw_request(model_id: str, prompt: str, duur: int, start: Path | None, audio: bool) -> dict:
    req = {
        "model": model_id,
        "prompt": prompt,
        "duration": duur,
        "resolution": "1080p",
        "aspect_ratio": "9:16",
        "generate_audio": audio,
        "provider": {"options": {"seed": {"watermark": False}}},
    }
    if start is not None:
        req["frame_images"] = [{"type": "image_url", "image_url": {"url": data_url(start)},
                                "frame_type": "first_frame"}]
    return req


# ----------------------------------------------------------------------------- netwerk
def _headers() -> dict:
    # zonder env-variabele: de netwerkproxy vervangt deze plaatshouder door de opgeslagen sleutel
    sleutel = os.environ.get("OPENROUTER_API_KEY", "sk-or-v1-plaatshouder")
    return {"Authorization": f"Bearer {sleutel}", "Content-Type": "application/json"}


def _get(url: str) -> requests.Response:
    if not url.startswith(("https://openrouter.ai/api/v1/", "https://eu.openrouter.ai/api/v1/",
                           "https://us.openrouter.ai/api/v1/")):
        raise SeedanceFout(f"Onverwachte URL: {url}")
    r = requests.get(url, headers=_headers(), allow_redirects=False, timeout=60)
    r.raise_for_status()
    return r


def modellen() -> list[dict]:
    return _get(f"{API}/videos/models").json()["data"]


def genereer(req: dict, uit: Path, log=print) -> dict:
    r = requests.post(f"{API}/videos", headers=_headers(), json=req, allow_redirects=False, timeout=120)
    if r.status_code >= 400:
        raise SeedanceFout(f"Indienen mislukt ({r.status_code}): {r.text[:500]}")
    job = r.json()
    log(f"job {job['id']} ingediend")
    for _ in range(MAX_POLLS):
        time.sleep(POLL_S)
        data = _get(job["polling_url"]).json()
        log(f"status: {data['status']}")
        if data["status"] in TERMINAAL:
            break
    else:
        raise SeedanceFout(f"Job {job['id']} niet klaar na {POLL_S * MAX_POLLS // 60} min")
    if data["status"] != "completed":
        raise SeedanceFout(f"Job {data['status']}: {data.get('error')}")
    uit.parent.mkdir(parents=True, exist_ok=True)
    uit.write_bytes(_get(data["unsigned_urls"][0]).content)
    return data


# ----------------------------------------------------------------------------- CLI
def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Seedance-laag voor Wie wint?")
    p.add_argument("dier_a")
    p.add_argument("dier_b")
    p.add_argument("--groep", action="store_true", help="1 tegen N")
    p.add_argument("--start", type=Path, help="eerste frame (still uit scene.py)")
    p.add_argument("--duur", type=int, default=10, help="gewenste duur van het gevechtsfragment (s)")
    p.add_argument("--audio", action="store_true", help="laat Seedance ook geluid maken")
    p.add_argument("--flash", action="store_true", help="goedkopere/snellere flash-variant")
    p.add_argument("--max-kosten", type=float, default=2.0, help="stop als de schatting hoger is (USD)")
    p.add_argument("--dry-run", action="store_true", help="niets versturen, alleen request + schatting tonen")
    p.add_argument("--uit", type=Path)
    args = p.parse_args(argv)

    dieren = matchup.load_animals()
    a, b = matchup.find(dieren, args.dier_a), matchup.find(dieren, args.dier_b)
    uitslag = matchup.group_duel(a, b) if args.groep else matchup.duel(a, b)
    prompt = bouw_prompt(a, b, uitslag)

    try:
        model = kies_model(modellen(), args.flash)
    except (requests.RequestException, SeedanceFout) as e:
        print(f"Kan modellenlijst niet ophalen: {e}", file=sys.stderr)
        return 3
    duur = kies_duur(model, args.duur)
    kosten = schat_kosten(model, duur, args.audio)
    req = bouw_request(model["id"], prompt, duur, args.start, args.audio)
    toon = json.loads(json.dumps(req))
    for f in toon.get("frame_images", []):
        f["image_url"]["url"] = f["image_url"]["url"][:40] + "..."
    print(json.dumps({"model": model["id"], "duur_s": duur, "geschatte_kosten_usd": kosten,
                      "request": toon}, ensure_ascii=False, indent=2))
    if args.dry_run:
        return 0
    if kosten is None or kosten > args.max_kosten:
        print(f"Gestopt: geschatte kosten {kosten} USD > --max-kosten {args.max_kosten}", file=sys.stderr)
        return 4
    uit = args.uit or HIER / "out" / "seedance" / f"{a['name'].lower()}_{b['name'].lower()}.mp4"
    data = genereer(req, uit)
    print(f"klaar: {uit} (kosten: {data.get('usage', {}).get('cost')} USD)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
