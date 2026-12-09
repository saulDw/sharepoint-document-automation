# CLAUDE.md

Deze branch bevat (naast de oude SharePoint-app in de root) de pipeline voor
TikTok-dierenvideo's **"Wie wint?"** in de map `wiewint/`.

## Tools
- Python 3.13, `pytest` voor tests.
- Blender als Python-module: `pip install bpy` (bpy 5.3.1). Er is geen `blender`-binary;
  scripts draaien headless met `python3 script.py`.
  - Eevee heeft OpenGL nodig: in de container `apt-get install -y libegl1 libgl1-mesa-dri libegl-mesa0`
    (software-rendering via Mesa/llvmpipe, traag maar werkt).
  - Rendertijd zonder GPU (1080x1920, per frame): 16 samples ≈ 20 s, 4 samples ≈ 6 s (standaard),
    1 sample ≈ 2,5 s. Gebruik `--snel` (1 sample, halve resolutie) of `--storyboard` voor previews.
  - Lange renders op de achtergrond starten met een ruime timeout (≥ 1 uur).
- ffmpeg 6.1 (`/usr/bin/ffmpeg`, `ffprobe`).
- TTS: gratis (edge-tts of Piper). Woordtiming: Whisper (stap 4).

## Formats
1. **1 tegen 1**: twee dieren, wie wint in een hypothetisch duel?
2. **1 tegen N**: hoeveel dieren van soort A heb je nodig tegen één dier B?
   Het aantal loopt stapsgewijs op tot het kantelpunt (binary search in `matchup.py`).

## Pipeline (bouwvolgorde: klein beginnen)
1. `wiewint/animals.json` — dierstats met **bron per dier** en een lijst `onzeker` met twijfelachtige velden.
2. `wiewint/matchup.py` — winnaar + kantelpunt, JSON-uitvoer (`winnaar`, `getal`, `reden`). Tests in `wiewint/tests/`.
3. Blender-template: low-poly, Eevee, 1080x1920, 30 fps; twee posities, camera, licht, groeiende stat-balken;
   N dieren via instancing/geometry nodes. Per video wisselen alleen dieren en cijfers.
   Eerst twee blokken + balken, pas daarna dieren.
4. Voice-over (gratis TTS) + Whisper-woordtiming → geanimeerde captions.
5. ffmpeg → mp4 van 30–40 s. Eén commando: `python make_video.py "leeuw" "tijger"`.

## Videostructuur
Hook in de eerste 2 s → dieren naast elkaar met stats → gestileerd gevecht → uitslag met reden →
afsluiter "Welk duel wil je zien?".

## Regels
- Gestileerd, **niet bloederig**: schudden, sprongen, K.O.-effect. Geen bloed of wonden.
- Zeg altijd **"volgens ons model"**: de regels zijn aannames, geen feiten.
- Cijfers moeten kloppen: elk dier heeft `bronnen`; onzekere waarden staan in `onzeker`.
  `wapens`, `pantser` en `samenwerking` zijn modelscores (0–10 / 0–1), geen meetwaarden.
  Pas geen getal aan zonder bron; voeg een nieuw dier alleen toe met bron.
- Werk stap voor stap: render na elke stap een korte testclip en laat het resultaat zien
  voordat je verdergaat.
- Gerenderde output (`wiewint/out/`) wordt niet gecommit.

## Commando's
```bash
cd wiewint
python3 -m pytest -q                     # tests
python3 matchup.py leeuw tijger          # 1 tegen 1
python3 matchup.py --groep stier olifant # 1 tegen N: hoeveel stieren tegen 1 olifant?
python3 scene.py leeuw tijger --storyboard   # sleutelbeelden ter goedkeuring
python3 scene.py leeuw tijger --snel         # snelle preview-clip
python3 scene.py leeuw tijger                # testclip (4 samples, volle resolutie)
```
