"""Population ranking Short: towers that rise per country, counting up to #1 (music only, no voice).

    python3 population.py elephant --storyboard   # key frames as one image (for approval)
    python3 population.py elephant                # finished mp4 + description

Data (with a source per country) lives in populations.json. Countries rise one after another,
from the smallest number to the largest: the camera slides right to an empty slot, a tower in the
country's colours grows to its number (flag on top, name and survey label at the base), and the
height scale zooms out so the newest tower always fits, which shrinks the earlier ones. At the end
the camera pulls back to show every tower, then a comment prompt. Reuses montage.py's helpers.
"""
from __future__ import annotations

import argparse
import functools
import json
import math
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter

import montage as M
import photos
import voice

HERE = Path(__file__).resolve().parent
DATA = HERE / "populations.json"
FLAGS = photos.DIR / "flags"
W, H, FPS = M.W, M.H, M.FPS
GREY = (205, 205, 205)

GROUND = 1560          # screen y of the ground line
SLOT = 250             # horizontal distance between towers (px)
TOWER_W = 176
FOCUS_X = 0.60 * W     # where the newest tower stands on screen
MAX_TOWER = 1020       # the tallest tower so far fills this many pixels
# timing (seconds)
HOOK, STEP, LAST, OVERVIEW, CTA, FACT = 2.4, 2.35, 4.2, 3.4, 2.6, 4.2
MIN_LEN = 62.0         # seconds: TikTok's Creator Rewards needs videos over one minute
MOVE, RISE = 0.45, 1.0  # within a step: camera slide, then the tower grows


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
def flag_raw(name: str) -> Image.Image:
    return Image.open(FLAGS / f"{name}.png").convert("RGBA")


@functools.lru_cache(512)
def flag(name: str, w: int) -> Image.Image:
    im = flag_raw(name)
    im = im.resize((w, max(1, int(im.height * w / im.width))), Image.LANCZOS)
    b = max(2, w // 50)
    out = Image.new("RGBA", (im.width + 2 * b, im.height + 2 * b), (255, 255, 255, 255))
    out.alpha_composite(im, (b, b))
    return out


@functools.lru_cache(None)
def colours(name: str) -> tuple[tuple, tuple]:
    """Two main colours of a flag (most common, then the most different one), skipping near-white."""
    im = flag_raw(name).convert("RGB").resize((64, 40))
    pal = im.quantize(6, method=Image.Quantize.MEDIANCUT)
    counts = sorted(pal.getcolors(), reverse=True)
    lut = pal.getpalette()
    cols = [tuple(lut[3 * i:3 * i + 3]) for _, i in counts]
    cols = [c for c in cols if sum(c) < 690] or cols
    a = cols[0]
    b = max(cols[1:] or [a], key=lambda c: sum((x - y) ** 2 for x, y in zip(c, a)))
    return a, b


@functools.lru_cache(256)
def tower_body(name: str, w: int, h: int) -> Image.Image:
    """A tower in the flag's colours: main colour with accent edges, shaded like a column,
    with floors and windows so it reads as a building."""
    a, b = colours(name)
    x = np.linspace(-1, 1, w)
    shade = 0.62 + 0.38 * np.cos(np.clip(x * 1.15 - 0.25, -math.pi / 2, math.pi / 2))
    edge = (np.abs(x) > 0.78)[None, :, None]
    arr = np.where(edge, np.array(b, np.float32), np.array(a, np.float32)) * np.ones((h, 1, 1), np.float32)
    arr *= shade[None, :, None]
    for y in range(h - 46, 0, -46):          # floors
        arr[y:y + 4] *= 0.72
    win = np.zeros((h, w), bool)             # windows
    for y in range(h - 30, 8, -46):
        for cx in np.linspace(-0.45, 0.45, 3):
            x0 = int((cx + 1) / 2 * w) - 7
            win[max(0, y - 14):y, max(0, x0):x0 + 14] = True
    arr[win] = arr[win] * 0.55 + 255 * 0.27
    im = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8)).convert("RGBA")
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, w - 1, h + 20), radius=min(18, max(1, w // 5)), fill=255)
    im.putalpha(mask)
    return im


def flag_credits(names: list[str]) -> list[str]:
    meta_file = FLAGS / "credits.json"
    meta = json.loads(meta_file.read_text()) if meta_file.exists() else {}
    return [f'"{meta[n]["title"].removeprefix("File:")}" ({meta[n]["page"]}), {meta[n]["license"]}'
            for n in names if n in meta]


def nice_step(v: float) -> float:
    """A round grid step so that about three lines fit under v."""
    raw = v / 3.2
    p = 10 ** math.floor(math.log10(max(raw, 1)))
    return next(s * p for s in (1, 2, 2.5, 5, 10) if s * p >= raw)


def fmt(n: float) -> str:
    if n >= 999_500_000:
        return f"{n / 1e9:.2f}B"
    if n >= 999_500:
        return f"{n / 1e6:.0f}M" if n >= 99_500_000 or n % 1e6 == 0 else f"{n / 1e6:.1f}M"
    return f"{int(round(n)):,}"


# ----------------------------------------------------------------------------- video
@dataclass
class Seg:
    kind: str
    start: int
    end: int
    i: int = -1


class Video:
    def __init__(self, animal: str):
        self.d = load(animal)
        self.cs = self.d["countries"]
        self.n = len(self.cs)
        sec = lambda s: int(round(s * FPS))
        nfact = sum("fact" in c for c in self.cs)
        overview = OVERVIEW + (1.6 if "world" in self.d else 0)
        fixed = HOOK + LAST + overview + CTA + nfact * FACT
        self.step = min(4.5, max(STEP, (MIN_LEN - fixed) / max(1, self.n - 1)))
        overview = max(overview, min(12.5, MIN_LEN - fixed - self.step * (self.n - 1) + overview))   # short lists: no endless ending
        plan = [("hook", HOOK, -1)]
        for i in range(self.n):
            plan.append(("last", LAST, i) if i == self.n - 1 else ("tower", self.step, i))
            if "fact" in self.cs[i]:
                plan.append(("fact", FACT, i))
        plan += [("overview", overview, -1), ("cta", CTA, -1)]
        self.segs, t = [], 0
        for kind, dur, i in plan:
            self.segs.append(Seg(kind, t, t + sec(dur), i))
            t += sec(dur)
        self.total = t
        self.bg = self._background()

    # ------------------------------------------------------------------ state at frame f
    def seg(self, f: int) -> Seg:
        return next((s for s in self.segs if s.start <= f < s.end), self.segs[-1])

    def state(self, f: int):
        """Segment, time in it, camera x (world px), height scale (px per animal), growth per tower, overview mix."""
        s = self.seg(f)
        t = (f - s.start) / FPS
        grow = np.zeros(self.n)
        if s.kind == "fact":
            grow[: s.i + 1] = 1
            cam, peak = s.i * SLOT, self.cs[s.i]["count"]
        elif s.kind in ("tower", "last"):
            grow[: s.i] = 1
            move = MOVE if s.kind == "tower" else 0.6
            rise = RISE if s.kind == "tower" else 2.2
            grow[s.i] = M.ease_out(M.clamp((t - move) / rise))
            prev_x = (s.i - 1) * SLOT
            cam = M.lerp(prev_x, s.i * SLOT, M.ease_out(M.clamp(t / move)))
            prev_peak = self.cs[max(0, s.i - 1)]["count"]
            peak = M.lerp(prev_peak, self.cs[s.i]["count"], M.ease_out(M.clamp((t - move * 0.5) / (rise * 0.9))))
        elif s.kind == "hook":
            cam, peak = -SLOT, self.cs[0]["count"]
        else:
            grow[:] = 1
            cam, peak = (self.n - 1) * SLOT, self.cs[-1]["count"]
        ov = 0.0
        if s.kind == "overview":
            ov = 0.5 - 0.5 * math.cos(math.pi * M.clamp(t / 1.4))
        elif s.kind == "cta":
            ov = 1.0
        return s, t, cam, MAX_TOWER / peak, grow, ov

    # ------------------------------------------------------------------ drawing
    def _background(self) -> Image.Image:
        im = M.photo(self.d["photo"], self.d.get("photo_i", 1))
        im = M.cover(im, W + 300, H, fx=0.5, fy=0.45)
        im = ImageEnhance.Brightness(im.filter(ImageFilter.GaussianBlur(10))).enhance(0.38).convert("RGBA")
        g = Image.new("RGBA", (W + 300, H - GROUND), (52, 40, 26, 255))      # earth
        ImageDraw.Draw(g).rectangle((0, 0, W + 300, 10), fill=(120, 150, 60, 255))   # grass edge
        im.alpha_composite(g, (0, GROUND))
        return im

    def background(self, cam: float) -> Image.Image:
        dx = int(150 + 150 * math.tanh(cam / (SLOT * self.n)))   # slow parallax
        return self.bg.crop((dx, 0, dx + W, H)).copy()

    def grid(self, scale):
        peak = MAX_TOWER / scale
        step = nice_step(peak)
        return [step * k for k in range(1, int(peak * 1.12 / step) + 1)]

    def gridlines(self, canvas, scale):
        d = ImageDraw.Draw(canvas, "RGBA")
        for v in self.grid(scale):
            y = GROUND - v * scale
            d.line((0, y, W, y), fill=(255, 255, 255, 45), width=2)

    def gridlabels(self, canvas, scale):
        for v in self.grid(scale):
            lab = M.text(fmt(v), 28, shadow=False)
            pill = M.rounded(lab.width + 8, 40, 20, (0, 0, 0, 150))
            y = GROUND - v * scale - 24
            canvas.alpha_composite(pill, (14, int(y - 20)))
            M.paste(canvas, lab, 18 + pill.width / 2, y, alpha=0.85)

    def draw_tower(self, canvas, i, x, w, h, label_alpha=1.0, highlight=False, flag_w=None):
        c = self.cs[i]
        if x + w / 2 < -40 or x - w / 2 > W + 40:
            return
        hh = min(2400, max(4, int(h)))
        canvas.alpha_composite(tower_body(c["name"], max(2, int(w)), hh), (int(x - w / 2), int(GROUND - hh)))
        fl = flag(c["name"], max(8, int(flag_w or w * 0.9)))
        M.paste(canvas, fl, x, GROUND - hh - fl.height / 2 - 8)
        if label_alpha > 0.02:
            M.paste(canvas, M.text_fit(c["name"].upper(), 40, int(SLOT * 0.92)), x, GROUND + 52, alpha=label_alpha)
            M.paste(canvas, M.text_fit(c["label"], 26, int(SLOT * 0.92), GREY, shadow=False), x, GROUND + 100,
                    alpha=label_alpha * 0.9)
            M.paste(canvas, M.text(f"#{self.n - i}", 34, M.GOLD if highlight else M.WHITE, italic=True),
                    x, GROUND + 148, alpha=label_alpha)

    def number(self, canvas, i, x, y, k, size=78, gold=True):
        c = self.cs[i]
        s = ("~" if c["approx"] and k >= 1 else "") + fmt(round(c["count"] * k, -1) if k < 1 else c["count"])
        M.paste(canvas, M.text_fit(s, size, 460, M.GOLD if gold else M.WHITE), x, y)

    def frame(self, f: int) -> Image.Image:
        s, t, cam, scale, grow, ov = self.state(f)
        canvas = self.background(cam)
        # overview: towers squeeze together so all of them fit the screen
        slot = M.lerp(SLOT, (W - 80) / self.n, ov)
        tw = M.lerp(TOWER_W, slot * 0.78, ov)
        centre = M.lerp(FOCUS_X - cam, W / 2 - (self.n - 1) * slot / 2, ov)
        if s.kind != "hook":
            self.gridlines(canvas, scale)
        cur = s.i if s.kind in ("tower", "last", "fact") else -1
        if s.kind == "last":
            M.paste(canvas, M.rays(), FOCUS_X, GROUND - grow[cur] * self.cs[cur]["count"] * scale - 60,
                    alpha=M.clamp((t - 2.6) / 0.4) * 0.75, angle=t * 14)
        for i in range(self.n):
            if grow[i] <= 0 and i != cur:
                continue
            self.draw_tower(canvas, i, centre + i * slot, tw, grow[i] * self.cs[i]["count"] * scale,
                            label_alpha=1 - M.clamp(ov * 1.6), highlight=i == cur,
                            flag_w=int(M.lerp(tw * 0.9, slot * 0.86, ov)))
        # numbers: big one above the growing tower, small ones on the finished towers nearby
        for i in range(self.n):
            if grow[i] <= 0:
                continue
            x = centre + i * slot
            top = GROUND - grow[i] * self.cs[i]["count"] * scale
            if i == cur:
                fh = flag(self.cs[i]["name"], int(TOWER_W * 0.9)).height
                self.number(canvas, i, x, max(top - fh - 70, 330), grow[i], size=96 if s.kind == "last" else 74)
            elif ov < 0.3 and -SLOT < x < W + SLOT:
                fh = flag(self.cs[i]["name"], int(TOWER_W * 0.9)).height
                self.number(canvas, i, x, max(top - fh - 50, 330), 1, size=40, gold=False)
        if s.kind != "hook":
            self.gridlabels(canvas, scale)
        # titles
        words = self.d["title"].split()
        half = (len(words) + 1) // 2
        lines = (" ".join(words[:half]), " ".join(words[half:]))
        if s.kind == "hook":
            cut = M.cutout(self.d["photo"], self.d.get("photo_i", 1))
            fit = min(0.8, 0.86 * W / cut.width, 900 / cut.height)
            M.paste(canvas, cut, W / 2, GROUND - cut.height * fit / 2 + 30, scale=fit * M.pop(t - 0.2, 0.45))
            for j, part in enumerate(lines):
                M.paste(canvas, M.text_fit(part, 100, 990, M.GOLD if j else M.WHITE), W / 2, 380 + j * 135,
                        scale=M.pop(t - 0.15 * j))
        elif s.kind == "fact":
            self.fact_card(canvas, self.cs[s.i]["fact"]["text"], t, FACT)
        if s.kind in ("tower", "last", "fact"):
            for j, part in enumerate(lines):     # small header stays on screen
                M.paste(canvas, M.text_fit(part, 50, 900, M.GOLD if j else M.WHITE), W / 2, 120 + j * 64)
            if s.kind == "last" and t > 2.6:
                M.paste(canvas, M.text("#1", 130, M.GOLD, italic=True), W * 0.2, 330, scale=M.pop(t - 2.6))
        elif s.kind == "overview":
            M.paste(canvas, M.text_fit(f"#1 {self.cs[-1]['name'].upper()}", 110, 980, M.GOLD), W / 2, 260,
                    scale=M.pop(t - 0.2))
            M.paste(canvas, M.text_fit(f"{fmt(self.cs[-1]['count'])} {self.d['plural'].upper()}", 64, 960), W / 2,
                    390, alpha=M.clamp((t - 0.5) / 0.3))
            if "world" in self.d and t > 1.8:
                self.fact_card(canvas, self.d["world"]["text"], t - 1.8, (s.end - s.start) / FPS - 1.8, y=640,
                               header="WORLDWIDE")
        elif s.kind == "cta":
            M.paste(canvas, M.text_fit("IS YOUR COUNTRY", 96, 960), W / 2, 300, scale=M.pop(t))
            M.paste(canvas, M.text_fit("ON THE LIST?", 96, 960, M.GOLD), W / 2, 430, scale=M.pop(t - 0.1))
        return canvas.convert("RGB")

    def fact_card(self, canvas, txt, t, dur, y=760, header="DID YOU KNOW?"):
        """Dark card that slides up with a gold header and the fact, wrapped to fit."""
        a = M.clamp(t / 0.3) * M.clamp((dur - t) / 0.3)
        if a <= 0.01:
            return
        size, maxw = 58, 860
        lines = wrap(txt, size, maxw)
        lh = int(size * 1.25)
        h = 130 + lh * len(lines) + 40
        card = M.rounded(960, h, 36, (12, 12, 16, 225), outline=M.GOLD, width=5)
        img = Image.new("RGBA", card.size, (0, 0, 0, 0))
        img.alpha_composite(card)
        M.paste(img, M.text(header, 46, M.GOLD, italic=True, shadow=False), 480, 70)
        for k, ln in enumerate(lines):
            M.paste(img, M.text_fit(ln, size, maxw, shadow=False), 480, 150 + k * lh)
        M.paste(canvas, img, W / 2, y + h / 2 + 60 * (1 - M.ease_out(M.clamp(t / 0.35))), alpha=a)

    # ------------------------------------------------------------------ audio (music + effects only)
    def audio(self) -> np.ndarray:
        total = self.total / FPS
        ev = []
        for s in self.segs:
            t0 = s.start / FPS
            if s.kind == "tower":
                ev += [(t0, voice.sfx_whoosh(0.35), 0.35), (t0 + MOVE, riser(RISE, 0.4 + 0.6 * s.i / self.n), 0.4),
                       (t0 + MOVE + RISE, voice.sfx_ding(), 0.5)]
            elif s.kind == "fact":
                ev.append((t0, voice.sfx_whoosh(0.5), 0.3))
            elif s.kind == "last":
                ev += [(t0, M.sfx_bell(), 0.5), (t0 + 0.6, riser(2.2, 1.0), 0.6),
                       (t0 + 2.8, M.sfx_boom(1.4), 0.9), (t0 + 2.8, voice.sfx_ding(), 0.6)]
            elif s.kind == "overview":
                ev.append((t0, voice.sfx_whoosh(0.6), 0.5))
        out = voice.mix(total, ev)
        bed = M.beat(total, bpm=128)[: len(out)]
        return np.tanh((out * 0.9 + 0.45 * bed[: len(out)]) * 1.05) * 0.9


def wrap(txt: str, size: int, maxw: int) -> list[str]:
    from PIL import ImageFont
    f = ImageFont.truetype(M.FONT, size)
    out, cur = [], ""
    for w in txt.split():
        nxt = (cur + " " + w).strip()
        if cur and f.getlength(nxt) > maxw:
            out.append(cur)
            cur = w
        else:
            cur = nxt
    return out + [cur] if cur else out


def riser(dur: float, height: float) -> np.ndarray:
    """Rising tone while a tower grows; height (0..1) sets how high it climbs."""
    n = int(dur * voice.SR)
    t = np.arange(n) / voice.SR
    f = 220 * 2 ** ((t / dur) * (1 + 1.5 * height))
    ph = 2 * np.pi * np.cumsum(f) / voice.SR
    tone = np.sin(ph) + 0.3 * np.sin(2 * ph)
    env = np.minimum(t / 0.05, 1) * (0.4 + 0.6 * t / dur) * np.exp(-np.maximum(t - dur + 0.08, 0) * 40)
    return (0.25 * tone * env).astype(np.float32)


def description(v: Video) -> str:
    d = v.d
    names = [c["name"] for c in v.cs]
    src = "\n".join(f"{c['name']}: {c['count']:,} – {c['source']}" for c in v.cs)
    facts = [c["fact"] for c in v.cs if "fact" in c] + ([d["world"]] if "world" in d else [])
    if facts:
        src += "\n\nFacts:\n" + "\n".join(f"{f['text']} ({f['source']})" for f in facts)
    tags = ["#animals", "#wildlife", "#" + d["plural"], "#ranking", "#didyouknow", "#shorts", "#fyp"]
    return (f"{d['title'].title()} 🌍 Watch until #1 and tell us: is your country on the list? 👇\n\n"
            + " ".join(tags) + f"\n\nNumbers: {d['note']}\n" + src
            + "\n\nPhoto (Wikimedia Commons; blurred and colour-graded):\n"
            + "\n".join(photos.credits([d["photo"]])) + "\nFlags (Wikimedia Commons):\n"
            + "\n".join(flag_credits(names)) + "\nThis video is licensed CC BY-SA 4.0.\n")


def storyboard(v: Video, path: Path):
    picks = []
    for s in v.segs:
        if s.kind == "tower" and s.i not in (0, v.n // 2, v.n - 2):
            continue
        frac = {"hook": 0.8, "tower": 0.9, "fact": 0.5, "last": 0.95, "overview": 0.8, "cta": 0.85}[s.kind]
        picks.append(int(s.start + frac * (s.end - s.start)))
    thumbs = [v.frame(f).resize((W // 3, H // 3), Image.LANCZOS) for f in picks]
    sheet = Image.new("RGB", (len(thumbs) * (W // 3 + 12), H // 3), (20, 20, 20))
    for i, im in enumerate(thumbs):
        sheet.paste(im, (i * (W // 3 + 12), 0))
    sheet.save(path)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("animal")
    ap.add_argument("--storyboard", action="store_true")
    a = ap.parse_args(argv)
    t0 = time.time()
    fetch_flags(load(a.animal)["countries"])
    v = Video(a.animal)
    M.OUT.mkdir(parents=True, exist_ok=True)
    name = f"pop_{a.animal}"
    if a.storyboard:
        storyboard(v, M.OUT / f"{name}_storyboard.png")
        print("storyboard:", M.OUT / f"{name}_storyboard.png", f"({v.total / FPS:.1f} s)")
    else:
        M.render(v, M.OUT / f"{name}.mp4", M.OUT / f"{name}.wav")
        (M.OUT / f"{name}.txt").write_text(description(v))
        (M.OUT / f"{name}.wav").unlink()
        print("video:", M.OUT / f"{name}.mp4", f"({v.total / FPS:.1f} s)")
    print(f"done in {time.time() - t0:.0f} s")


if __name__ == "__main__":
    main()
