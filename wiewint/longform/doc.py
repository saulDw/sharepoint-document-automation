#!/usr/bin/env python3
"""Long landscape documentaries (1920x1080, 8-12 min) about extinct animals.

    python3 -m longform.doc thylacine --storyboard          # a still of every shot + the timing
    python3 -m longform.doc thylacine --range 60 140        # preview of those seconds
    python3 -m longform.doc thylacine                       # the film -> out/longform/thylacine.mp4 + .txt + .srt

The film is described in longform/<key>.json: scenes with one spoken text (`say`), one or more `shots` and `over` (texts that
appear when a word is spoken: `"on": "word"`). Kinds of shots: `clip` (Pixabay), `photo` and `film` (Commons), `map`, `fly`, `tally`, `dark`.
"""
from __future__ import annotations

import argparse
import functools
import json
import re
import subprocess
from dataclasses import dataclass
from multiprocessing import Pool
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

import montage as M
import music
import voice
from longform import maps

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "out" / "longform"
PICS = ROOT / "assets" / "longform"
CLIPS = ROOT / "assets" / "clips"
W, H, FPS = 1920, 1080, 30
LEAD, TAIL, FADE = 0.3, 0.45, 0.5
INTER = "/usr/share/fonts/opentype/inter/InterDisplay-{}.otf"
AMBER, PAPER, RED = (255, 170, 60), (244, 238, 226), (226, 62, 46)


def load(key: str) -> dict:
    return json.loads((HERE / f"{key}.json").read_text())


# ----------------------------------------------------------------------------- type
@functools.lru_cache(maxsize=256)
def label(s: str, size: int, fill=PAPER, weight: str = "Bold", spacing: int = 0) -> Image.Image:
    f = ImageFont.truetype(INTER.format(weight), size)
    w = int(sum(f.getlength(c) + spacing for c in s)) if spacing else int(f.getlength(s))
    p = size // 2
    im = Image.new("RGBA", (w + 2 * p, int(size * 1.35) + 2 * p), (0, 0, 0, 0))

    def put(d, col):
        if not spacing:
            return d.text((p, p), s, font=f, fill=col)
        x = p
        for c in s:
            d.text((x, p), c, font=f, fill=col)
            x += f.getlength(c) + spacing
    sh = im.copy()
    put(ImageDraw.Draw(sh), (0, 0, 0, 255))
    sh = sh.filter(ImageFilter.GaussianBlur(size / 9))
    im = Image.alpha_composite(Image.alpha_composite(im, sh), sh)
    put(ImageDraw.Draw(im), fill)
    return im


def lay(c: Image.Image, im: Image.Image, x: float, y: float, a: float = 1.0, anchor: str = "l"):
    """Paste a label: its text starts at x (l), is centred on x (m) or ends at x (r); y is the top of the text."""
    if a <= 0.01:
        return
    p = 0
    x = x - {"l": 0, "m": im.width / 2, "r": im.width}[anchor] + p
    if a < 1:
        im = im.copy()
        im.putalpha(im.getchannel("A").point(lambda v: int(v * a)))
    if x <= -im.width or y <= -im.height or x >= c.width or y >= c.height:      # a map label that has left the picture
        return
    c.alpha_composite(im, (max(0, int(x)), max(0, int(y))), (max(0, -int(x)), max(0, -int(y))))


def ease(t: float) -> float:
    t = min(1.0, max(0.0, t))
    return t * t * (3 - 2 * t)


# ----------------------------------------------------------------------------- shots: each returns an RGB float array
def cam_box(cam, u: float):
    a, b = cam[0], cam[-1]
    k = ease(u) * 0.5 + u * 0.5
    return [a[i] + (b[i] - a[i]) * k for i in range(3)]


def crop(img: np.ndarray, cx: float, cy: float, h: float) -> np.ndarray:
    """The 16:9 part of a picture around (cx, cy) that is `h` picture heights high, moved inside the picture."""
    ih, iw = img.shape[:2]
    bh = min(h * ih, ih, iw * 9 / 16)
    bw = bh * 16 / 9
    x, y = np.clip(cx * iw, bw / 2, iw - bw / 2), np.clip(cy * ih, bh / 2, ih - bh / 2)
    s = W / bw
    return cv2.warpAffine(img, np.array([[s, 0, W / 2 - s * x], [0, s, H / 2 - s * y]], np.float32), (W, H),
                          flags=cv2.INTER_AREA if s < 0.8 else cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)


GRADES = {"dark": (0.62, 0.9, (0.96, 1.0, 1.06)), "cold": (0.8, 0.75, (0.90, 1.0, 1.12)), "warm": (0.95, 0.95, (1.08, 1.0, 0.88)),
          "night": (0.36, 0.55, (0.80, 0.98, 1.28)), "old": (0.85, 0.0, (1.10, 1.0, 0.80)), "": (0.9, 0.95, (1.0, 1.0, 1.0))}


def grade(img: np.ndarray, name: str) -> np.ndarray:
    k, sat, tint = GRADES[name]
    g = img.mean(-1, keepdims=True)
    x = np.clip((g + (img - g) * sat) / 255, 0, 1)
    x = x + 0.12 * (x - 0.5) * (1 - np.abs(2 * x - 1))              # a little contrast
    return x * k * np.array(tint, np.float32) * 255


def frames_dir(q: dict) -> Path:
    return CLIPS / "wide" / f"{q.get('clip') or 'film_' + q['film']}_{q.get('at', 0)}"


def unpack(q: dict, dur: float, key: str = ""):
    d = frames_dir(q)
    n = int(min(dur, q.get("len", 1e9)) * FPS) + 2               # `len`: only this many seconds, to and fro (three_shot)
    if d.exists() and len(list(d.glob("*.jpg"))) >= n:
        return
    d.mkdir(parents=True, exist_ok=True)
    slow = q.get("speed", 1.0)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", str(q.get("at", 0)), "-i", str(CLIPS / f"{q['clip']}.mp4" if "clip" in q else PICS / key / f"{q['film']}.mp4"), "-vf",
                    f"setpts=PTS/{slow},fps={FPS},scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H}", "-frames:v", str(n),
                    "-q:v", "3", str(d / "%05d.jpg")], check=True)


@functools.lru_cache(maxsize=256)
def count(d: str) -> int:
    return len(list(Path(d).glob("*.jpg")))


def clip_shot(d, q, u, t):
    if "still" in q and not (PICS / d["key"] / f"{q['film']}.mp4").exists():      # the film itself is not here (yet)
        return photo_shot(d, {"photo": q["still"], "cam": [[.5, .42, 1], [.5, .4, .9]]}, u, t)
    p = frames_dir(q)
    n = count(str(p))
    i = min(n, int(t * FPS) + 1)
    img = cv2.imread(str(p / f"{i:05d}.jpg"))[..., ::-1].astype(np.float32)
    return maps.vignette(grade(crop(img, *cam_box(q.get("cam", [[.5, .5, 1], [.5, .5, .94]]), u)), q.get("grade", "old" if "film" in q else "")))


@functools.lru_cache(maxsize=6)
def picture(p: str) -> np.ndarray:
    return np.asarray(Image.open(p).convert("RGB"), np.float32)


@functools.lru_cache(maxsize=1)
def grains() -> np.ndarray:
    r = np.random.default_rng(1).normal(size=(8, H // 2, W // 2)).astype(np.float32)
    return np.stack([cv2.resize(cv2.GaussianBlur(x, (0, 0), 0.7), (W, H)) for x in r]) * 11


def old_film(img: np.ndarray, t: float) -> np.ndarray:
    """Flicker, grain and a scratch now and then: only on historical pictures."""
    i = int(t * 12)
    rng = np.random.default_rng(i)
    img = img * (0.97 + 0.05 * rng.random()) + grains()[i % 8][..., None]
    if rng.random() < 0.25:
        x = int(rng.random() * W)
        img[:, x:x + 2] += 45
    return img


def photo_shot(d, q, u, t):
    p = PICS / d["key"] / f"{q['photo']}.jpg"
    if not p.exists():
        return dark_shot(d, q, u, t)
    img = print_on_table(str(p), q["print"], u) if "print" in q else crop(picture(str(p)), *cam_box(q["cam"], u))
    img = grade(img, q.get("grade", "old"))
    return maps.vignette(old_film(img, t) if q.get("grade", "old") == "old" else img, 0.7)


def print_on_table(p: str, x: float, u: float) -> np.ndarray:
    """A small or upright photo in full, as a print with a white border around `x` (0-1), on a dark blurred copy of itself."""
    img = picture(p)
    ih, iw = img.shape[:2]
    back = cv2.GaussianBlur(cv2.resize(crop(img, .5, .5, 1), (W // 8, H // 8), interpolation=cv2.INTER_AREA), (0, 0), 9)
    back = cv2.resize(back, (W, H), interpolation=cv2.INTER_CUBIC) * 0.28
    s = min(1640 / iw, 900 / ih) * (0.96 + 0.05 * u)
    m = np.array([[s, 0, x * W - s * iw / 2], [0, s, H / 2 - s * ih / 2]], np.float32)
    x0, y0, x1, y1 = (int(v) for v in (m[0, 2], m[1, 2], m[0, 2] + s * iw, m[1, 2] + s * ih))
    shade = np.zeros((H, W), np.float32)
    cv2.rectangle(shade, (x0 - 10, y0 + 6), (x1 + 22, y1 + 34), 1.0, -1)
    back *= 1 - 0.75 * cv2.GaussianBlur(shade, (0, 0), 16)[..., None]
    cv2.rectangle(back, (x0 - 12, y0 - 12), (x1 + 12, y1 + 12), (226, 221, 208), -1)
    pic = cv2.warpAffine(img, m, (W, H), flags=cv2.INTER_CUBIC if s > 0.8 else cv2.INTER_AREA)
    back[max(0, y0):y1, max(0, x0):x1] = pic[max(0, y0):y1, max(0, x0):x1]
    return back


@functools.lru_cache(maxsize=3)
def ground(name: str, sea: float):
    return maps.ground(maps.area(name), sea)


@functools.lru_cache(maxsize=2)
def range_of(key: str, name: str):
    r = load(key)["ranges"][name]
    a = maps.area(r["area"])
    gone = maps.gone_by(a, r["anchors"], r["wobble"])
    if "keep" in r:                                              # south of this latitude the animal stays (Tasmania)
        gone[int(a.px(140, r["keep"])[1]):] = -9e5 if r.get("ago") else 9e5
    return gone, maps.home(a, r["home"][0], *r["home"][1:])


def map_tex(d, q, u):
    """The map picture of this moment, with the moment itself (years) and the sea level."""
    p, m = q.get("pause", [0.08, 0.92]), None
    k = float(np.interp(u, p, [0, 1]))
    if "keys" in q:                                              # [[u, time], ...] for an uneven clock
        time = float(np.interp(u, *zip(*q["keys"])))
    else:
        time = q["time"][0] + (q["time"][1] - q["time"][0]) * k if "time" in q else None
    sea = q.get("sea", 0)
    if isinstance(sea, list):
        sea = round(sea[0] + (sea[1] - sea[0]) * ease(k), 1)
    a = maps.area(q["map"])
    img = ground(q["map"], sea)
    if "range" in q:
        r = d["ranges"][q["range"]]
        gone, inside = range_of(d["key"], q["range"])
        s = -1 if r.get("ago") else 1                            # "ago": the anchors are years before now
        img = maps.with_range(a, img, s * gone, s * time, r["soft"], sea, inside=inside)
    return a, img, time, sea


def map_shot(d, q, u, t):
    a, img, time, sea = map_tex(d, q, u)
    if q.get("fly"):
        lon, lat, height, dist, yaw = (f + (g - f) * u for f, g in zip(q["fly"][0], q["fly"][-1]))
        return maps.vignette(maps.oblique(a, img, sea, lon, lat, height, dist, yaw, q.get("zs", 0.03)), 0.45)
    lon, lat, wd = (f + (g - f) * ease(u) for f, g in zip(q["view"][0], q["view"][-1]))
    return maps.vignette(maps.flat(a, img, lon, lat, wd), 0.45)


def map_over(c, d, q, u, t):
    k = {"map": q["map"]}
    a = maps.area(k["map"])
    if "fly" not in q:
        lon, lat, wd = (f + (g - f) * ease(u) for f, g in zip(q["view"][0], q["view"][-1]))
        for p in q.get("places", []):
            x, y = maps.flat_xy(a, p[1], p[2], lon, lat, wd)
            al = ease((u - (p[3] if len(p) > 3 else 0)) * 6)
            r = 7
            ImageDraw.Draw(c).ellipse((x - r, y - r, x + r, y + r), fill=(*PAPER, int(255 * al))) if al > 0 and p[0][0] != "~" else None
            im = label(p[0].lstrip("~"), 34 if p[0][0] != "~" else 40, weight="SemiBold", spacing=0 if p[0][0] != "~" else 8)
            lay(c, im, x + (2 if p[0][0] != "~" else 0), y - im.height / 2, al, "l" if p[0][0] != "~" else "m")
    if "clock" in q:
        p = q.get("pause", [0.08, 0.92])
        time = float(np.interp(u, *zip(*q["keys"]))) if "keys" in q else q["time"][0] + (q["time"][1] - q["time"][0]) * float(np.interp(u, p, [0, 1]))
        if q["clock"] == "ago":
            s, sub = f"{int(round(time, -2)):,}", "YEARS AGO"
        else:
            s, sub = str(int(time)), q["clock"]
        im = label(s, 120, weight="Black")
        lay(c, im, 60, 745)
        lay(c, label(sub, 34, AMBER, "Bold", 6), 101, 920)
    if q.get("sim", True) and "range" in q:
        lay(c, label("Simplified reconstruction, the exact pattern is not known", 24, (200, 200, 196), "Medium"), 1880, 1010, 0.85, "r")


# ---- the tally: one little tiger for every bounty paid
@functools.lru_cache(maxsize=1)
def tiger(w: int = 22, col=(255, 170, 60)) -> np.ndarray:
    """A small thylacine silhouette, drawn large and scaled down (alpha only)."""
    im = Image.new("L", (880, 520), 0)
    d = ImageDraw.Draw(im)
    d.polygon([(20, 232), (190, 205), (330, 160), (560, 150), (650, 130), (700, 78), (722, 118), (790, 140), (862, 186), (850, 206), (770, 214),
               (712, 236), (672, 300), (640, 330), (650, 470), (612, 470), (590, 345), (560, 340), (566, 470), (528, 470), (512, 322), (360, 318),
               (330, 372), (352, 420), (332, 478), (296, 478), (306, 420), (278, 380), (272, 470), (236, 470), (232, 330), (228, 262), (190, 240)], fill=255)
    for x in range(250, 440, 38):
        d.line((x + 12, 170, x, 262), fill=70, width=12)
    return np.asarray(im.resize((w, int(w * 520 / 880)), Image.LANCZOS), np.float32) / 255


def tally_shot(d, q, u, t):
    cols, rows = q["grid"]
    n = cols * rows
    img = np.empty((H, W, 3), np.float32)
    img[:] = (14, 13, 12)
    s = tiger(22)
    h, w = s.shape
    on = int(n * ease((u - 0.05) / 0.62))
    cw, ch = W * 0.97 / cols, H * 0.94 / rows
    for i in range(n):
        r, c = divmod(i, cols)
        x, y = int(W * 0.015 + c * cw + (cw - w) / 2), int(H * 0.03 + r * ch + (ch - h) / 2)
        col = np.array((62, 54, 46) if i >= on else (240, 150, 50) if on - i > 40 else (255, 90, 60), np.float32)
        img[y:y + h, x:x + w] += s[..., None] * col
    return img


def dark_shot(d, q, u, t):
    img = np.zeros((H, W, 3), np.float32) + np.array((16, 15, 14), np.float32)
    return maps.vignette(img, 0.6)


def three_shot(d, q, u, t):
    """Three clips side by side (a choice)."""
    out = np.zeros((H, W, 3), np.float32) + 10
    w = 616
    for i, p in enumerate(q["three"]):
        im = clip_view(p, t)
        s = p.get("h", 1.0)
        bh = s * H
        bw = bh * w / 760
        x = np.clip(p["cx"] * W, bw / 2, W - bw / 2)
        y = np.clip(p.get("cy", .5) * H, bh / 2, H - bh / 2)
        k = 760 / bh
        v = cv2.warpAffine(im, np.array([[k, 0, w / 2 - k * x], [0, k, 380 - k * y]], np.float32), (w, 760), flags=cv2.INTER_AREA)
        win = q.get("answer")
        dim = 1.0 if win is None or win == i else 0.28
        out[190:950, 18 + i * 634:18 + i * 634 + w] = v * dim * 0.95
        if win == i:
            cv2.rectangle(out, (18 + i * 634, 190), (17 + i * 634 + w, 949), AMBER, 8)
    return out


def clip_view(q, t):
    p = frames_dir(q)
    n = count(str(p))
    i = int(t * FPS) % max(1, 2 * n - 2)                         # forwards and backwards, so a short clip never stands still
    return cv2.imread(str(p / f"{min(i, 2 * n - 2 - i) + 1:05d}.jpg"))[..., ::-1].astype(np.float32)


def draw_shot(d, q, u, t):
    kind = next(k for k in ("clip", "film", "photo", "map", "tally", "three", "dark") if k in q)
    return {"clip": clip_shot, "film": clip_shot, "photo": photo_shot, "map": map_shot, "tally": tally_shot, "three": three_shot, "dark": dark_shot}[kind](d, q, u, t)


# ----------------------------------------------------------------------------- the film
@dataclass
class Seg:
    scene: dict
    line: voice.Line
    start: float
    dur: float
    cuts: list            # start of every shot within the scene


def word_at(line: voice.Line, key: str, nth: int = 0) -> float:
    """When a word is spoken (seconds into the line)."""
    want = re.sub(r"\W", "", key.lower())
    hits = [w[1] for w in line.words if want in re.sub(r"\W", "", w[0].lower())]
    if not hits:
        raise KeyError(f"{key!r} is not in: {line.text}")
    return hits[min(nth, len(hits) - 1)]


class Film:
    def __init__(self, key: str, speech: bool = True):
        self.d = load(key)
        self.d["key"] = key
        lines = [voice.Line(str(i), s["say"]) for i, s in enumerate(self.d["scenes"])]
        if speech:
            (self._takes if (HERE / "voices" / f"{self.d['voice']}.wav").exists() else self._speak)(key, lines)
        for ln in lines:
            if ln.audio is None:
                ln.audio = np.zeros(int(len(ln.text) * 0.066 * voice.SR), np.float32)
                ln.words = voice.word_times(ln.text, ln.duration)
        self.segs, t = [], 0.0
        for s, ln in zip(self.d["scenes"], lines):
            lead = s.get("lead", LEAD)
            dur = max(s.get("min", 0), lead + ln.duration + TAIL + s.get("hold", 0))
            cuts = [0.0]
            for i, q in enumerate(s["shots"][1:], 1):
                cuts.append(max(cuts[-1] + 0.8, lead + word_at(ln, q["on"], q.get("nth", 0)) - 0.12) if "on" in q else dur * i / len(s["shots"]))
            self.segs.append(Seg(s, ln, t, dur, cuts))
            t += dur
        self.total = t

    def _takes(self, key, lines):
        """Takes made by tools/speak.py: a whole scene in one breath, with measured word times."""
        import zlib
        import soundfile as sf
        for ln in lines:
            p = PICS / key / "takes" / f"{zlib.crc32((self.d['voice'] + ln.text).encode()):08x}.wav"
            if not p.exists():
                raise SystemExit(f"no take for scene {ln.key}: run longform/tools/speak.py {key}")
            a, sr = sf.read(p, dtype="float32")
            ln.audio = a if sr == voice.SR else np.interp(np.arange(int(len(a) * voice.SR / sr)) * sr / voice.SR, np.arange(len(a)), a).astype(np.float32)
            ln.words = [tuple(w) for w in json.loads(p.with_suffix(".json").read_text())]

    def _speak(self, key, lines):
        """Speech is kept per sentence, so that a change in one scene does not cost everything again."""
        import zlib
        import soundfile as sf
        d = PICS / key / "voice"
        d.mkdir(parents=True, exist_ok=True)
        parts = {id(ln): [voice.Line(ln.key, x) for x in re.split(r"(?<=[.?!:]) +", ln.text)] for ln in lines}
        name = lambda ln: d / f"{zlib.crc32((self.d['voice'] + str(self.d['speed']) + ln.text).encode()):08x}.wav"
        todo = [p for ps in parts.values() for p in ps if not name(p).exists()]
        if todo:
            voice.synthesize(todo, voice=self.d["voice"], speed=self.d["speed"])
            for p in todo:
                sf.write(name(p), p.audio, voice.SR)
        gap = np.zeros(int(self.d.get("gap", 0.16) * voice.SR), np.float32)
        for ln in lines:
            out, t = [], 0.0
            for p in parts[id(ln)]:
                p.audio = sf.read(name(p), dtype="float32")[0]
                ln.words += [(w, t + a, t + b) for w, a, b in voice.word_times(p.text, p.duration)]
                out += [p.audio, gap]
                t += p.duration + len(gap) / voice.SR
            ln.audio = np.concatenate(out[:-1])

    def fetch(self):
        for g in self.segs:
            for i, q in enumerate(g.scene["shots"]):
                end = g.cuts[i + 1] if i + 1 < len(g.cuts) else g.dur + FADE
                for p in [q] if "clip" in q or "film" in q else q.get("three", []):
                    if "film" not in p or (PICS / self.d["key"] / f"{p['film']}.mp4").exists():
                        unpack(p, end - g.cuts[i], self.d["key"])

    # ---- one scene
    def scene(self, g: Seg, t: float) -> np.ndarray:
        i = max(k for k, c in enumerate(g.cuts) if t >= c or k == 0)
        end = g.cuts[i + 1] if i + 1 < len(g.cuts) else g.dur + FADE
        q, tt = g.scene["shots"][i], t - g.cuts[i]
        u = min(1.0, tt / (end - g.cuts[i]))
        img = np.clip(draw_shot(self.d, q, u, tt), 0, 255).astype(np.uint8)
        c = Image.fromarray(img).convert("RGBA")
        if "map" in q:
            map_over(c, self.d, q, u, tt)
        for o in g.scene.get("over", []):
            self.overlay(c, g, o, t)
        return np.asarray(c.convert("RGB"), np.float32)

    @staticmethod
    def since(g, o) -> float:
        """When an overlay appears, in seconds into the scene."""
        if "on" not in o:
            return o.get("at", 0.2)
        return g.scene.get("lead", LEAD) + word_at(g.line, o["on"], o.get("nth", 0)) - 0.1 + o.get("delay", 0)

    def overlay(self, c, g, o, t):
        lead = g.scene.get("lead", LEAD)
        t0 = self.since(g, o)
        t1 = lead + word_at(g.line, o["off"], o.get("offnth", 0)) - 0.1 if "off" in o else g.dur + FADE
        if t < t0 or t > t1:
            return
        a = min(ease((t - t0) / 0.35), ease((t1 - t) / 0.25) if "off" in o else 1)
        up = 26 * (1 - ease((t - t0) / 0.45))
        kind = o["kind"]
        if kind == "chapter":
            lay(c, label(o["text"], 110, weight="Black"), W / 2, 420 + up, a, "m")
        elif kind == "big":                                   # one to three lines, bottom left; *...* = amber
            lines, size = o["text"].split("|"), o.get("size", 84)
            y = o.get("y", 960 - int(size * 1.16) * len(lines))
            for k, ln in enumerate(lines):
                am = ln.startswith("*")
                lay(c, label(ln.strip("*"), size, AMBER if am else PAPER, "Black"), o.get("x", 110) - size // 2, y + k * int(size * 1.16) - size // 2 + up, a)
        elif kind == "mid":
            for k, ln in enumerate(o["text"].split("|")):
                am, size = ln.startswith("*"), o.get("size", 110)
                lay(c, label(ln.strip("*"), size, AMBER if am else PAPER, "Black"), W / 2, o.get("y", 420) + k * int(size * 1.15) - size // 2 + up, a, "m")
        elif kind == "tag":                                   # what we see: place, year, source
            lay(c, label(o["text"], 32, (232, 228, 220), "SemiBold"), 84, 60, a)
        elif kind == "count":                                 # a number that runs up while it is spoken
            v = int(o["to"] * ease((t - t0) / o.get("sec", 2.5)))
            lay(c, label(f"{v:,}" + o.get("unit", ""), o.get("size", 230), AMBER, "Black"), W / 2, o.get("y", 380), a, "m")
        elif kind == "options":
            for k, name in enumerate(o["text"].split("|")):
                lay(c, label(name, 50, weight="Black"), 18 + k * 634 + 308, 935, a, "m")
        elif kind == "timer":
            left = o["sec"] - (t - t0)
            if left > 0:
                q, r = 74, 62
                ring = Image.new("RGBA", (2 * q, 2 * q), (0, 0, 0, 0))
                e = ImageDraw.Draw(ring)
                e.ellipse((q - r, q - r, q + r, q + r), fill=(12, 12, 14, 220))
                e.arc((q - r, q - r, q + r, q + r), -90, -90 + 360 * left / o["sec"], fill=AMBER, width=10)
                c.alpha_composite(ring, (int(W / 2 - q), 22))
                lay(c, label(str(int(np.ceil(left))), 60, weight="Black"), W / 2, 26, 1, "m")
        elif kind == "bars":                                  # [[label, value, unit text], ...] grow one after the other
            top = max(b[1] for b in o["bars"])
            for k, (name, v, txt) in enumerate(o["bars"]):
                g0 = ease((t - t0 - 0.6 * k) / 1.1)
                y = o.get("y", 380) + k * 200
                w = int(1250 * v / top * g0)
                ImageDraw.Draw(c).rounded_rectangle((110, y + 62, 110 + max(8, w), y + 132), 10, fill=(*(AMBER if k == o.get("hot", 0) else (150, 146, 138)), 255))
                lay(c, label(name, 38, weight="SemiBold"), 110 - 19, y - 14, a)
                lay(c, label(txt, 64, weight="Black"), 110 + w - 4, y + 22, ease((g0 - 0.5) * 2))
        else:
            raise KeyError(kind)

    def frame(self, n: int) -> np.ndarray:
        t = n / FPS
        i = max(k for k, g in enumerate(self.segs) if t >= g.start or k == 0)
        g = self.segs[i]
        img = self.scene(g, t - g.start)
        if i and t - g.start < FADE and not g.scene.get("cut"):
            p = self.segs[i - 1]
            k = ease((t - g.start) / FADE)
            img = self.scene(p, t - p.start) * (1 - k) + img * k
        img *= ease(t / 0.4) * ease((self.total - t) / 1.2)
        return np.clip(img, 0, 255).astype(np.uint8)

    # ---- sound
    def bed(self) -> np.ndarray:
        """One piece of music per chapter (`music` on the scene where it starts), with soft changes in between."""
        n = int(self.total * voice.SR) + voice.SR
        out = np.zeros(n, np.float32)
        marks = [(g.start, g.scene["music"]) for g in self.segs if "music" in g.scene] + [(self.total + 1, None)]
        for (t0, piece), (t1, _) in zip(marks, marks[1:]):
            if piece == "none":
                continue
            x = music.bed(t1 - t0 + 1.5, piece)
            k = int(1.5 * voice.SR)
            x[:k] *= np.linspace(0, 1, k)
            i = int(t0 * voice.SR)
            j = min(n, i + len(x))
            out[i:j] += x[: j - i]
        return out

    def audio(self) -> np.ndarray:
        ev = []
        for g in self.segs:
            lead = g.scene.get("lead", LEAD)
            ev.append((g.start + lead, g.line.audio, 1.0))
            for o in g.scene.get("over", []):
                t0 = g.start + self.since(g, o)
                if o["kind"] == "chapter":
                    ev.append((t0, M.sfx_boom(2.2), 0.45))
                elif o["kind"] == "timer":
                    ev += [(t0 + k, voice.sfx_ding()[: int(0.09 * voice.SR)], 0.25) for k in range(o["sec"])]
                    ev.append((t0 + o["sec"], voice.sfx_ding(), 0.4))
                elif o.get("boom"):
                    ev.append((t0, M.sfx_boom(1.6), 0.4))
        track = voice.mix(self.total, ev)
        return music.under(track, self.bed(), below=26, gap=18)

    def srt(self) -> str:
        """Subtitles for YouTube, cut at sentence ends."""
        ts = lambda s: f"{int(s // 3600):02}:{int(s // 60 % 60):02}:{int(s % 60):02},{int(s % 1 * 1000):03}"
        out, n = [], 1
        for g in self.segs:
            t0, words, cur = g.start + g.scene.get("lead", LEAD), g.line.words, []
            for i, w in enumerate(words):
                cur.append(w)
                if len(cur) >= 12 or w[0][-1] in ".?!" or i == len(words) - 1:
                    out.append(f"{n}\n{ts(t0 + cur[0][1])} --> {ts(t0 + cur[-1][2])}\n{' '.join(x[0] for x in cur)}\n")
                    n, cur = n + 1, []
        return "\n".join(out)


_F: Film | None = None


def _frame(n: int) -> bytes:
    cv2.setNumThreads(1)
    return _F.frame(n).tobytes()


def render(f: Film, path: Path, t0: float = 0.0, t1: float | None = None):
    global _F
    _F = f
    t1 = min(f.total, t1 or f.total)
    path.parent.mkdir(parents=True, exist_ok=True)
    f.fetch()
    wav = path.with_suffix(".wav")
    voice.write_wav(wav, f.audio()[int(t0 * voice.SR): int(t1 * voice.SR)])
    ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
                           "-i", str(wav), "-c:v", "libx264", "-crf", "20", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-af", "volume=4.5dB,alimiter=limit=0.84:level=false", "-ar", "48000", "-c:a", "aac", "-b:a", "192k",
                           "-shortest", "-movflags", "+faststart", str(path)], stdin=subprocess.PIPE)
    with Pool(4) as pool:
        for k, b in enumerate(pool.imap(_frame, range(int(t0 * FPS), int(t1 * FPS)), chunksize=6)):
            ff.stdin.write(b)
            if k % 600 == 0:
                print(f"{k / FPS:.0f} s of {t1 - t0:.0f}", flush=True)
    ff.stdin.close()
    if ff.wait():
        raise RuntimeError("ffmpeg failed")
    wav.unlink()


def _still(n: int) -> np.ndarray:
    return cv2.resize(_F.frame(n), (640, 360), interpolation=cv2.INTER_AREA)


def storyboard(f: Film, path: Path, at: float = 0.62):
    """One still per shot, with the time."""
    global _F
    _F = f
    f.fetch()
    ns = []
    for g in f.segs:
        for i, c in enumerate(g.cuts):
            end = g.cuts[i + 1] if i + 1 < len(g.cuts) else g.dur
            ns.append(int((g.start + c + (end - c) * at) * FPS))
    with Pool(4) as pool:
        im = pool.map(_still, ns, chunksize=2)
    im = [np.ascontiguousarray(x) for x in im]
    for x, n in zip(im, ns):
        s = f"{n // FPS // 60}:{n // FPS % 60:02d}"
        cv2.putText(x, s, (545, 345), 0, 0.8, (0, 0, 0), 5)
        cv2.putText(x, s, (545, 345), 0, 0.8, (255, 255, 255), 2)
    path.parent.mkdir(parents=True, exist_ok=True)
    pages = []
    for k in range(0, len(im), 24):
        part = im[k:k + 24]
        part += [np.zeros_like(part[0])] * (-len(part) % 4)
        p = path.with_name(f"{path.stem}_{k // 24 + 1}.jpg")
        Image.fromarray(np.vstack([np.hstack(part[r:r + 4]) for r in range(0, len(part), 4)])).save(p, quality=88)
        pages.append(p)
    return pages


def description(f: Film) -> str:
    d = f.d
    cat = json.loads((ROOT / "clips.json").read_text())
    used = dict.fromkeys(p["clip"] for s in d["scenes"] for q in s["shots"] for p in ([q] if "clip" in q else q.get("three", [])))
    cred = PICS / d["key"] / "credits.json"
    pics = json.loads(cred.read_text()) if cred.exists() else {}
    pieces = dict.fromkeys(s["music"] for s in d["scenes"] if s.get("music", "none") != "none")
    chap = ["0:00 " + d["intro"]]
    for g in f.segs:
        for o in g.scene.get("over", []):
            if o["kind"] == "chapter":
                chap.append(f"{int(g.start) // 60}:{int(g.start) % 60:02d} {o['text']}")
    names = {q.get("photo") or q["film"] for s in d["scenes"] for q in s["shots"] if "photo" in q or "film" in q}
    shown = [pics[n] for n in sorted(names) if n in pics]
    free = [v["title"] for v in shown if v["lic"] in ("Public domain", "CC0")]           # YouTube allows 5000 characters: short where nothing is owed
    owed = [f"- {v['title']} ({v['artist']}), {v['lic']}" for v in shown if v["lic"] not in ("Public domain", "CC0")]
    by = {}
    for c in used:
        by.setdefault(cat[c]["user"], []).append(c)
    return "\n\n".join([d["text"], "Chapters:\n" + "\n".join(chap), "Sources:\n" + "\n".join("- " + s for s in d["sources"]),
                        "Pictures (Wikimedia Commons, cropped and toned):\n" + "\n".join(owed) + "\nPublic domain / CC0: " + "; ".join(free),
                        "Footage: Pixabay (pixabay.com/videos/id-NUMBER): " + ", ".join(f"{u} {' '.join(v)}" for u, v in sorted(by.items())),
                        maps.CREDIT, "Music (public domain, our own arrangements): " + "; ".join(music.CREDIT[p] for p in pieces),
                        "This video may be shared under CC BY-SA 4.0. The narrator is a computer voice of our own design.",
                        " ".join("#" + h for h in d["hashtags"])]) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("key")
    ap.add_argument("--storyboard", action="store_true")
    ap.add_argument("--dry", action="store_true", help="no speech: estimated timing")
    ap.add_argument("--range", nargs=2, type=float, metavar=("FROM", "TO"))
    a = ap.parse_args(argv)
    f = Film(a.key, speech=not a.dry)
    print(f"{f.total / 60:.1f} min, {sum(len(g.scene['shots']) for g in f.segs)} shots", flush=True)
    if a.storyboard:
        print(*storyboard(f, OUT / f"{a.key}_storyboard.jpg"))
    elif a.range:
        render(f, OUT / f"{a.key}_preview.mp4", *a.range)
    else:
        render(f, OUT / f"{a.key}.mp4")
        (OUT / f"{a.key}.txt").write_text(description(f))
        (OUT / f"{a.key}.srt").write_text(f.srt())


if __name__ == "__main__":
    main()
