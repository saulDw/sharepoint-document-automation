"""Photo-montage "Who wins?" video: real CC photos, fast edit, rounds, health bars.

    python3 montage.py lion tiger --storyboard   # key frames as one image (for approval)
    python3 montage.py lion tiger                # finished mp4 + description

Structure: hook (both faces slam in) -> 5 stat rounds with a scoreboard -> fight with
health bars and impact effects (stylized, no blood) -> winner screen with reason -> CTA.
Frames are drawn with PIL and piped straight into ffmpeg: a 35 s video renders in minutes.
"""
from __future__ import annotations

import argparse
import functools
import math
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import matchup  # noqa: E402
import photos  # noqa: E402
import voice  # noqa: E402

W, H, FPS = 1080, 1920, 30
FONT = "/usr/share/fonts/opentype/inter/InterDisplay-Black.otf"
FONT_IT = "/usr/share/fonts/opentype/inter/InterDisplay-BlackItalic.otf"
OUT = HERE / "out" / "videos"
GOLD, RED, WHITE, BLACK = (255, 200, 40), (235, 45, 45), (255, 255, 255), (0, 0, 0)
ARENA_COL = {"savanna": (238, 150, 40), "river": (40, 135, 235), "jungle": (55, 175, 70), "forest": (35, 125, 95)}

ROUNDS = [  # (field, title, unit for the screen, unit spoken)
    ("weight_kg", "WEIGHT", "kg", "kilos"),
    ("speed_kmh", "TOP SPEED", "km/h", "kilometers per hour"),
    ("bite_N", "BITE FORCE", "N", "newtons"),
    ("weapons", "WEAPONS", "/10", "out of ten"),
    ("armor", "ARMOR", "/10", "out of ten"),
]
SPEED = 1.05          # natural pace: faster speeds sound synthetic
# which way the animal looks in each photo (0 portrait, 1 body, 2 action): +1 right, -1 left, 0 camera
ACTION = {"hippo": 1, "grizzly": 1, "gorilla": 1}   # photo index of the cut-out in the fight and on the winner screen
FACING = {"lion": (0, -1, -1), "tiger": (0, -1, -1), "elephant": (0, -1, 1), "bull": (0, 1, -1),
          "hippo": (0, 1, 0), "rhino": (0, 1, 1), "grizzly": (0, -1, 1), "gorilla": (0, 1, 1),
          "crocodile": (-1, -1, -1), "wolf": (0, 1, 1)}


# ----------------------------------------------------------------------------- easing / helpers
def clamp(x, a=0.0, b=1.0):
    return max(a, min(b, x))


def ease_out(x):
    x = clamp(x)
    return 1 - (1 - x) ** 3


def ease_back(x, s=1.9):
    x = clamp(x) - 1
    return 1 + (s + 1) * x ** 3 + s * x ** 2


def lerp(a, b, t):
    return a + (b - a) * t


def round_winner(a: dict, b: dict, f: str):
    """'a', 'b' or None (tie within 3 %). Higher is better for every round stat."""
    va, vb = a[f] or 0, b[f] or 0
    if abs(va - vb) <= 0.03 * max(va, vb, 1e-9):
        return None
    return "a" if va > vb else "b"


def shown(a: dict, f: str, unit: str) -> str:
    v = a[f]
    if v is None:
        return "NONE"
    s = f"{v:,.0f}" if v >= 100 else f"{v:g}"
    return ("~" if f in a["uncertain"] else "") + s + ("" if unit.startswith("/") else " ") + unit


def spoken(a: dict, f: str) -> str:
    v = a[f]
    return ("about " if f in a["uncertain"] else "") + voice.spoken_number(v)


# ----------------------------------------------------------------------------- script
def pair(a: dict, b: dict, f: str) -> str:
    """'190 versus 220', 'about 80 versus 60' (one 'about' is enough), 'about 4,400 each'."""
    unc = (f in a["uncertain"] and a[f] is not None) or (f in b["uncertain"] and b[f] is not None)
    va, vb = (voice.spoken_number(x[f]) if x[f] is not None else "none" for x in (a, b))
    pre = "about " if unc else ""
    return f"{pre}{va} each" if round_winner(a, b, f) is None else f"{pre}{va} versus {vb}"


def script(a: dict, b: dict, result: dict) -> list[voice.Line]:
    """Short, fast lines: the whole video should land around 30 seconds."""
    L = voice.Line
    lines = [L("hook", f"{a['name']} versus {b['name']}. Most people get this wrong!")]
    for f, title, _, _ in ROUNDS:
        if a[f] is None and b[f] is None:
            continue
        w = round_winner(a, b, f)
        win = "Tie!" if w is None else (a if w == "a" else b)["name"] + "!"
        lines.append(L(f"r:{f}", f"{title.capitalize()}: {pair(a, b, f)}. {win}"))
    sa, sb = score(a, b)
    if sa == sb:
        lines.append(L("score", f"{SPOKEN_N.get(sa, sa)} all! Settle it!"))
    else:
        lead = a if sa > sb else b
        lines.append(L("score", f"{lead['name']} leads {max(sa, sb)} to {min(sa, sb)}. But can it fight?"))
    lines.append(L("fight", "Fight!"))
    lines.append(L("result", result["reason"].replace("K.O.", "K O")))
    lines.append(L("cta", "Disagree? Comment below!"))
    return lines


SPOKEN_N = {0: "Zero", 1: "One", 2: "Two", 3: "Three"}


def because(result: dict) -> str:
    """'it's heavier' from 'Close call! The tiger wins, mainly because it's heavier.'"""
    r = result["reason"]
    return r.split("mainly because", 1)[1].strip().rstrip(".") if "mainly because" in r else ""


def tournament_script(a, b, result, match, nxt, keys) -> list[voice.Line]:
    """Boxing-gala commentary for one Animal World Cup match (about 30 s)."""
    import tournament as T
    L = voice.Line
    base = script(a, b, result)
    stage = "The final!" if match.stage == 2 else match.spoken_title.capitalize() + "!"
    lines = [L("hook", f"Animal World Cup! {stage}"),
             L("intro", f"{T.NICKNAMES[keys[0]][0].upper() + T.NICKNAMES[keys[0]][1:]}! Versus {T.NICKNAMES[keys[1]]}!")]
    for f, title, _, _ in ROUNDS:      # fast rounds: the numbers are on screen, only the winner is called
        if a[f] is None and b[f] is None:
            continue
        w = round_winner(a, b, f)
        lines.append(L(f"r:{f}", f"{title.capitalize()}: " + ("tie!" if w is None else (a if w == "a" else b)["name"] + "!")))
    if match.arena:                    # the scoreboard shows the score; the arena is the twist
        lines.append(L("arena", arena_line(a, b, match.arena)))
    lines += [ln for ln in base if ln.key == "fight"]
    win = (a if match.winner == keys[0] else b)["name"].lower()
    why = because(result)
    close = "Close call! " if result.get("close") else ""
    if match.stage == 2:
        lines.append(L("result", f"{close}The {win} is the champion!{' ' + why[0].upper() + why[1:] + '!' if why else ''}"))
        lines.append(L("cta", "Who should fight in the next World Cup? Comment below!"))
    else:
        lines.append(L("result", f"{close}The {win} goes through!{' ' + why[0].upper() + why[1:] + '!' if why else ''}"))
        db = matchup.load_animals()
        where = f", {ARENA_SPOKEN[nxt.arena]}" if nxt.arena else ""
        lines.append(L("cta", f"Next up: {db[nxt.a]['name']} versus {db[nxt.b]['name']}{where}. Follow!"))
    return lines


ARENA_SPOKEN = {"savanna": "on the savanna", "river": "at the river", "jungle": "in the jungle", "forest": "in the forest"}


def home(d: dict, arena: str) -> bool:
    return matchup.arena_factor(d, arena) > 1


def arena_line(a: dict, b: dict, arena: str) -> str:
    where = ARENA_SPOKEN[arena]
    ha, hb = home(a, arena), home(b, arena)
    if ha and hb:
        return f"And this fight is {where}. Home turf for both!"
    if ha or hb:
        h = (a if ha else b)["name"].lower()
        return f"But this fight is {where}. Home turf for the {h}!"
    return f"This fight is {where}. Neutral ground!"


def score(a, b, upto=None):
    sa = sb = 0
    for f, *_ in ROUNDS[:upto]:
        if a[f] is None and b[f] is None:
            continue
        w = round_winner(a, b, f)
        sa += w == "a"
        sb += w == "b"
    return sa, sb


# ----------------------------------------------------------------------------- timeline
@dataclass
class Seg:
    kind: str
    start: int
    end: int
    data: dict = field(default_factory=dict)

    def t(self, f):            # seconds since the segment started
        return (f - self.start) / FPS

    def p(self, f):            # 0..1 progress
        return clamp((f - self.start) / max(1, self.end - self.start))


def timeline(lines: list[voice.Line]):
    by = {ln.key: ln for ln in lines}
    sec = lambda s: int(round(s * FPS))
    segs, voice_at, t = [], {}, 0

    def add(kind, dur_s, key=None, delay=0.0, **data):
        nonlocal t
        if key:
            voice_at[key] = t + sec(delay)
        segs.append(Seg(kind, t, t + sec(dur_s), data))
        t += sec(dur_s)

    add("hook", max(2.0, by["hook"].duration + 0.3), "hook", 0.1)
    if "intro" in by:
        ln = by["intro"]
        blue = 0.05 + ln.duration * ln.text.index("Versus") / len(ln.text)
        add("intro", ln.duration + 0.35, "intro", 0.05, blue=blue)
    for i, (f, *_) in enumerate(ROUNDS):
        k = f"r:{f}"
        if k in by:
            d = by[k].duration
            # the winner's name is the last word: reveal just before it is spoken
            short = max(1.7, d + 0.35) if "intro" in by else max(2.0, d + 0.25)
            add("round", short, k, 0.05, field=f, index=i, reveal=max(0.75 if "intro" in by else 0.9, 0.05 + d - 0.5))
    if "score" in by:
        add("score", by["score"].duration + 0.15, "score", 0.05)
    if "arena" in by:
        add("arena", max(2.4, by["arena"].duration + 0.45), "arena", 0.15)
    add("fight", 6.0, "fight", 0.0)
    add("result", max(3.0, by["result"].duration + 0.8), "result", 0.45)
    add("cta", by["cta"].duration + 1.3, "cta", 0.15)
    return segs, voice_at, t


# ----------------------------------------------------------------------------- image assets
@functools.lru_cache(None)
def photo(species: str, i: int, flip: bool = False) -> Image.Image:
    im = Image.open(photos.path(species, i)).convert("RGB")
    im = ImageEnhance.Contrast(im).enhance(1.12)
    im = ImageEnhance.Color(im).enhance(1.18)
    return ImageOps.mirror(im) if flip else im


@functools.lru_cache(None)
def cutout(species: str, i: int, flip: bool = False) -> Image.Image:
    p = photos.DIR / "cut" / f"{species}_{i}.png"
    im = Image.open(p).convert("RGBA")
    im = im.crop(im.getbbox())
    rgb = ImageEnhance.Color(ImageEnhance.Contrast(im.convert("RGB")).enhance(1.12)).enhance(1.18)
    rgb.putalpha(im.getchannel("A"))
    return ImageOps.mirror(rgb) if flip else rgb


@functools.lru_cache(None)
def focus(species: str, i: int, flip: bool = False):
    """Centre of the animal in the photo (from the cutout mask), as 0..1 fractions."""
    p = photos.DIR / "cut" / f"{species}_{i}.png"
    a = np.asarray(Image.open(p).getchannel("A")) > 128
    ys, xs = np.nonzero(a)
    if len(xs) == 0:
        return 0.5, 0.5
    fx, fy = xs.mean() / a.shape[1], (ys.min() * 0.6 + ys.mean() * 0.4) / a.shape[0]
    return (1 - fx if flip else fx), fy


def cover(im: Image.Image, w: int, h: int, zoom=1.0, fx=0.5, fy=0.5, resample=Image.BILINEAR):
    """Crop to fill w x h (like CSS object-fit: cover), zoomed around a focus point."""
    iw, ih = im.size
    s = max(w / iw, h / ih) * zoom
    cw, ch = w / s, h / s
    x0 = clamp(fx * iw - cw / 2, 0, iw - cw)
    y0 = clamp(fy * ih - ch / 2, 0, ih - ch)
    return im.resize((w, h), resample, box=(x0, y0, x0 + cw, y0 + ch))


# Where the head is in every photo: x0, y0, x1, y1 as fractions, read off by hand. A new photo needs a box here.
HEADS = {
    "bull": [(.21, .21, .53, .52), (.71, .13, .95, .40), (.23, .58, .37, .80)],
    "camel": [(.26, .11, .61, .62), (.06, .16, .26, .32), (.08, .16, .72, .78)],
    "chicken": [(.38, .04, .62, .56), (.58, .10, .80, .28)],
    "crocodile": [(.12, .23, .80, .80), (.01, .42, .18, .59), (.12, .22, .72, .80)],
    "elephant": [(.10, .11, .87, .50), (.14, .13, .50, .60), (.51, .15, .92, .80)],
    "goat": [(.31, .06, 1.0, .78), (.69, .16, .88, .58)],
    "gorilla": [(.20, .11, .80, .70), (.50, .13, .75, .45), (.45, .16, .73, .58)],
    "grizzly": [(.29, .12, .68, .76), (.36, .32, .52, .66), (.65, .28, .83, .60)],
    "hippo": [(.19, .24, .80, .82), (.67, .48, .86, .85), (.16, .10, .64, .76)],
    "horse": [(.52, .15, .76, .51), (.58, .10, .80, .43)],
    "lion": [(.18, .08, .84, .66), (.13, .30, .40, .66), (.28, .26, .50, .60)],
    "rhino": [(.28, .29, .72, .62), (.66, .29, .91, .69), (.64, .30, .92, .85)],
    "snowleopard": [(.18, .06, .70, .70), (.58, .15, .81, .36), (.18, .14, .72, 1.0)],
    "tiger": [(.15, .0, .73, 1.0), (.17, .38, .31, .60), (.18, .28, .38, .75)],
    "wolf": [(.17, .07, .80, .80), (.71, .08, .89, .42), (.38, .28, .53, .60)],
}


def head(species: str, i: int, flip: bool = False) -> tuple[float, float, float, float]:
    x0, y0, x1, y1 = HEADS[species][i]
    return (1 - x1, y0, 1 - x0, y1) if flip else (x0, y0, x1, y1)


def view(species: str, i: int, w: int, h: int, zoom=1.0, flip=False, at=None):
    """Scale and top-left corner (photo pixels) of a w x h view that always holds the whole head.

    Fills the screen when it can; a head too wide for that makes the photo smaller (shot() blurs the rest).
    at: (x, y, weight) looks at another point on purpose (quiz close-ups).
    """
    iw, ih = photo(species, i, flip).size
    x0, y0, x1, y1 = head(species, i, flip)
    hw, hh = (x1 - x0) * iw, (y1 - y0) * ih
    s = max(w / iw, h / ih) * (1.0 if at else zoom)
    s = min(s, 0.94 * w / hw, 0.97 * h / hh) * (zoom if at else 1.0)
    bx, by = focus(species, i, flip)
    hx, hy = (x0 + x1) / 2, (y0 + y1) / 2
    left = []
    for size, img, c_body, c_head, half in ((w, iw, bx, hx, hw / 2), (h, ih, by, hy, hh / 2)):
        c = (0.4 * c_body + 0.6 * c_head) * img        # a bit of body, mostly head
        lo, hi = c_head * img + half - size / s, c_head * img - half
        gap = max(0.0, min(0.04 * size / s, (hi - lo) / 2))
        p = clamp(c - size / s / 2, lo + gap, hi - gap) if hi >= lo else c_head * img - size / s / 2
        if at:
            k = 0 if img == iw and size == w else 1
            p = lerp(p, at[k] * img - size / s / 2, at[2])
        left.append((img - size / s) / 2 if img * s < size else clamp(p, 0, img - size / s))
    return s, left[0], left[1]


@functools.lru_cache(8)
def _blurred(species, i, w, h, flip):
    b = cover(photo(species, i, flip), w, h, 1.1, *focus(species, i, flip)).filter(ImageFilter.GaussianBlur(40))
    return ImageEnhance.Brightness(b).enhance(0.6)


def shot(species: str, i: int, w: int, h: int, zoom=1.0, flip=False, at=None) -> Image.Image:
    """The photo filling w x h with the animal's head in view (see view())."""
    im = photo(species, i, flip)
    s, x, y = view(species, i, w, h, zoom, flip, at)
    iw, ih = im.size
    if iw * s >= w - 1e-6 and ih * s >= h - 1e-6:
        return im.resize((w, h), Image.BILINEAR, box=(x, y, min(iw, x + w / s), min(ih, y + h / s)))
    out = im.transform((w, h), Image.AFFINE, (1 / s, 0, x, 0, 1 / s, y), Image.BILINEAR)
    feather = 90.0
    ramp = lambda n, p, size: np.clip(np.minimum(np.arange(n) + p * s, size * s - p * s - np.arange(n)) / feather, 0, 1) \
        if size * s < n else np.ones(n)
    m = np.outer(ramp(h, y, ih), ramp(w, x, iw))
    return Image.composite(out, _blurred(species, i, w, h, flip), Image.fromarray((m * 255).astype(np.uint8)))


def shot_below(species: str, i: int, w: int, h: int, top: int, zoom=1.0, bottom=0) -> Image.Image:
    """Like shot(), but the first `top` and last `bottom` pixels stay free for text: the whole head is in between."""
    n = h - top - bottom
    low = shot(species, i, w, n, zoom).convert("RGB")
    out = _blurred(species, i, w, h, False).convert("RGB").copy()
    a = np.clip(np.minimum(np.arange(n), n - np.arange(n) if bottom else n) / 50.0, 0, 1) * 255
    out.paste(low, (0, top), Image.fromarray(np.repeat(a[:, None], w, axis=1).astype(np.uint8)))
    return out


@functools.lru_cache(None)
def gradient(h: int, top: float, bottom: float, w: int = W) -> Image.Image:
    """Black overlay whose opacity runs from top to bottom (0..1)."""
    col = np.linspace(top, bottom, h)[:, None] * 255
    a = np.repeat(col, w, axis=1).astype(np.uint8)
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    im.putalpha(Image.fromarray(a))
    return im


@functools.lru_cache(None)
def vignette() -> Image.Image:
    y, x = np.mgrid[0:H, 0:W]
    d = np.sqrt(((x - W / 2) / (W * 0.62)) ** 2 + ((y - H / 2) / (H * 0.62)) ** 2)
    a = (clamp_arr(d - 0.55) * 1.4 * 255).clip(0, 200).astype(np.uint8)
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    im.putalpha(Image.fromarray(a))
    return im


def clamp_arr(x):
    return np.clip(x, 0, 1)


@functools.lru_cache(4096)
def text(s: str, size: int, fill=WHITE, stroke: int = 0, italic=False, shadow=True) -> Image.Image:
    f = ImageFont.truetype(FONT_IT if italic else FONT, size)
    sw = stroke or max(3, size // 14)
    l, t, r, b = f.getbbox(s, stroke_width=sw)
    pad = sw + size // 6
    im = Image.new("RGBA", (r - l + 2 * pad, b - t + 2 * pad), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    if shadow:
        sh = Image.new("RGBA", im.size, (0, 0, 0, 0))
        ImageDraw.Draw(sh).text((pad - l + size // 18, pad - t + size // 14), s, font=f, fill=(0, 0, 0, 150),
                                stroke_width=sw, stroke_fill=(0, 0, 0, 150))
        im = Image.alpha_composite(im, sh.filter(ImageFilter.GaussianBlur(size / 18)))
        d = ImageDraw.Draw(im)
    d.text((pad - l, pad - t), s, font=f, fill=fill, stroke_width=sw, stroke_fill=BLACK)
    return im


def text_fit(s: str, size: int, maxw: int, fill=WHITE, **kw) -> Image.Image:
    """Like text(), but shrinks the font until the text is at most maxw pixels wide."""
    f = ImageFont.truetype(FONT_IT if kw.get("italic") else FONT, size)
    w = f.getlength(s)
    if w > maxw:
        size = int(size * maxw / w)
    return text(s, size, fill, **kw)


def paste(canvas: Image.Image, im: Image.Image, cx, cy, scale=1.0, alpha=1.0, angle=0.0):
    """Paste an RGBA image centred at (cx, cy)."""
    if scale <= 0.01 or alpha <= 0.01:
        return
    if abs(scale - 1) > 1e-3:
        im = im.resize((max(1, int(im.width * scale)), max(1, int(im.height * scale))), Image.BILINEAR)
    if angle:
        im = im.rotate(angle, Image.BILINEAR, expand=True)
    if alpha < 0.999:
        im = im.copy()
        im.putalpha(im.getchannel("A").point(lambda v: int(v * alpha)))
    canvas.alpha_composite(im, (int(cx - im.width / 2), int(cy - im.height / 2)))


def pop(t, dur=0.28):
    """Scale for a text that pops in at t=0 (overshoot, then settles at 1)."""
    return 0 if t < 0 else ease_back(t / dur)


@functools.lru_cache(1)
def rays() -> Image.Image:
    """Soft golden light rays (rotated behind the winner)."""
    n, r = 18, 1300
    im = Image.new("RGBA", (2 * r, 2 * r), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    for k in range(n):
        a0, a1 = 2 * math.pi * k / n, 2 * math.pi * (k + 0.45) / n
        d.polygon([(r, r), (r + r * math.cos(a0), r + r * math.sin(a0)), (r + r * math.cos(a1), r + r * math.sin(a1))],
                  fill=(255, 210, 80, 120))
    return im.filter(ImageFilter.GaussianBlur(12))


@functools.lru_cache(64)
def starburst(r: int, color=GOLD, points=14, seed=0) -> Image.Image:
    rnd = np.random.default_rng(seed)
    im = Image.new("RGBA", (2 * r + 20, 2 * r + 20), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    c = r + 10
    pts = []
    for k in range(points * 2):
        a = math.pi * k / points
        rr = r * (1 if k % 2 == 0 else rnd.uniform(0.45, 0.6))
        pts.append((c + rr * math.cos(a), c + rr * math.sin(a)))
    d.polygon(pts, fill=BLACK)
    inner = [(c + (x - c) * 0.86, c + (y - c) * 0.86) for x, y in pts]
    d.polygon(inner, fill=color)
    inner2 = [(c + (x - c) * 0.55, c + (y - c) * 0.55) for x, y in pts]
    d.polygon(inner2, fill=(255, 255, 255))
    return im


@functools.lru_cache(256)
def avatar(species: str | None, r: int, grey=False, ring=WHITE) -> Image.Image:
    """Round portrait with a ring; '?' for a slot that is not decided yet."""
    size = 2 * r
    im = Image.new("RGBA", (size + 16, size + 16), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    if species is None:
        d.ellipse((8, 8, size + 8, size + 8), fill=(20, 20, 24, 230), outline=(255, 255, 255, 160), width=5)
        q = text("?", int(r * 1.1), WHITE, shadow=False)
        im.alpha_composite(q, ((im.width - q.width) // 2, (im.height - q.height) // 2))
        return im
    face = shot(species, 0, size, size).convert("RGBA")
    if grey:
        face = ImageEnhance.Brightness(ImageOps.grayscale(face.convert("RGB")).convert("RGBA")).enhance(0.6)
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, size - 1, size - 1), fill=255)
    im.paste(face, (8, 8), mask)
    d.ellipse((4, 4, size + 12, size + 12), outline=ring + (255,), width=7)
    return im


def badge(arena: str, size: int = 44, label: str | None = None) -> Image.Image:
    """Pill in the arena colour: a habitat 'type' tag."""
    t = text(label or arena.upper(), size, WHITE, shadow=False)
    w, h = t.width + int(size * 1.4), int(size * 1.55)
    im = rounded(w, h, h // 2, ARENA_COL[arena] + (255,), WHITE + (255,), 4)
    im.alpha_composite(t, ((w - t.width) // 2, (h - t.height) // 2))
    return im


def rounded(w, h, r, fill, outline=None, width=0) -> Image.Image:
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(im).rounded_rectangle((0, 0, w - 1, h - 1), r, fill=fill, outline=outline, width=width)
    return im


# ----------------------------------------------------------------------------- the video
class Video:
    def __init__(self, ka: str, kb: str, lines: list[voice.Line] | None = None, match=None, matches=None):
        db = matchup.load_animals()
        self.ka, self.kb = ka, kb
        self.A, self.B = matchup.find(db, ka), matchup.find(db, kb)
        self.match, self.matches = match, matches
        self.arena = getattr(match, "arena", None)
        self.result = matchup.duel(self.A, self.B, self.arena)
        self.next = None
        if match is not None:
            import tournament as T
            self.next = T.next_match(matches, match)
        self.lines = lines or self.make_script()
        for ln in self.lines:          # without audio (storyboard dry-run) estimate durations
            if ln.audio is None:
                ln.audio = np.zeros(int(len(ln.text) * 0.062 * voice.SR), np.float32)
                ln.words = voice.word_times(ln.text, ln.duration)
        self.segs, self.voice_at, self.total = timeline(self.lines)
        self.winner = "a" if self.result["winner"] == self.A["name"] else "b"
        self.rnd = np.random.default_rng(7)
        self.hits = self._fight_plan()

    def make_script(self):
        if self.match is None:
            return script(self.A, self.B, self.result)
        return tournament_script(self.A, self.B, self.result, self.match, self.next, (self.ka, self.kb))

    # ---- helpers
    def sp(self, side):
        return self.ka if side == "a" else self.kb

    def ani(self, side):
        return self.A if side == "a" else self.B

    def img(self, side, i, want_facing=0):
        """Photo i of a side, mirrored so it looks towards want_facing (+1 right / -1 left)."""
        sp = self.sp(side)
        face = FACING.get(sp, (0, 0, 0))[i]
        flip = bool(want_facing and face and face != want_facing)
        return photo(sp, i, flip), focus(sp, i, flip), flip

    def seg_at(self, f):
        for s in self.segs:
            if s.start <= f < s.end:
                return s
        return self.segs[-1]

    def _fight_plan(self):
        """Clashes in the fight segment: (frame, attacker, damage %). Loser ends at 0 HP."""
        s = next(x for x in self.segs if x.kind == "fight")
        w, l = self.winner, ("b" if self.winner == "a" else "a")
        close = self.result.get("close", False)
        left = 22 if close else 55             # winner HP left at the end
        plan = [(l, 0.9, 30), (w, 2.0, 34), (l, 3.1, 78 - left - 30 + 22 - 22), (w, 4.3, 66)]
        # damage to the winner: plan[0] and plan[2] (attacks by the loser) add up to 100 - left
        d0 = 0.45 * (100 - left)
        plan[0] = (l, 0.9, d0)
        plan[2] = (l, 3.1, 100 - left - d0)
        plan[1] = (w, 2.0, 38)
        plan[3] = (w, 4.3, 62)                 # the K.O.
        return [(s.start + int(t * FPS), att, dmg) for att, t, dmg in plan]

    def hp(self, side, f):
        """Health (0..100) of a side at frame f, with a short drain animation per hit."""
        v = 100.0
        for hf, att, dmg in self.hits:
            if att != side and f >= hf:
                v -= dmg * ease_out((f - hf) / 6)
        return max(0.0, v)

    def hp_ghost(self, side, f):
        v = 100.0
        for hf, att, dmg in self.hits:
            if att != side and f >= hf:
                v -= dmg * ease_out((f - hf - 10) / 12)
        return max(0.0, v)

    def shake_at(self, f):
        amp = 0.0
        for hf, *_ in self.hits:
            if 0 <= f - hf < 12:
                amp = max(amp, 28 * (1 - (f - hf) / 12))
        s0 = self.segs[0]
        if 0 <= f - (s0.start + 10) < 9:
            amp = max(amp, 18 * (1 - (f - s0.start - 10) / 9))
        for sg in self.segs:
            if sg.kind == "round":
                rf = sg.start + int(sg.data["reveal"] * FPS)
                if 0 <= f - rf < 7:
                    amp = max(amp, 14 * (1 - (f - rf) / 7))
        if amp == 0:
            return 0, 0
        r = np.random.default_rng(f)
        return int(r.uniform(-amp, amp)), int(r.uniform(-amp, amp))

    # ---- frame
    def frame(self, f: int) -> Image.Image:
        s = self.seg_at(f)
        canvas = Image.new("RGBA", (W, H), (12, 12, 16, 255))
        getattr(self, "draw_" + s.kind)(canvas, s, f)
        canvas.alpha_composite(vignette())
        if s.kind in ("round", "score"):
            self.draw_scoreboard(canvas, f)
        self.draw_caption(canvas, f, s)
        dx, dy = self.shake_at(f)
        if dx or dy:
            shifted = Image.new("RGBA", (W, H), BLACK + (255,))
            shifted.alpha_composite(canvas, (dx, dy))
            canvas = shifted
        # white flash on cuts and hits
        fl = self.flash_at(f)
        if fl > 0:
            canvas = Image.blend(canvas, Image.new("RGBA", (W, H), (255, 255, 255, 255)), fl)
        return canvas.convert("RGB")

    def flash_at(self, f):
        a = 0.0
        fs = next(x for x in self.segs if x.kind == "fight")
        if self.match is not None and 0 <= f - fs.start < 10:
            return 0.85 if (f - fs.start) in (0, 1, 4, 5) else 0.0     # two quick white blinks
        for s in self.segs[1:]:
            if s.kind in ("round", "fight", "result") and 0 <= f - s.start < 5:
                a = max(a, 0.55 * (1 - (f - s.start) / 5))
        for hf, *_ in self.hits:
            if 0 <= f - hf < 4:
                a = max(a, 0.8 * (1 - (f - hf) / 4))
        return a

    # ---- split screen: A on top, B at the bottom
    def split(self, canvas, f, i_a, i_b, zoom0=1.08, zoom1=1.18, prog=0.0, dim_a=0.0, dim_b=0.0, off=(0, 0)):
        hh = H // 2
        for side, i, y0, dim, o in (("a", i_a, 0, dim_a, off[0]), ("b", i_b, hh, dim_b, off[1])):
            flip = self.img(side, i, want_facing=(1 if side == "a" else -1))[2]
            z = lerp(zoom0, zoom1, prog)
            tile = shot(self.sp(side), i, W, hh + 40, z, flip).convert("RGBA")
            if dim > 0:
                tile = Image.blend(tile, Image.new("RGBA", tile.size, (0, 0, 0, 255)), dim)
            canvas.alpha_composite(tile, (int(o), y0 - 20 if side == "b" else 0))
        # diagonal divider
        d = ImageDraw.Draw(canvas)
        d.polygon([(0, hh - 34), (W, hh - 74), (W, hh + 34), (0, hh + 74)], fill=(10, 10, 12, 255))
        d.polygon([(0, hh - 22), (W, hh - 62), (W, hh - 50), (0, hh - 10)], fill=GOLD + (255,))
        d.polygon([(0, hh + 50), (W, hh + 10), (W, hh + 22), (0, hh + 62)], fill=GOLD + (255,))

    def draw_hook(self, canvas, s, f):
        t = s.t(f)
        hh = H // 2
        # faces slide in from opposite sides
        ina = ease_out(t / 0.35)
        inb = ease_out((t - 0.12) / 0.35)
        self.split(canvas, f, 0, 0, 1.0, 1.12, s.p(f), off=((1 - ina) * -W, (1 - inb) * W))
        canvas.alpha_composite(gradient(H, 0.0, 0.0))
        na, nb = self.A["name"].upper(), self.B["name"].upper()
        paste(canvas, text_fit(na, 150, 940, WHITE, italic=True), W / 2, hh - 300, pop(t - 0.2))
        paste(canvas, text_fit(nb, 150, 940, WHITE, italic=True), W / 2, hh + 300, pop(t - 0.35))
        vs = pop(t - 0.33, 0.25) * (1 + 0.04 * math.sin(t * 9))
        paste(canvas, starburst(150, RED, 12, 3), W / 2, hh, vs * 0.95, angle=t * 25)
        paste(canvas, text("VS", 130, WHITE, italic=True), W / 2, hh, vs)
        if self.match is not None:
            paste(canvas, text("ANIMAL WORLD CUP", 92, GOLD, italic=True), W / 2, 270, pop(t - 0.05))
            paste(canvas, text(self.match.title, 70, WHITE, italic=True), W / 2, 385, pop(t - 0.25))
            if self.arena:
                paste(canvas, badge(self.arena, 40, self.arena.upper() + " ARENA"), W / 2, 480, pop(t - 0.4))
        elif t > 0.6:
            paste(canvas, text("WHO WINS?", 120, GOLD, italic=True), W / 2, 330, pop(t - 0.6), angle=4)
        if t > 1.2:
            paste(canvas, text("COMMENT YOUR PICK!", 54, WHITE), W / 2, H - 330, pop(t - 1.2))

    def draw_intro(self, canvas, s, f):
        """'In the red corner…' — ring names, corner colours, a boxing-poster feel."""
        import tournament as T
        t, hh = s.t(f), H // 2
        blue = s.data["blue"]
        self.split(canvas, f, 0, 0, 1.15, 1.28, s.p(f), dim_b=0.55 * (1 - ease_out((t - blue) / 0.25)))
        for y0, col in ((0, (200, 20, 20)), (hh, (20, 60, 210))):
            tint = Image.new("RGBA", (W, hh), col + (70,))
            canvas.alpha_composite(tint, (0, y0))
        canvas.alpha_composite(gradient(hh, 0.0, 0.5), (0, 0))
        canvas.alpha_composite(gradient(hh, 0.5, 0.0), (0, hh))
        for side, y, t0, lab in (("a", hh - 390, 0.0, "RED CORNER"), ("b", hh + 260, blue, "BLUE CORNER")):
            sp = self.sp(side)
            nick = T.NICKNAMES[sp].upper()
            paste(canvas, text(lab, 54, (255, 90, 90) if side == "a" else (120, 170, 255), italic=True), W / 2, y - 90, pop(t - t0))
            paste(canvas, text_fit(self.ani(side)["name"].upper(), 140, 900, WHITE, italic=True), W / 2, y + 30, pop(t - t0 - 0.12))
            paste(canvas, text_fit(nick, 64, 940, GOLD, italic=True), W / 2, y + 150, pop(t - t0 - 0.3))
            hab = self.ani(side).get("habitat")
            if hab:
                paste(canvas, badge(hab, 40), W / 2, y + 245, pop(t - t0 - 0.45))

    def draw_bracket(self, canvas, s, f):
        """The tournament bracket after this match, with the next match highlighted."""
        t = s.t(f)
        m, ms = self.match, self.matches
        canvas.alpha_composite(self.backdrop(self.winner, 1, 1.0))
        canvas.alpha_composite(gradient(H, 0.55, 0.55))
        paste(canvas, text("ANIMAL WORLD CUP", 96, GOLD, italic=True), W / 2, 280, pop(t))
        played = {x.number for x in ms if x.number <= m.number}
        slots = {}   # (stage, slot) -> animal or None
        for x in ms:
            if x.stage == 0:                 # later rounds fill up only with winners already shown
                slots[(0, 2 * x.index)] = x.a
                slots[(0, 2 * x.index + 1)] = x.b
            if x.number in played:
                slots[(x.stage + 1, x.index)] = x.winner
        losers = {(x.a if x.winner == x.b else x.b) for x in ms if x.number in played}
        # positions: quarter-finals in two outer columns, semis inside, final + champion in the middle
        ys = [640, 860, 1180, 1400]
        pos = {}
        for i in range(8):
            pos[(0, i)] = (115 if i < 4 else W - 115, ys[i % 4])
        for i in range(4):
            pos[(1, i)] = (295 if i < 2 else W - 295, (ys[(2 * i) % 4] + ys[(2 * i + 1) % 4]) / 2)
        pos[(2, 0)], pos[(2, 1)] = (W / 2 - 105, 1020), (W / 2 + 105, 1020)
        pos[(3, 0)] = (W / 2, 760)
        d = ImageDraw.Draw(canvas)
        links = [((0, i), (1, i // 2)) for i in range(8)] + [((1, i), (2, i // 2)) for i in range(4)] + \
                [((2, 0), (3, 0)), ((2, 1), (3, 0))]
        for a_, b_ in links:
            (x0, y0), (x1, y1) = pos[a_], pos[b_]
            hot = slots.get(a_) and slots.get(a_) == slots.get(b_)
            d.line([(x0, y0), ((x0 + x1) / 2, y0), ((x0 + x1) / 2, y1), (x1, y1)],
                   fill=GOLD + (255,) if hot else (255, 255, 255, 140), width=8 if hot else 4)
        nxt = self.next
        for key, (x, y) in pos.items():
            sp = slots.get(key)
            r = {0: 66, 1: 74, 2: 80, 3: 105}[key[0]]
            k = pop(t - 0.1 - 0.04 * (key[0] * 4 + key[1] % 4), 0.25)
            ring = GOLD if key[0] == 3 and sp else WHITE
            if nxt is not None and sp in (nxt.a, nxt.b) and key[0] == nxt.stage:
                ring = GOLD
                k *= 1 + 0.06 * math.sin(t * 8)
            out = sp in losers and slots.get((key[0] + 1, key[1] // 2)) != sp   # lost in this round
            paste(canvas, avatar(sp, r, grey=out, ring=ring), x, y, k)
        if nxt is not None:
            db = matchup.load_animals()
            paste(canvas, text("NEXT:", 64, WHITE), W / 2, 1530, pop(t - 0.6))
            paste(canvas, text_fit(f"{db[nxt.a]['name'].upper()} VS {db[nxt.b]['name'].upper()}", 96, 960, GOLD, italic=True),
                  W / 2, 1625, pop(t - 0.7))
            if nxt.arena:
                paste(canvas, badge(nxt.arena, 40, nxt.arena.upper() + " ARENA"), W / 2, 1735, pop(t - 0.85))
        else:
            paste(canvas, text("CHAMPION!", 110, GOLD, italic=True), W / 2, 1560, pop(t - 0.6), angle=-3)

    def draw_round(self, canvas, s, f):
        t, fld, idx = s.t(f), s.data["field"], s.data["index"]
        title, unit = ROUNDS[idx][1], ROUNDS[idx][2]
        w = round_winner(self.A, self.B, fld)
        reveal = s.data["reveal"]
        dim = 0.55 * ease_out((t - reveal) / 0.2)
        ia, ib = [(1, 1), (2, 2), (1, 2), (2, 1), (1, 1)][idx]
        slide = (1 - ease_out(t / 0.22)) * W * 0.6         # whip-pan in: top from the right, bottom from the left
        punch = 0.06 * math.exp(-max(0.0, t - reveal) * 7) if t > reveal else 0
        self.split(canvas, f, ia, ib, 1.05 + punch, 1.16 + punch, s.p(f),
                   dim_a=dim if w == "b" else 0, dim_b=dim if w == "a" else 0, off=(slide, -slide))
        hh = H // 2
        canvas.alpha_composite(gradient(hh, 0.0, 0.55), (0, 0))
        canvas.alpha_composite(gradient(hh, 0.55, 0.0), (0, hh))
        # round title on the divider
        band = pop(t, 0.3)
        paste(canvas, text(f"ROUND {idx + 1}", 52, GOLD, italic=True), W / 2, hh - 112, band)
        paste(canvas, text(title, 96, WHITE, italic=True), W / 2, hh + 2, band, angle=2)
        # values with bars
        va, vb = self.A[fld] or 0, self.B[fld] or 0
        mx = max(va, vb) or 1
        for side, v, yv, xv in (("a", va, hh - 300, 340), ("b", vb, hh + 330, W - 340)):   # beside the head, not on it
            an = self.ani(side)
            k = ease_out((t - 0.15 - (0 if side == "a" else 0.15)) / 0.45)
            col = GOLD if (w == side and t > reveal) else WHITE
            paste(canvas, text(an["name"].upper(), 60, WHITE), xv, yv - 120, pop(t - 0.2))
            if k > 0:
                cur = dict(an)
                cur[fld] = v * k if v >= 100 else round(v * k, 0 if isinstance(v, int) else 1)
                cur[fld] = int(cur[fld]) if isinstance(v, int) else cur[fld]
                if an[fld] is None:
                    cur[fld] = None
                paste(canvas, text_fit(shown(cur, fld, unit), 120, 600, col), xv, yv, 1 + 0.08 * pop(t - reveal) * (w == side) - 0.08 * (w == side and t > reveal))
                bw = int(560 * k * v / mx)
                canvas.alpha_composite(rounded(580, 34, 17, (0, 0, 0, 170)), (xv - 290, int(yv + 85)))
                if bw > 8:
                    canvas.alpha_composite(rounded(bw, 26, 13, col + (255,)), (xv - 280, int(yv + 89)))
            if w == side and t > reveal:
                paste(canvas, text("+1", 110, GOLD, italic=True), xv + (230 if side == "a" else -230), yv - 125, pop(t - reveal), angle=-8)
        if w is None and t > reveal:
            paste(canvas, text("TIE!", 110, GOLD, italic=True), W - 170, hh - 120, pop(t - reveal), angle=-8)

    def draw_score(self, canvas, s, f):
        t = s.t(f)
        self.split(canvas, f, 0, 0, 1.15, 1.3, s.p(f))
        canvas.alpha_composite(gradient(H, 0.35, 0.35))
        sa, sb = score(self.A, self.B)
        paste(canvas, text(f"{sa} : {sb}", 260, GOLD, italic=True), W / 2, H / 2, pop(t, 0.3))

    def draw_arena(self, canvas, s, f):
        """The arena reveal: whose home turf is it?"""
        t, ar = s.t(f), self.arena
        homes = [sd for sd in "ab" if home(self.ani(sd), ar)]
        bg_side = homes[0] if homes else self.winner
        bg = shot(self.sp(bg_side), 1, W, H, lerp(1.05, 1.12, s.p(f))).filter(ImageFilter.GaussianBlur(6)).convert("RGBA")
        canvas.alpha_composite(bg)
        canvas.alpha_composite(Image.new("RGBA", (W, H), ARENA_COL[ar] + (70,)))
        canvas.alpha_composite(gradient(H, 0.3, 0.3))
        paste(canvas, text("ARENA", 80, GOLD, italic=True), W / 2, 400, pop(t))
        paste(canvas, text_fit(ar.upper(), 240, 980, WHITE, italic=True), W / 2, 590, pop(t - 0.1, 0.3), angle=-3)
        paste(canvas, badge(ar, 50, ar.upper() + " ARENA"), W / 2, 780, pop(t - 0.2))
        for sd, x in (("a", W / 2 - 250), ("b", W / 2 + 250)):
            an = self.ani(sd)
            out = matchup.arena_factor(an, ar) < 1
            paste(canvas, avatar(self.sp(sd), 205, grey=False, ring=GOLD if sd in homes else WHITE), x, 1130,
                  pop(t - 0.35) * (1 + (0.05 * math.sin(t * 8) if sd in homes else 0)))
            paste(canvas, text_fit(an["name"].upper(), 80, 460, WHITE), x, 1400, pop(t - 0.45))
            paste(canvas, badge(an["habitat"], 42), x, 1500, pop(t - 0.5))
            if sd in homes and t > 0.8:
                paste(canvas, text_fit("HOME TURF!", 88, 470, GOLD, italic=True), x, 1640, pop(t - 0.8), angle=-6)
            elif out and t > 0.8:
                paste(canvas, text_fit("OUT OF ITS ELEMENT", 56, 470, (200, 200, 210), italic=True), x, 1640, pop(t - 0.8))

    def draw_scoreboard(self, canvas, f):
        s = self.seg_at(f)
        upto = s.data.get("index", 9) + 1 if s.kind == "round" else None
        reveal_done = s.kind != "round" or s.t(f) > s.data["reveal"]
        sa, sb = score(self.A, self.B, upto if reveal_done else (upto - 1 if upto else None))
        y = 250
        canvas.alpha_composite(rounded(700, 96, 48, (0, 0, 0, 200), GOLD + (255,), 4), (W // 2 - 350, y - 48))
        paste(canvas, text_fit(self.A["name"].upper(), 46, 200, WHITE, shadow=False), W / 2 - 215, y)
        paste(canvas, text_fit(self.B["name"].upper(), 46, 200, WHITE, shadow=False), W / 2 + 215, y)
        paste(canvas, text(f"{sa} : {sb}", 64, GOLD, shadow=False), W / 2, y)

    def cut_facing(self, side, i, want):
        sp = self.sp(side)
        face = FACING.get(sp, (0, 0, 0))[i]
        return cutout(sp, i, flip=bool(face and face != want))

    def backdrop(self, side, i, zoom=1.0):
        """Blurred, darkened full-screen photo: a stage for the cut-out animals."""
        key = (side, i)
        if not hasattr(self, "_bd"):
            self._bd = {}
        if key not in self._bd:
            b = shot(self.sp(side), i, W, H).filter(ImageFilter.GaussianBlur(14))
            b = ImageEnhance.Brightness(b).enhance(0.55).convert("RGBA")
            self._bd[key] = b
        b = self._bd[key]
        if zoom > 1.001:
            b = cover(b, W, H, zoom)
        return b

    def draw_fight(self, canvas, s, f):
        t = s.t(f)
        cur = 0
        for n, (hf, *_) in enumerate(self.hits):
            if f >= hf - 14:
                cur = n
        hf, att, dmg = self.hits[cur]
        dfd = "b" if att == "a" else "a"
        dt = (f - hf) / FPS
        ko = cur == len(self.hits) - 1
        side_x = -1 if att == "a" else 1              # attacker comes from this side
        canvas.alpha_composite(self.backdrop(dfd, 1, 1.0 + 0.04 * ease_out((dt + 0.5) / 1.5)))
        canvas.alpha_composite(gradient(H, 0.35, 0.0))
        gy = H * 0.66                                  # "ground" line for the animals' centres
        # defender, facing the attacker; recoils on impact, falls over on the K.O.
        dcut = self.cut_facing(dfd, ACTION.get(self.sp(dfd), 2), side_x)
        dsc = 900 / dcut.width
        rec = (math.sin(clamp(dt / 0.45) * math.pi) if 0 <= dt else 0)
        dx = W / 2 - side_x * (210 + 90 * rec)
        ang = side_x * 9 * rec
        dy = 0.0
        if ko and dt > 0:
            fall = ease_out((dt - 0.1) / 0.5)
            ang = side_x * 80 * fall
            dy = 120 * fall
            dx = W / 2 - side_x * (300 + 60 * fall)
            if dt > 0.15:
                g = ImageOps.grayscale(dcut.convert("RGB")).convert("RGBA")
                g.putalpha(dcut.getchannel("A"))
                dcut = g
        paste(canvas, dcut, dx, gy + dy, dsc, angle=ang)
        if t < 0.8:
            paste(canvas, text("FIGHT!", 220, RED, italic=True), W / 2, H * 0.36, pop(t, 0.25), angle=-5)
        # attacker lunges in from its side, facing the defender
        acut = self.cut_facing(att, ACTION.get(self.sp(att), 2), -side_x)
        k = ease_out((dt + 0.45) / 0.45)
        back = ease_out((dt - 0.15) / 0.4) if dt > 0.15 else 0
        ax = lerp(W / 2 + side_x * 1200, W / 2 + side_x * 120, k) + side_x * 220 * back
        hop = -40 * math.sin(clamp((dt + 0.45) / 0.45) * math.pi) if dt < 0 else 0
        if ko and dt > 0.6:
            hop = -30 * abs(math.sin((dt - 0.6) * 5))         # victory bounce
        paste(canvas, acut, ax, gy - 30 + hop, 980 / acut.width * (1 + 0.12 * k), angle=-side_x * 6 * k * (1 - back))
        if 0 <= dt < 0.55:
            word = "K.O.!" if ko else ("BAM!", "POW!", "WHAM!")[cur % 3]
            cx = W / 2 - side_x * 120
            paste(canvas, starburst(250, GOLD, 16, cur), cx, gy - 260, pop(dt, 0.15) * 1.1, angle=cur * 17)
            paste(canvas, text(word, 140, RED, italic=True), cx, gy - 260, pop(dt, 0.18), angle=-8)
        if ko and dt >= 0.55:
            paste(canvas, text("K.O.!", 250, RED, italic=True), W / 2, H * 0.36, 1 + 0.03 * math.sin(dt * 6), angle=-8)
            for k2 in range(3):                               # dizzy stars over the loser
                a2 = dt * 4 + k2 * 2.1
                paste(canvas, starburst(26, GOLD, 5, k2), dx + 110 * math.cos(a2) - side_x * 60,
                      gy + dy - 170 + 30 * math.sin(a2), 1)
        self.draw_health(canvas, f)
        if self.match is not None and -0.45 <= dt < 1.0:
            import tournament as T
            moves = T.MOVES.get(self.sp(att), ("Tackle", "Slam"))
            n_att = sum(1 for x in self.hits[:cur] if x[1] == att)
            msg = f"{self.ani(att)['name'].upper()} USES {moves[n_att % 2].upper()}!"
            if dt >= 0.15:
                msg = "CRITICAL HIT!" if ko else ("HOME TURF BONUS!" if self.arena and home(self.ani(att), self.arena) and n_att == 0 else msg)
            self.battle_box(canvas, msg)

    def battle_box(self, canvas, msg):
        """Retro RPG dialogue box at the bottom of the screen."""
        y0 = H - 400
        canvas.alpha_composite(rounded(960, 170, 22, (250, 250, 245, 245), (40, 40, 52, 255), 10), (W // 2 - 480, y0))
        size = 60
        fnt = ImageFont.truetype(FONT, size)
        while fnt.getlength(msg) > 840 and size > 30:
            size -= 2
            fnt = ImageFont.truetype(FONT, size)
        d = ImageDraw.Draw(canvas)
        d.text((W // 2 - 425, y0 + 85), msg, font=fnt, fill=(30, 30, 40, 255), anchor="lm")
        # the little "more text" arrow
        d.polygon([(W // 2 + 420, y0 + 120), (W // 2 + 450, y0 + 120), (W // 2 + 435, y0 + 140)], fill=(30, 30, 40, 255))

    def draw_health(self, canvas, f):
        y = 250
        for side, x0, align in (("a", 60, "l"), ("b", W // 2 + 30, "r")):
            wbar = W // 2 - 90
            hp, ghost = self.hp(side, f), self.hp_ghost(side, f)
            canvas.alpha_composite(rounded(wbar + 12, 58, 14, (0, 0, 0, 220), WHITE + (255,), 3), (x0 - 6, y - 29))
            hpcol = (60, 210, 90) if hp > 50 else (245, 200, 40) if hp > 20 else RED
            for v, col in ((ghost, (255, 255, 255)), (hp, hpcol)):
                bw = int(wbar * v / 100)
                if bw > 4:
                    bx = x0 if align == "l" else x0 + wbar - bw
                    canvas.alpha_composite(rounded(bw, 46, 10, col + (255,)), (bx, y - 23))
            name = text(self.ani(side)["name"].upper(), 50, WHITE)
            paste(canvas, name, x0 + (name.width / 2 if align == "l" else wbar - name.width / 2), y + 70)

    def draw_result(self, canvas, s, f):
        t = s.t(f)
        win = self.winner
        canvas.alpha_composite(self.backdrop(win, 1, lerp(1.0, 1.08, s.p(f))))
        paste(canvas, rays(), W / 2, H * 0.6, 1, alpha=0.5 * ease_out(t / 0.4), angle=t * 12)
        cut = self.cut_facing(win, ACTION.get(self.sp(win), 2), -1 if win == "b" else 1)
        paste(canvas, cut, W / 2, H * 0.6, 1050 / cut.width * lerp(0.95, 1.05, s.p(f)) * pop(t, 0.35))
        canvas.alpha_composite(gradient(H, 0.35, 0.0))
        name = self.ani(win)["name"].upper()
        paste(canvas, text_fit(name, 190, 920, GOLD, italic=True), W / 2, 390, pop(t - 0.1, 0.3), angle=-3)
        word = "WINS!" if self.match is None else ("CHAMPION!" if self.match.stage == 2 else "GOES THROUGH!")
        paste(canvas, text_fit(word, 210, 980, WHITE, italic=True), W / 2, 600, pop(t - 0.3, 0.3), angle=-3)
        for k in range(14):
            r = np.random.default_rng(k)
            x, y0, sp = r.uniform(80, W - 80), r.uniform(150, 900), r.uniform(0.6, 1.4)
            a = 0.5 + 0.5 * math.sin(t * 5 * sp + k)
            if t > 0.3:
                paste(canvas, starburst(18, GOLD, 4, k), x, y0 + 20 * math.sin(t * sp), a * 0.9)
        if t > 0.6:
            box = self.result["reason"] if self.match is None else next(
                ln.text for ln in self.lines if ln.key == "result")
            self.text_box(canvas, box, H - 560, clamp((t - 0.6) / 0.3))

    def text_box(self, canvas, s, y, a):
        f = ImageFont.truetype(FONT, 62)
        words, lines, cur = s.split(), [], ""
        for w in words:
            if f.getlength((cur + " " + w).strip()) > 860:
                lines.append(cur)
                cur = w
            else:
                cur = (cur + " " + w).strip()
        lines.append(cur)
        h = 90 * len(lines) + 60
        box = rounded(940, h, 36, (0, 0, 0, int(190 * a)), GOLD + (int(255 * a),), 4)
        canvas.alpha_composite(box, (W // 2 - 470, int(y)))
        for i, ln in enumerate(lines):
            paste(canvas, text(ln, 62, WHITE, shadow=False), W / 2, y + 75 + 90 * i, 1, alpha=a)

    def draw_cta(self, canvas, s, f):
        if self.match is not None:
            return self.draw_bracket(canvas, s, f)
        t = s.t(f)
        self.split(canvas, f, 0, 0, 1.12, 1.2, s.p(f))
        canvas.alpha_composite(gradient(H, 0.45, 0.45))
        paste(canvas, text("DISAGREE?", 150, GOLD, italic=True), W / 2, 560, pop(t - 0.1))
        paste(canvas, text("TELL US IN THE", 84, WHITE), W / 2, 760, pop(t - 0.3))
        paste(canvas, text("COMMENTS ↓", 110, WHITE), W / 2, 880, pop(t - 0.4))
        if t > 0.6:
            paste(canvas, text("WHICH FIGHT NEXT?", 92, GOLD, italic=True), W / 2, 1220, pop(t - 0.6), angle=-3)

    # ---- captions (spoken words), not during the stat rounds: those show the numbers
    def caption_chunks(self):
        out = []
        for ln in self.lines:
            if ln.key not in self.voice_at or ln.key.startswith("r:") or ln.key in ("fight", "result", "cta", "hook", "intro", "arena"):
                continue
            t0 = self.voice_at[ln.key] / FPS
            for txt, a, b in voice.chunks(ln.words, 3):
                out.append((txt, t0 + a, t0 + b))
        return out

    def draw_caption(self, canvas, f, s):
        if not hasattr(self, "_caps"):
            self._caps = self.caption_chunks()
        t = f / FPS
        for txt, a, b in self._caps:
            if a <= t < b + 0.08:
                paste(canvas, text(txt.upper(), 88, WHITE), W / 2, H * 0.5 + 330, pop(t - a, 0.15))
                break

    # ---- audio
    def audio(self):
        ev = []
        for ln in self.lines:
            if ln.key in self.voice_at:
                ev.append((self.voice_at[ln.key] / FPS, ln.audio, 1.0, "v"))
        s0 = self.segs[0]
        ev.append(((s0.start + 8) / FPS, sfx_boom(), 0.8, "s"))
        for s in self.segs[1:]:
            ev.append((s.start / FPS - 0.25, voice.sfx_whoosh(0.4, seed=s.start), 0.35, "s"))
            if s.kind == "round":
                reveal = s.start / FPS + s.data["reveal"]
                ev.append((reveal, voice.sfx_ding(), 0.45, "s"))
        for n, (hf, *_) in enumerate(self.hits):
            ev.append((hf / FPS - 0.35, voice.sfx_whoosh(0.35, seed=90 + n), 0.4, "s"))
            ev.append((hf / FPS, voice.sfx_impact(seed=n), 0.9, "s"))
            ev.append((hf / FPS, sfx_boom(0.5), 0.5, "s"))
        fs = next(x for x in self.segs if x.kind == "fight")
        ev.append((fs.start / FPS, sfx_bell(), 0.6, "s"))
        ev.append((fs.start / FPS + 0.28, sfx_bell(), 0.6, "s"))
        res = next(x for x in self.segs if x.kind == "result")
        ev.append((res.start / FPS + 0.1, voice.sfx_ding(), 0.6, "s"))
        total = self.total / FPS
        out = np.zeros(int(total * voice.SR) + voice.SR, np.float32)
        vmask = np.zeros_like(out)
        for t0, clip, g, kind in ev:
            i = max(0, int(t0 * voice.SR))
            j = min(len(out), i + len(clip))
            out[i:j] += g * clip[: j - i]
            if kind == "v":
                vmask[i:j] = 1
        # music bed, ducked under the voice
        bed = beat(total, bpm=132)[: len(out)]
        duck = np.convolve(vmask, np.ones(4000) / 4000, mode="same")
        out[: len(bed)] += bed * (0.32 - 0.18 * duck[: len(bed)])
        return np.tanh(out * 1.1) * 0.9


# ----------------------------------------------------------------------------- sound
def sfx_boom(dur=1.0):
    n = int(dur * voice.SR)
    t = np.arange(n) / voice.SR
    f = 55 + 70 * np.exp(-t * 9)
    return (np.sin(2 * np.pi * np.cumsum(f) / voice.SR) * np.exp(-t * 3.5)).astype(np.float32)


def sfx_bell(dur=1.2):
    """Boxing ring bell: inharmonic partials, fast attack, long ring."""
    n = int(dur * voice.SR)
    t = np.arange(n) / voice.SR
    tone = sum(np.sin(2 * np.pi * f * t) * a for f, a in ((830, 1), (1990, 0.5), (3010, 0.3), (4150, 0.15)))
    return (0.4 * tone * np.exp(-t * 3.2) * np.minimum(t / 0.002, 1)).astype(np.float32)


def beat(total_s, bpm=124):
    """Simple driving beat: kick on every beat, hats on the off-beats, a low pulse."""
    SR = voice.SR
    out = np.zeros(int(total_s * SR) + SR, np.float32)
    step = 60 / bpm
    kick = sfx_boom(0.35) * 0.9
    rnd = np.random.default_rng(3)
    hat = (rnd.standard_normal(int(0.05 * SR)) * np.exp(-np.arange(int(0.05 * SR)) / 300)).astype(np.float32)
    hat = np.diff(hat, prepend=0) * 0.5
    t, k = 0.0, 0
    while t < total_s:
        i = int(t * SR)
        out[i:i + len(kick)] += kick[: len(out) - i]
        j = int((t + step / 2) * SR)
        out[j:j + len(hat)] += hat[: max(0, len(out) - j)]
        t += step
        k += 1
    tt = np.arange(len(out)) / SR
    pulse = 0.12 * np.sin(2 * np.pi * 55 * tt) * (0.5 + 0.5 * np.sin(2 * np.pi * tt / step / 2))
    return out + pulse.astype(np.float32)


# ----------------------------------------------------------------------------- output
def description(v: Video) -> str:
    A, B = v.A, v.B
    if v.match is not None:
        m = v.match
        tags = ["#animalworldcup", "#whowins", "#animals", "#wildlife", "#animalfight",
                f"#{A['name'].lower()}", f"#{B['name'].lower()}", "#shorts", "#fyp"]
        cred = "\n".join(photos.credits([v.ka, v.kb]))
        return (f"🏆 Animal World Cup – {m.title.title()}: {A['name']} vs {B['name']}! "
                + (f"Arena: {m.arena.title()} – home turf matters! " if getattr(m, "arena", None) else "")
                + f"Who wins? Watch until the end and drop your pick in the comments 👇 "
                f"Match {m.number} of 7 – follow so you don't miss the next fight!\n\n"
                + " ".join(tags) + "\n\nPhotos (Wikimedia Commons; cropped, cut out and colour-graded):\n" + cred
                + "\nThis video is licensed CC BY-SA 4.0.\n")
    tags = ["#whowins", "#animals", "#wildlife", "#animalfight", "#versus",
            f"#{A['name'].lower()}", f"#{B['name'].lower()}", "#shorts", "#fyp"]
    cred = "\n".join(photos.credits([v.ka, v.kb]))
    # never reveal the winner here: people should watch until the end
    return (f"{A['name']} vs {B['name']}: who wins? 🤔 Watch until the end and tell us your pick in the comments! 👇\n\n"
            + " ".join(tags) + "\n\nPhotos (Wikimedia Commons; cropped, cut out and colour-graded):\n" + cred
            + "\nThis video is licensed CC BY-SA 4.0.\n")


def storyboard(v: Video, path: Path):
    picks = []
    for s in v.segs:
        if s.kind == "round" and s.data["index"] not in (0, 2):
            continue
        frac = {"hook": 0.75, "intro": 0.9, "round": 0.85, "score": 0.6, "arena": 0.85, "result": 0.8, "cta": 0.85}.get(s.kind)
        if s.kind == "fight":
            picks += [v.hits[0][0] - 4, v.hits[-1][0] + 12, v.hits[-1][0] + 40]
        else:
            picks.append(int(s.start + frac * (s.end - s.start)))
    thumbs = [v.frame(f).resize((W // 3, H // 3), Image.LANCZOS) for f in picks]
    sheet = Image.new("RGB", (len(thumbs) * (W // 3 + 12), H // 3), (20, 20, 20))
    for i, im in enumerate(thumbs):
        sheet.paste(im, (i * (W // 3 + 12), 0))
    sheet.save(path)
    return picks


def render(v: Video, path: Path, audio_path: Path):
    voice.write_wav(audio_path, v.audio())
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS),
           "-i", "-", "-i", str(audio_path), "-c:v", "libx264", "-preset", "medium", "-crf", "20",
           "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart", str(path)]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    for f in range(v.total):
        p.stdin.write(v.frame(f).tobytes())
        if f % 150 == 0:
            print(f"frame {f}/{v.total}", flush=True)
    p.stdin.close()
    if p.wait():
        raise SystemExit("ffmpeg failed")


def make_match(matches, m, storyboard_only=False, no_voice=False):
    """Render (or storyboard) one Animal World Cup match."""
    v0 = Video(m.a, m.b, match=m, matches=matches)
    lines = v0.lines if no_voice else voice.synthesize(v0.make_script(), speed=SPEED)
    v = Video(m.a, m.b, lines, match=m, matches=matches)
    OUT.mkdir(parents=True, exist_ok=True)
    name = f"awc_{m.number:02d}_{m.a}_{m.b}"
    if storyboard_only:
        storyboard(v, OUT / f"{name}_storyboard.png")
        print("storyboard:", OUT / f"{name}_storyboard.png", f"({v.total / FPS:.1f} s)")
        return v
    render(v, OUT / f"{name}.mp4", OUT / f"{name}.wav")
    (OUT / f"{name}.txt").write_text(description(v))
    (OUT / f"{name}.wav").unlink()
    print("video:", OUT / f"{name}.mp4", f"({v.total / FPS:.1f} s)")
    return v


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("animal_a")
    ap.add_argument("animal_b")
    ap.add_argument("--storyboard", action="store_true")
    ap.add_argument("--no-voice", action="store_true", help="estimate timing without TTS (fast dry run)")
    args = ap.parse_args(argv)
    t0 = time.time()
    db = matchup.load_animals()
    ka = next(k for k, a in db.items() if a is matchup.find(db, args.animal_a))
    kb = next(k for k, a in db.items() if a is matchup.find(db, args.animal_b))
    v0 = Video(ka, kb)
    lines = v0.lines if args.no_voice else voice.synthesize(script(v0.A, v0.B, v0.result), speed=SPEED)
    v = Video(ka, kb, lines)
    OUT.mkdir(parents=True, exist_ok=True)
    name = f"{ka}_{kb}_photo"
    if args.storyboard:
        storyboard(v, OUT / f"{name}_storyboard.png")
        print("storyboard:", OUT / f"{name}_storyboard.png")
    else:
        render(v, OUT / f"{name}.mp4", OUT / f"{name}.wav")
        (OUT / f"{name}.txt").write_text(description(v))
        (OUT / f"{name}.wav").unlink()
        print("video:", OUT / f"{name}.mp4")
    print(f"{v.total / FPS:.1f} s video, done in {time.time() - t0:.0f} s")


if __name__ == "__main__":
    main()
