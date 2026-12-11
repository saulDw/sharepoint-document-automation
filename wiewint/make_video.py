"""One command, one finished TikTok video:

    python make_video.py lion tiger            # full quality
    python make_video.py lion tiger --fast     # quick preview (half res, 1 sample)
    python make_video.py --group wolf grizzly  # 1 vs N: how many wolves to beat 1 grizzly?

Voice (Kokoro TTS) -> timeline -> Blender render -> sound effects + voice mix -> mp4,
plus a description.txt with hashtags and the model credits (CC BY requires them).
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import assets  # noqa: E402
import fight  # noqa: E402
import matchup  # noqa: E402
import voice  # noqa: E402

OUT = HERE / "out" / "videos"


def audio_track(tl: fight.Timeline):
    F = fight.FPS
    events = [(tl.line_at[ln.key] / F, ln.audio, 1.0) for ln in tl.lines if ln.key in tl.line_at]
    events.append(((tl.fight + 8) / F, voice.sfx_whoosh(0.6), 0.35))
    for n, hit in enumerate(tl.clashes):
        events.append(((hit - 12) / F, voice.sfx_whoosh(0.4, seed=n + 2), 0.3))
        events.append((hit / F, voice.sfx_impact(seed=n), 0.55 + 0.15 * n))
    events.append((tl.result / F, voice.sfx_ding(), 0.5))
    return voice.mix(tl.seconds, events)


def description(A: dict, B: dict, result: dict, ka: str, kb: str, group: bool = False) -> str:
    tags = ["#whowins", "#animals", "#wildlife", "#animalfight", "#versus",
            f"#{A['name'].lower()}", f"#{B['name'].lower()}", "#fyp"]
    title = (f"How many {A['plural'].lower()} does it take to beat 1 {B['name'].lower()}?" if group
             else f"{A['name']} vs {B['name']}: who wins?")
    return (f"{title} 🤔 {result['reason']} Disagree? Tell us in the comments! 👇\n\n"
            + " ".join(tags) + "\n\n3D models (CC BY 4.0):\n" + assets.credits([ka, kb, *assets.PROPS]) + "\n")


def main(argv=None):
    p = argparse.ArgumentParser(description="Who wins? one-command video")
    p.add_argument("animal_a")
    p.add_argument("animal_b")
    p.add_argument("--group", action="store_true", help="1 vs N: how many A does it take to beat 1 B?")
    p.add_argument("--fast", action="store_true", help="half resolution, 1 sample, less grass")
    p.add_argument("--samples", type=int, default=4)
    p.add_argument("--voice", default=voice.VOICE)
    p.add_argument("--storyboard", action="store_true", help="only render 5 key frames (for approval)")
    args = p.parse_args(argv)
    t0 = time.time()

    db = matchup.load_animals()
    A, B = matchup.find(db, args.animal_a), matchup.find(db, args.animal_b)
    fields = [f for f, _, _ in fight.STATS_ROWS]
    if args.group:
        result = matchup.group_duel(A, B)
        lines = voice.group_script(A, B, result, fields)
    else:
        result = matchup.duel(A, B)
        lines = voice.script(A, B, result, fields)
    lines = voice.synthesize(lines, voice=args.voice)

    scale, samples, grass = (0.5, 1, 0.5) if args.fast else (1.0, args.samples, 1.0)
    if args.storyboard:
        scale, samples = 0.5, 8
    build = fight.build_group if args.group else fight.build
    result, ka, kb, tl = build(args.animal_a, args.animal_b, scale, samples, grass, lines=lines)
    name = ("group_" if args.group else "") + f"{ka}_{kb}" + ("_preview" if args.fast else "") + ("_sb" if args.storyboard else "")
    work = OUT / name
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    print(f"video length {tl.seconds:.1f} s, {tl.end} frames", flush=True)

    if args.storyboard:
        fight.render_frames(work / "frames", tl.storyboard)
        inputs = sum([["-i", str(work / "frames" / f"f{f:04d}.png")] for f in tl.storyboard], [])
        sheet = OUT / f"{name}_storyboard.png"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *inputs, "-filter_complex",
                        f"hstack=inputs={len(tl.storyboard)}", str(sheet)], check=True)
        print(f"storyboard: {sheet}")
        return

    wav = work / "audio.wav"
    voice.write_wav(wav, audio_track(tl))
    fight.render_frames(work / "frames", range(tl.end))

    mp4 = OUT / f"{name}.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(fight.FPS),
                    "-i", str(work / "frames" / "f%04d.png"), "-i", str(wav),
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18", "-preset", "medium",
                    "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart", str(mp4)], check=True)
    (OUT / f"{name}.txt").write_text(description(A, B, result, ka, kb, args.group), encoding="utf-8")
    shutil.rmtree(work / "frames")
    print(f"video: {mp4}\ndescription: {OUT / (name + '.txt')}\ndone in {(time.time() - t0) / 60:.1f} min")


if __name__ == "__main__":
    main()
