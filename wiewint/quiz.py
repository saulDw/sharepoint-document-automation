"""Animal quizzes with real photos and a countdown. Three different games (quizzes.json, "mode"):

zoom       guess the animal: the photo starts as an extreme close-up and slowly zooms out
versus     two animals, one question (heavier, faster, stronger bite): the numbers appear after the countdown
truefalse  a spoken claim about an animal: true or false, then why
edition    the channel's first quiz genre (June 2026): 18 s, three animals around a theme, moving footage, a timer

    python3 quiz.py zoom1 --storyboard
    python3 quiz.py zoom1            # out/videos/quiz_zoom1.mp4 + .txt
"""
from __future__ import annotations

import argparse
import json
import subprocess
from dataclasses import dataclass
from multiprocessing import Pool
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw

import matchup
import montage as M
import music
import photos
import story
import voice
from population import wrap

HERE = Path(__file__).resolve().parent
W, H, FPS = 1080, 1920, 30
HOOK, OUTRO, MIN_LEN = 2.8, 3.4, 61.0
GREEN, RED = (60, 200, 95), (232, 62, 62)
LEVELS = (("EASY", GREEN), ("MEDIUM", (245, 160, 40)), ("HARD", RED))
BOX = (350, 1010)                 # edition: y and height of the footage; all text stands above or below it
EDITION = ((5.6, 3.8), (5.4, 3.6), (7.0, 3.8))      # length of each round and when its answer appears: 18 s
UNIT = {"weight_kg": ("WHICH ONE IS HEAVIER?", "kg"), "speed_kmh": ("WHICH ONE IS FASTER?", "km/h"),
        "bite_N": ("WHO BITES HARDER?", "newton")}
NAMES = {"snowleopard": "Snow leopard", "bull": "Bull", "grizzly": "Grizzly bear"}


def load(key: str) -> dict:
    return json.loads((HERE / "quizzes.json").read_text())[key]


def name(k: str) -> str:
    return NAMES.get(k, k.capitalize())


@dataclass
class Seg:
    kind: str
    start: float
    dur: float
    i: int = -1
    think: float = 0.0            # seconds into the round when the answer appears


def claim_bottom(lines: int) -> int:
    """First pixel row under a true/false claim; the animal's head starts here."""
    return 330 + 112 * (lines - 1) + 75


class Quiz:
    def __init__(self, key: str):
        self.key, self.d = key, load(key)
        self.mode, self.rounds = self.d["mode"], self.d["rounds"]
        self.db = matchup.load_animals()
        self.lines = [voice.Line("hook", self.d["say"])]
        if self.mode == "edition":
            self.lines += [voice.Line("a", r["name"] + ".") for r in self.rounds] + [voice.Line("end", self.d["ask"])]
            voice.synthesize(self.lines, voice=self.d.get("voice", "am_michael"), speed=1.1)
            story.fetch_clips({"scenes": [{"shots": self.rounds}]})
            self.segs, self.total = [], 0.0
            for i, (dur, think) in enumerate(EDITION):
                self.segs.append(Seg("round", self.total, dur, i, think))
                self.total += dur
            return
        for r in self.rounds:
            if self.mode == "truefalse":
                self.lines += [voice.Line("q", r["claim"]), voice.Line("a", ("True. " if r["true"] else "False. ") + r["why"])]
        voice.synthesize(self.lines, voice=self.d.get("voice", "am_michael"), speed=1.05)
        segs = [Seg("hook", 0, max(HOOK, self.lines[0].duration + 0.5))]
        for i in range(len(self.rounds)):
            if self.mode == "truefalse":
                q, a = self.lines[1 + 2 * i], self.lines[2 + 2 * i]
                think = q.duration + 2.6
                segs.append(Seg("round", 0, think + a.duration + 0.7, i, think))
            else:
                segs.append(Seg("round", 0, 6.6, i, 4.6))
        segs.append(Seg("outro", 0, OUTRO))
        extra = max(0.0, MIN_LEN - sum(s.dur for s in segs)) / len(self.rounds)
        t = 0.0
        for s in segs:
            if s.kind == "round":
                s.dur += extra
                s.think += 0.6 * extra
            s.start, t = t, t + s.dur
        self.segs, self.total = segs, t

    # ------------------------------------------------------------------ pictures
    def frame(self, n: int) -> Image.Image:
        t = n / FPS
        s = next((s for s in self.segs if s.start <= t < s.start + s.dur), self.segs[-1])
        u = t - s.start
        if self.mode == "edition":
            return self._edition(self.rounds[s.i], u, s).convert("RGB")
        if s.kind == "round":
            c = getattr(self, "_" + self.mode)(self.rounds[s.i], u, s)
            self.header(c, s, u)
        else:
            c = self.title(s, u)
        return c.convert("RGB")

    def title(self, s, u) -> Image.Image:
        """Opening and closing: a wall of the animals in this quiz (hidden behind colour in the zoom game)."""
        rs = (self.rounds + [{**self.rounds[0], "photo": 1}])[:8]          # always 8 tiles
        keys = [r.get("animal") or r["pair"][0] for r in rs]
        c = Image.new("RGBA", (W, H), (0, 0, 0, 255))
        for j, k in enumerate(keys):
            i = rs[j].get("photo", 0)
            hide = self.mode == "zoom" and s.kind == "hook"
            c.paste(M.shot(k, i, W // 2, H // 4, 1.05 + 0.03 * u + (6 if hide else 0),
                           at=(*rs[j]["at"], 1) if hide else None), ((j % 2) * W // 2, (j // 2) * H // 4))
        c.alpha_composite(Image.new("RGBA", (W, H), (10, 10, 25, 120)))
        parts = self.d["title"] if s.kind == "hook" else [f"HOW MANY OUT OF {len(self.rounds)}?", self.d["rank"]]
        M.paste(c, M.rounded(1000, 470, 50, (12, 12, 20, 215), outline=M.GOLD, width=6), W / 2, 900, scale=M.pop(u))
        for j, p in enumerate(parts):
            M.paste(c, M.text_fit(p, 120, 900, M.GOLD if j else M.WHITE), W / 2, 805 + 190 * j, scale=M.pop(u - 0.12 * (j + 1)))
        return c

    def header(self, c, s, u):
        M.paste(c, M.rounded(300, 92, 46, (12, 12, 18, 215)), W / 2, 150)
        M.paste(c, M.text(f"{s.i + 1} / {len(self.rounds)}", 52, M.GOLD, shadow=False), W / 2, 150)
        left = s.think - u                    # shrinking ring with the last three seconds
        if 0 < left <= 3:
            r = 92
            ring = Image.new("RGBA", (2 * r + 20, 2 * r + 20), (0, 0, 0, 0))
            d = ImageDraw.Draw(ring)
            d.ellipse((10, 10, 2 * r + 10, 2 * r + 10), fill=(12, 12, 18, 225))
            d.arc((14, 14, 2 * r + 6, 2 * r + 6), -90, -90 + 360 * left / 3, fill=M.GOLD, width=14)
            M.paste(ring, M.text(str(int(np.ceil(left))), 92, shadow=False), r + 10, r + 10,
                    scale=1 + 0.25 * (left % 1) ** 3)
            M.paste(c, ring, W / 2, 1500 if self.mode != "versus" else H / 2)

    def _zoom(self, r, u, s):
        k, i = r["animal"], r.get("photo", 0)
        p = M.clamp(u / s.think)
        z = r.get("zoom", 9) * (1.0 / r.get("zoom", 9)) ** (0.62 * p * p) if u < s.think else None
        if z is None:
            z0 = r.get("zoom", 9) ** 0.38
            z = M.lerp(z0, 1.0, M.ease_out(M.clamp((u - s.think) / 0.6)))
        at = (*r["at"], M.clamp(np.log(z) / (0.38 * np.log(r.get("zoom", 9)))))      # the reveal moves to the head
        c = M.shot(k, i, W, H, z, at=at).convert("RGBA")
        if u < s.think:
            M.paste(c, M.text_fit("WHO AM I?", 110, 900, stroke=8), W / 2, 330, scale=M.pop(u - 0.1))
        else:
            self.answer(c, name(k).upper(), u - s.think)
        return c

    def answer(self, c, txt, t, col=M.GOLD, y=1500):
        lab = M.text_fit(txt, 130, 880, col)
        M.paste(c, M.rounded(lab.width + 90, 220, 44, (12, 12, 20, 220), outline=col, width=6), W / 2, y, scale=M.pop(t))
        M.paste(c, lab, W / 2, y, scale=M.pop(t - 0.05))

    def _versus(self, r, u, s):
        f = r["field"]
        c = Image.new("RGBA", (W, H))
        vals = [self.db[k][f] for k in r["pair"]]
        done = u >= s.think
        for j, k in enumerate(r["pair"]):
            i = r.get("photos", [0, 0])[j]
            im = M.shot_below(k, i, W, H // 2, 200 if j else 350, 1.05 + 0.02 * u, 0 if j else 190).convert("RGBA")
            win = vals[j] == max(vals)
            if done and not win:
                g = im.convert("L").convert("RGBA")
                im = Image.blend(im, Image.blend(g, Image.new("RGBA", im.size, (0, 0, 0, 255)), 0.45), M.clamp((u - s.think) / 0.3))
            slide = (1 - M.ease_out(M.clamp(u / 0.35))) * W * (-1 if j else 1)
            c.paste(im, (int(slide), j * H // 2))
            y = 1080 if j else 840
            if not done:                 # the number takes the place of the name, never on a face
                M.paste(c, M.text_fit(name(k).upper(), 96, 860), W / 2, y if j else 830, alpha=M.clamp(u / 0.4))
            if done:
                a = self.db[k]
                q = M.ease_out(M.clamp((u - s.think) / 0.8))
                v = f"{'~' if f in a['uncertain'] else ''}{vals[j] * q:,.0f} {UNIT[f][1]}"
                self.answer(c, v, u - s.think, GREEN if win else RED, y if j else 855)
        d = ImageDraw.Draw(c)
        d.rectangle((0, H // 2 - 6, W, H // 2 + 6), fill=(255, 255, 255, 255))
        if not done:
            M.paste(c, M.text_fit(UNIT[f][0], 92, 980, M.GOLD, stroke=8), W / 2, 300, scale=M.pop(u - 0.2))
        return c

    def _truefalse(self, r, u, s):
        k, i = r["animal"], r.get("photo", 0)
        lines = wrap(r["claim"], 84, 940)
        c = M.shot_below(k, i, W, H, claim_bottom(len(lines)), 1.03 + 0.012 * u, H - 1380).convert("RGBA")
        c.alpha_composite(M.gradient(900, 0.75, 0.0), (0, 0))
        c.alpha_composite(M.gradient(800, 0.0, 0.8), (0, H - 800))
        for j, ln in enumerate(lines):
            M.paste(c, M.text_fit(ln, 84, 960), W / 2, 330 + 112 * j, alpha=M.clamp((u - 0.1 * j) / 0.25))
        if u < s.think:
            for x, lab, col in ((285, "TRUE", GREEN), (795, "FALSE", RED)):
                M.paste(c, M.rounded(440, 170, 50, col + (235,)), x, 1710)
                M.paste(c, M.text(lab, 88, shadow=False), x, 1710)
        else:
            t = u - s.think
            M.paste(c, M.text("TRUE" if r["true"] else "FALSE", 230, GREEN if r["true"] else RED, stroke=16), W / 2, 1480,
                    scale=2.2 - 1.2 * M.ease_out(M.clamp(t / 0.22)), angle=8, alpha=M.clamp(t / 0.12))
            for j, ln in enumerate(wrap(r["why"], 64, 940)):
                M.paste(c, M.text_fit(ln, 64, 960), W / 2, 1670 + 86 * j, alpha=M.clamp((t - 0.35) / 0.25))
        return c

    def _edition(self, r, u, s):
        y0, h = BOX
        v = story.clip_view(r, u, s.dur, h)
        if "gamma" in r:                        # lift a dark clip
            v = 255 * (np.clip(v, 0, 255) / 255) ** r["gamma"]
        back = cv2.resize(cv2.GaussianBlur(cv2.resize(v, (54, 96)), (0, 0), 5), (W, H), interpolation=cv2.INTER_CUBIC) * 0.38
        back[y0:y0 + h] = v
        c = Image.fromarray(np.clip(back, 0, 255).astype(np.uint8)).convert("RGBA")
        lab, col = LEVELS[s.i]
        d = ImageDraw.Draw(c)
        d.rectangle((0, y0 - 8, W, y0), fill=col)
        d.rectangle((0, y0 + h, W, y0 + h + 8), fill=col)
        for j, p in enumerate(self.d["title"]):
            M.paste(c, M.text_fit(p, 104 if j else 64, 960, M.GOLD if j else M.WHITE), W / 2, 248 if j else 150)
        y = y0 + h + 150
        if u < s.think:
            M.paste(c, M.rounded(330, 96, 48, col + (255,)), 235, y, scale=M.pop(u + 0.2))
            M.paste(c, M.text(lab, 58, shadow=False), 235, y, scale=M.pop(u + 0.2))
            left = s.think - u
            q = 82
            ring = Image.new("RGBA", (2 * q + 20, 2 * q + 20), (0, 0, 0, 0))
            e = ImageDraw.Draw(ring)
            e.ellipse((10, 10, 2 * q + 10, 2 * q + 10), fill=(12, 12, 18, 235))
            e.arc((14, 14, 2 * q + 6, 2 * q + 6), -90, -90 + 360 * left / s.think, fill=M.GOLD, width=14)
            M.paste(ring, M.text(str(int(np.ceil(left))), 88, shadow=False), q + 10, q + 10)
            M.paste(c, ring, W / 2, y, scale=1 + 0.06 * (left % 1) ** 3)
            M.paste(c, M.text(f"{s.i + 1}/{len(self.rounds)}", 84, M.WHITE), 845, y)
        elif s.i == len(self.rounds) - 1 and u > s.think + 1.5:       # the score question replaces the last name
            M.paste(c, M.text_fit(self.d["ask"].upper(), 92, 940, M.GOLD), W / 2, y - 25, scale=M.pop(u - s.think - 1.5))
            M.paste(c, M.text_fit(self.d["rank"], 58, 940), W / 2, y + 85, scale=M.pop(u - s.think - 1.7))
        else:
            self.answer(c, r["name"].upper(), u - s.think, y=y)
        return c

    # ------------------------------------------------------------------ sound
    def audio(self) -> np.ndarray:
        if self.mode == "edition":
            tick, last = voice.sfx_ding()[: int(0.09 * voice.SR)], self.segs[-1]
            ev = [(0.1, self.lines[0].audio, 1.0),
                  (last.start + last.think + 1.6, self.lines[-1].audio, 1.0)]
            for s in self.segs:
                ev += [(s.start + s.think - k, tick, 0.28) for k in (3, 2, 1)]
                ev += [(s.start + s.think, voice.sfx_ding(), 0.5), (s.start + s.think + 0.15, self.lines[1 + s.i].audio, 1.0)]
                if s.i:
                    ev.append((s.start, voice.sfx_whoosh(0.35), 0.35))
            return music.under(voice.mix(self.total, ev), music.pick("quiz", f"quiz_{self.key}"))
        ev = [(0.15, self.lines[0].audio, 1.0)]
        tick = voice.sfx_ding()[: int(0.09 * voice.SR)]
        for s in self.segs[1:-1]:
            ev.append((s.start, voice.sfx_whoosh(0.35), 0.35))
            ev += [(s.start + s.think - k, tick, 0.28) for k in (3, 2, 1) if s.think > k]
            ev.append((s.start + s.think, voice.sfx_ding(), 0.6))
            if self.mode == "truefalse":
                ev += [(s.start + 0.1, self.lines[1 + 2 * s.i].audio, 1.0),
                       (s.start + s.think + 0.15, self.lines[2 + 2 * s.i].audio, 1.0)]
        ev.append((self.segs[-1].start, M.sfx_bell(1.2), 0.4))
        return music.under(voice.mix(self.total, ev), music.pick("quiz", f"quiz_{self.key}"))

    def species(self) -> list[str]:
        return sorted({k for r in self.rounds for k in ([r["animal"]] if "animal" in r else r["pair"])})

    def description(self) -> str:
        if self.mode == "edition":
            cat = json.loads((HERE / "clips.json").read_text())
            return (self.d["yt_title"] + "\n\n" + self.d["text"] + "\n\n" + " ".join("#" + h for h in self.d["hashtags"])
                    + "\n\nFootage (Pixabay):\n"
                    + "\n".join(sorted({f"- {cat[r['clip']]['user']}: {cat[r['clip']]['page']}" for r in self.rounds})) + "\n")
        src = self.d.get("sources", [])
        return (" ".join(self.d["title"]).capitalize() + "\n\n" + self.d["text"] + "\n\n"
                + " ".join("#" + h for h in self.d["hashtags"])
                + ("\n\nSources:\n" + "\n".join("- " + x for x in src) if src else "")
                + "\n\nPhotos (Wikimedia Commons; cropped and colour-graded):\n" + "\n".join(photos.credits(self.species()))
                + "\nThis video is licensed CC BY-SA 4.0.\n")


_Q: Quiz | None = None


def _frame(n: int) -> bytes:
    return _Q.frame(n).tobytes()


def render(q: Quiz, path: Path, workers: int = 2):
    global _Q
    _Q = q
    wav = path.with_suffix(".wav")
    voice.write_wav(wav, q.audio()[: int(q.total * voice.SR)])
    ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                           "-r", str(FPS), "-i", "-", "-i", str(wav), "-c:v", "libx264", "-crf", "20", "-preset", "fast",
                           "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags",
                           "+faststart", str(path)], stdin=subprocess.PIPE)
    with Pool(workers) as pool:
        for b in pool.imap(_frame, range(int(q.total * FPS)), chunksize=4):
            ff.stdin.write(b)
    ff.stdin.close()
    if ff.wait():
        raise RuntimeError("ffmpeg failed")
    wav.unlink()
    path.with_suffix(".txt").write_text(q.description())


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("key")
    ap.add_argument("--storyboard", action="store_true")
    a = ap.parse_args(argv)
    q = Quiz(a.key)
    M.OUT.mkdir(parents=True, exist_ok=True)
    if a.storyboard:
        ts = [0.0] + [x for s in q.segs for x in (s.start + 1.5, s.start + s.think + 0.6)] + [q.total - 0.5] \
            if q.mode == "edition" else [1.5] + [s.start + x for s in q.segs[1:-1] for x in (s.think - 1.4, s.think + 1.2)] + [q.total - 1]
        sheet = Image.new("RGB", (len(ts) // 2 * 218, 2 * 388))
        for j, t in enumerate(ts):
            sheet.paste(q.frame(int(t * FPS)).resize((214, 380)), (j // 2 * 218, j % 2 * 388))
        p = M.OUT / "storyboards" / f"quiz_{a.key}.png"
        p.parent.mkdir(exist_ok=True)
        sheet.save(p)
    else:
        p = M.OUT / f"quiz_{a.key}.mp4"
        render(q, p)
    print(p, f"{q.total:.1f} s")


if __name__ == "__main__":
    main()
