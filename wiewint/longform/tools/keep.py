"""Keep what cannot be made again quickly (spoken takes, chosen pictures) in git, and bring it back in a new container.

    python3 -m longform.tools.keep save great_auk        # takes as Opus 96k, pictures, credits -> longform/keep/<key>/
    (the takes stay local: the repository is public and the film is not out yet, see .gitignore; speak.py makes them again in ~1.5 h)
    python3 -m longform.tools.keep restore great_auk     # back to assets/, and downloads the Pixabay clips that are missing
A new container also needs: pip packages of the repo (numba, opencv), ffmpeg, fluidsynth + musescore-general-soundfont (apt).
"""
import json
import shutil
import subprocess
import sys
import time
import zlib

import requests

from longform import doc


def parts(key):
    d = json.loads((doc.HERE / f"{key}.json").read_text())
    shots = [p for s in d["scenes"] for q in s["shots"] for p in (q["three"] if "three" in q else [q])]
    takes = [f"{zlib.crc32((d['voice'] + s['say']).encode()):08x}" for s in d["scenes"]]
    return takes, sorted({q["photo"] for q in shots if "photo" in q} | {q["still"] for q in shots if "still" in q}), sorted({q["clip"] for q in shots if "clip" in q})


def ff(a, b, *opt):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(a), *opt, str(b)], check=True)


def main(what, key):
    takes, pics, clips = parts(key)
    a, k = doc.PICS / key, doc.HERE / "keep" / key
    (k / "takes").mkdir(parents=True, exist_ok=True), (k / "pictures").mkdir(exist_ok=True), (a / "takes").mkdir(parents=True, exist_ok=True)
    src, dst = (a, k) if what == "save" else (k, a)
    for t in takes:
        if not (src / "takes" / f"{t}.json").exists():           # not kept: make it again with speak.py (same seeds)
            continue
        shutil.copy(src / "takes" / f"{t}.json", dst / "takes")
        if what == "save":
            ff(a / "takes" / f"{t}.wav", k / "takes" / f"{t}.ogg", "-c:a", "libopus", "-b:a", "96k")
        elif not (a / "takes" / f"{t}.wav").exists():
            ff(k / "takes" / f"{t}.ogg", a / "takes" / f"{t}.wav", "-ar", "24000")
    sp, dp = (a, k / "pictures") if what == "save" else (k / "pictures", a)
    for f in [f"{p}.jpg" for p in pics] + ["credits.json"]:
        shutil.copy(sp / f, dp)
    if what == "restore":
        cat = json.loads((doc.ROOT / "clips.json").read_text())
        doc.CLIPS.mkdir(parents=True, exist_ok=True)
        for c in clips:
            f = doc.CLIPS / f"{c}.mp4"
            if not f.exists():
                r = requests.get(cat[c]["url"], timeout=120)
                r.raise_for_status()
                f.write_bytes(r.content)
                time.sleep(1)
    print(what, len(takes), "takes,", len(pics), "pictures,", len(clips), "clips")


if __name__ == "__main__":
    main(*sys.argv[1:])
