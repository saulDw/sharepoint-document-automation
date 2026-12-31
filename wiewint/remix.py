#!/usr/bin/env python3
"""Give finished videos new music without rendering the pictures again.

    python3 remix.py plan                 # choose a piece per scheduled video (music_plan.json): never twice within 4 videos
    python3 remix.py mix [names...]       # new sound track for those mp4s (all scheduled ones without names)
"""
from __future__ import annotations

import fcntl
import json
import subprocess
import sys
import time
from pathlib import Path

import matchup
import music
import voice
import youtube_upload as Y

PLAN = music.HERE / "music_plan.json"
DONE = Y.VIDEOS / "remixed.json"


def scheduled() -> list[str]:
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    s = Y.load_state()
    return [k[:-4] for k in sorted((k for k, v in s.items() if (v.get("publishAt") or "") > now), key=lambda k: s[k]["publishAt"])]


def kind(name: str) -> str:
    if name.endswith("_photo") or name.startswith("awc_"):
        return "fight"
    if name.startswith("pop_"):
        return "ranking"
    if name.startswith("quiz_"):
        return "quiz"
    d = json.loads((music.HERE / "stories.json").read_text())[name.split("_", 1)[1]]
    return d.get("chords", "hope")


def make_plan(names: list[str], old: dict | None = None) -> dict:
    """In queue order: the piece of this kind that was heard longest ago."""
    plan, last = dict(old or {}), {}
    for i, n in enumerate(names):
        if n not in plan:
            opts = music.KINDS[kind(n)]
            plan[n] = min(opts, key=lambda p: (last.get(p, -99), opts.index(p)))
        last[plan[n]] = i
    return plan


def build(name: str):
    if name.endswith("_photo"):
        import montage
        a, b = next((a, b) for a in matchup.load_animals() for b in matchup.load_animals() if f"{a}_{b}_photo" == name)
        v = montage.Video(a, b)
        return montage.Video(a, b, voice.synthesize(montage.script(v.A, v.B, v.result), speed=montage.SPEED))
    head, key = name.split("_", 1)
    if head == "pop":
        import population
        return population.Video(key)
    if head == "quiz":
        import quiz
        return quiz.Quiz(key)
    import story
    return story.Story(key)


def seconds(p: Path) -> float:
    return float(subprocess.check_output(["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries", "stream=duration",
                                          "-of", "csv=p=0", str(p)]))


def mix(name: str) -> str:
    mp4, v = Y.VIDEOS / f"{name}.mp4", build(name)
    total = v.total / 30 if isinstance(v.total, int) else v.total
    if abs(total - seconds(mp4)) > 0.12:
        return f"SKIP {name}: timing changed ({total:.2f} s, file {seconds(mp4):.2f} s), render it again"
    wav, new = mp4.with_suffix(".mix.wav"), mp4.with_suffix(".mix.mp4")
    voice.write_wav(wav, v.audio()[: int(seconds(mp4) * voice.SR)])
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(mp4), "-i", str(wav), "-map", "0:v", "-map", "1:a", "-c:v", "copy",
                    "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(new)], check=True)
    wav.unlink()
    new.replace(mp4)
    return f"ok {name}: {music.pick(kind(name), name)}"


def main():
    if sys.argv[1:2] == ["plan"]:
        old = json.loads(PLAN.read_text()) if PLAN.exists() else {}
        PLAN.write_text(json.dumps(make_plan(scheduled(), old), indent=1) + "\n")
        print(PLAN.read_text())
    elif sys.argv[1:2] == ["mix"]:
        for n in sys.argv[2:] or scheduled():
            done = json.loads(DONE.read_text()) if DONE.exists() else []
            if n in done:
                continue
            r = mix(n)
            print(r, flush=True)
            if r.startswith("ok"):
                with open(DONE.with_suffix(".lock"), "w") as lock:       # several runs may work side by side
                    fcntl.flock(lock, fcntl.LOCK_EX)
                    done = json.loads(DONE.read_text()) if DONE.exists() else []
                    DONE.write_text(json.dumps(done + [n]))
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
