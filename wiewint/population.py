"""Population ranking Short: how many of one animal live in each country, counting up to #1.

    python3 population.py elephant --storyboard   # key frames as one image (for approval)
    python3 population.py elephant                # finished mp4 + description

Data (with a source per country) lives in populations.json. Countries are shown from the
smallest number to the largest; each gets its flag, a count-up number and the survey year,
and joins a leaderboard at the bottom. Reuses the drawing helpers and sound of montage.py.
"""
from __future__ import annotations

import argparse
import functools
import json
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image, ImageEnhance, ImageFilter

import montage as M
import photos
import voice

HERE = Path(__file__).resolve().parent
DATA = HERE / "populations.json"
FLAGS = photos.DIR / "flags"
W, H, FPS = M.W, M.H, M.FPS
GREY = (200, 200, 200)


def load(animal: str) -> dict:
    d = json.loads(DATA.read_text())[animal]
    d["countries"] = sorted(d["countries"], key=lambda c: c["count"])
    return d


# ----------------------------------------------------------------------------- flags
def fetch_flags(countries: list[dict]) -> None:
    """Download flag PNG thumbnails (standard width 640) from Wikimedia Commons."""
    import os
    FLAGS.mkdir(parents=True, exist_ok=True)
    meta_file = FLAGS / "credits.json"
    meta = json.loads(meta_file.read_text()) if meta_file.exists() else {}
    need = [c for c in countries if not (FLAGS / f"{c['name']}.png").exists()]
    if need:
        old = os.environ.get("PHOTO_WIDTH")
        os.environ["PHOTO_WIDTH"] = "640"
        found = {x["title"]: x for x in photos.info([c["flag"] for c in need])}
        os.environ.pop("PHOTO_WIDTH") if old is None else os.environ.__setitem__("PHOTO_WIDTH", old)
        for c in need:
            x = found[c["flag"]]
            (FLAGS / f"{c['name']}.png").write_bytes(photos._open(x["url"], timeout=60))
            meta[c["name"]] = x
            meta_file.write_text(json.dumps(meta, indent=1))
            time.sleep(1)
            print("flag", c["name"], x["license"])


@functools.lru_cache(None)
def flag(name: str, w: int) -> Image.Image:
    im = Image.open(FLAGS / f"{name}.png").convert("RGBA")
    im = im.resize((w, int(im.height * w / im.width)), Image.LANCZOS)
    b = max(3, w // 60)
    out = Image.new("RGBA", (im.width + 2 * b, im.height + 2 * b), (255, 255, 255, 255))
    out.alpha_composite(im, (b, b))
    sh = Image.new("RGBA", (out.width + 40, out.height + 40), (0, 0, 0, 0))
    sh.paste((0, 0, 0, 170), (20, 26, 20 + out.width, 26 + out.height))
    sh = sh.filter(ImageFilter.GaussianBlur(10))
    sh.alpha_composite(out, (20, 20))
    return sh


def flag_credits(names: list[str]) -> list[str]:
    meta_file = FLAGS / "credits.json"
    meta = json.loads(meta_file.read_text()) if meta_file.exists() else {}
    return [f'"{meta[n]["title"].removeprefix("File:")}" ({meta[n]["page"]}), {meta[n]["license"]}'
            for n in names if n in meta]


# ----------------------------------------------------------------------------- script + timing
ORDINAL = {1: "one", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 7: "seven", 8: "eight",
           9: "nine", 10: "ten"}


def script(d: dict) -> list[voice.Line]:
    n = len(d["countries"])
    lines = [voice.Line("hook", f"Which country has the most {d['plural']}? Let's count!")]
    for i, c in enumerate(d["countries"]):
        rank = n - i
        num = f"{c['count']:,}"
        if rank == 1:
            lines.append(voice.Line(f"c{i}", f"And number one... {c['name']}! {num} {d['plural']}!"))
        else:
            lines.append(voice.Line(f"c{i}", f"Number {ORDINAL[rank]}: {c['name']}. "
                                             f"{'About ' if c['approx'] else ''}{num}."))
    lines.append(voice.Line("cta", "Is your country on the list? Which animal should we count next?"))
    return lines


def estimate(lines):
    for ln in lines:   # rough length without TTS, for --no-voice dry runs
        ln.audio = np.zeros(int(len(ln.text.split()) * 0.36 * voice.SR), np.float32)
    return lines


@dataclass
class Seg:
    kind: str
    start: int
    end: int
    i: int = -1


class Video:
    def __init__(self, animal: str, lines: list[voice.Line]):
        self.d = load(animal)
        self.cs = self.d["countries"]
        self.lines = {ln.key: ln for ln in lines}
        self.segs, self.voice_at, t = [], {}, 0
        sec = lambda s: int(round(s * FPS))

        def add(kind, dur, key, i=-1, delay=0.1):
            nonlocal t
            self.voice_at[key] = t + sec(delay)
            self.segs.append(Seg(kind, t, t + sec(dur), i))
            t += sec(dur)

        add("hook", max(2.2, self.lines["hook"].duration + 0.3), "hook")
        for i in range(len(self.cs)):
            last = i == len(self.cs) - 1
            add("final" if last else "country", self.lines[f"c{i}"].duration + (1.4 if last else 0.35), f"c{i}", i,
                delay=0.15)
        add("cta", self.lines["cta"].duration + 1.2, "cta")
        self.total = t
        self.peak = max(c["count"] for c in self.cs)
        self.bg = self._background()

    # ------------------------------------------------------------------ drawing
    def _background(self) -> Image.Image:
        im = M.photo(self.d["photo"], 1)
        im = M.cover(im, int(W * 1.15), int(H * 1.15), fx=0.5, fy=0.45)
        im = im.filter(ImageFilter.GaussianBlur(9))
        return ImageEnhance.Brightness(im).enhance(0.42).convert("RGBA")

    def background(self, f: int) -> Image.Image:
        z = f / max(1, self.total)
        dx, dy = int(0.15 * W * z * 0.6), int(0.15 * H * z * 0.4)
        return self.bg.crop((dx, dy, dx + W, dy + H)).copy()

    def board(self, canvas, upto: int, grow_t: float):
        """Leaderboard rows for countries 0..upto (newest on top), bars scaled to the largest count."""
        row_h = 66
        for k, i in enumerate(range(upto, -1, -1)):
            c = self.cs[i]
            y = 1460 + k * row_h
            frac = c["count"] / self.peak * (M.ease_out(M.clamp(grow_t / 0.6)) if i == upto else 1)
            M.paste(canvas, flag(c["name"], 64), 95, y)
            M.paste(canvas, M.text_fit(c["name"].upper(), 34, 230), 270, y)
            bar_w = max(6, int(frac * 470))
            col = M.GOLD if i == upto else (230, 230, 230)
            canvas.alpha_composite(M.rounded(bar_w, 30, 15, col + (235,)), (400, y - 15))
            M.paste(canvas, M.text(f"{c['count']:,}", 30, shadow=False), 400 + bar_w + 75, y)

    def country(self, canvas, s: Seg, t: float, final=False):
        c, n = self.cs[s.i], len(self.cs)
        rank = n - s.i
        if final:
            M.paste(canvas, M.rays(), W // 2, 640, alpha=M.clamp(t / 0.6) * 0.8, angle=t * 12)
        M.paste(canvas, M.text(f"#{rank}", 150 if final else 120, M.GOLD if final else M.WHITE, italic=True),
                W // 2, 300, scale=M.pop(t - 0.05))
        fw = 520 if final else 440
        slide = 1 - M.ease_out(M.clamp(t / 0.35))
        M.paste(canvas, flag(c["name"], fw), W // 2 + slide * W, 620)
        M.paste(canvas, M.text_fit(c["name"].upper(), 120, 900), W // 2, 870, scale=M.pop(t - 0.2))
        k = M.ease_out(M.clamp((t - 0.35) / (1.6 if final else 1.1)))
        shown = int(round(c["count"] * k, -1 if k < 1 else 0))
        num = ("~" if c["approx"] else "") + f"{shown:,}"
        M.paste(canvas, M.text_fit(num, 180, 960, M.GOLD), W // 2, 1060, alpha=M.clamp((t - 0.3) / 0.15))
        M.paste(canvas, M.text(self.d["plural"].upper(), 58), W // 2, 1190, alpha=M.clamp((t - 0.4) / 0.2))
        M.paste(canvas, M.text(c["label"], 34, GREY, shadow=False), W // 2, 1265, alpha=M.clamp((t - 0.5) / 0.2))
        if not final:
            self.board(canvas, s.i, t - 0.4)

    def frame(self, f: int) -> Image.Image:
        canvas = self.background(f)
        s = next(x for x in self.segs if x.start <= f < x.end) if f < self.total else self.segs[-1]
        t = (f - s.start) / FPS
        if s.kind == "hook":
            cut = M.cutout(self.d["photo"], 1)
            fit = min(0.9, 0.92 * W / cut.width, 1050 / cut.height)
            M.paste(canvas, cut, W // 2, 1300, scale=fit * M.pop(t - 0.1, 0.4))
            words = self.d["title"].split()
            half = (len(words) + 1) // 2
            for j, part in enumerate((" ".join(words[:half]), " ".join(words[half:]))):
                M.paste(canvas, M.text_fit(part, 96, 980, M.GOLD if j else M.WHITE), W // 2, 360 + j * 130,
                        scale=M.pop(t - 0.15 * j))
        elif s.kind in ("country", "final"):
            self.country(canvas, s, t, final=s.kind == "final")
        else:  # cta: full leaderboard + question
            M.paste(canvas, M.text_fit("IS YOUR COUNTRY", 96, 960), W // 2, 420, scale=M.pop(t))
            M.paste(canvas, M.text_fit("ON THE LIST?", 96, 960, M.GOLD), W // 2, 550, scale=M.pop(t - 0.1))
            M.paste(canvas, M.text_fit("WHICH ANIMAL NEXT?", 64, 900), W // 2, 760,
                    alpha=M.clamp((t - 0.6) / 0.3))
            self.board(canvas, len(self.cs) - 1, 9)
        return canvas.convert("RGB")

    # ------------------------------------------------------------------ audio
    def audio(self) -> np.ndarray:
        total = self.total / FPS
        ev = [(self.voice_at[k] / FPS, ln.audio, 1.0) for k, ln in self.lines.items()]
        for s in self.segs:
            if s.kind in ("country", "final"):
                ev.append((s.start / FPS, voice.sfx_whoosh(), 0.5))
                ev.append((s.start / FPS + (1.95 if s.kind == "final" else 1.45), voice.sfx_ding(), 0.45))
            if s.kind == "final":
                ev.append((s.start / FPS, M.sfx_boom(1.2), 0.7))
        out = voice.mix(total, ev)
        bed = M.beat(total, bpm=124)[: len(out)]
        return np.tanh((out + 0.16 * bed[: len(out)]) * 1.05) * 0.9


def description(v: Video) -> str:
    d = v.d
    names = [c["name"] for c in v.cs]
    src = "\n".join(f"{c['name']}: {c['count']:,} – {c['source']}" for c in v.cs)
    tags = ["#animals", "#wildlife", "#" + d["plural"], "#ranking", "#didyouknow", "#shorts", "#fyp"]
    return (f"{d['title'].title()} 🌍 Watch until #1 and tell us: is your country on the list? 👇\n\n"
            + " ".join(tags) + f"\n\nNumbers (latest survey per country; {d['note'][0].lower() + d['note'][1:]})\n"
            + src + "\n\nPhoto (Wikimedia Commons; blurred and colour-graded):\n"
            + "\n".join(photos.credits([d["photo"]])) + "\nFlags (Wikimedia Commons):\n"
            + "\n".join(flag_credits(names)) + "\nThis video is licensed CC BY-SA 4.0.\n")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("animal")
    ap.add_argument("--storyboard", action="store_true")
    ap.add_argument("--no-voice", action="store_true")
    a = ap.parse_args(argv)
    t0 = time.time()
    d = load(a.animal)
    fetch_flags(d["countries"])
    lines = estimate(script(d)) if a.no_voice else voice.synthesize(script(d), speed=M.SPEED)
    v = Video(a.animal, lines)
    M.OUT.mkdir(parents=True, exist_ok=True)
    name = f"pop_{a.animal}"
    if a.storyboard:
        picks = [int(s.start + 0.8 * (s.end - s.start)) for s in v.segs if s.kind != "country" or s.i in (0, 3)]
        thumbs = [v.frame(f).resize((W // 3, H // 3), Image.LANCZOS) for f in picks]
        sheet = Image.new("RGB", (len(thumbs) * (W // 3 + 12), H // 3), (20, 20, 20))
        for i, im in enumerate(thumbs):
            sheet.paste(im, (i * (W // 3 + 12), 0))
        sheet.save(M.OUT / f"{name}_storyboard.png")
        print("storyboard:", M.OUT / f"{name}_storyboard.png", f"({v.total / FPS:.1f} s)")
    else:
        M.render(v, M.OUT / f"{name}.mp4", M.OUT / f"{name}.wav")
        (M.OUT / f"{name}.txt").write_text(description(v))
        (M.OUT / f"{name}.wav").unlink()
        print("video:", M.OUT / f"{name}.mp4", f"({v.total / FPS:.1f} s)")
    print(f"done in {time.time() - t0:.0f} s")


if __name__ == "__main__":
    main()
