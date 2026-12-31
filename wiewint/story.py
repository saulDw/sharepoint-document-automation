"""Narrated animal stories: still pictures brought to life locally, driven by stories.json.

Every story has its own scenes, structure and effects. A picture is split into a cut-out animal and a filled-in
background; both move on their own (camera push, breathing, gliding, wing beats) under weather particles.

    python3 story.py godwit --pictures      # generate missing pictures (free daily quota)
    python3 story.py godwit --cut           # cut-outs + clean backgrounds (once per new picture)
    python3 story.py godwit --storyboard    # one frame per scene
    python3 story.py godwit                 # out/videos/story_godwit.mp4 + .txt
Stories with real photos instead (`photos` in stories.json: name -> Wikimedia Commons title) use `photo` + `cam` per
scene: the camera moves from one [centre x, centre y, height] box (fractions of the photo) to another.
Moving footage: `shots` per scene, each {"clip": id in clips.json, "at": second, "cam": optional}; hard cuts in between.
Pictures live in assets/story/<key>/<image>.png (not committed; prompts are in stories.json).
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
from dataclasses import dataclass
from functools import lru_cache
from multiprocessing import Pool
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

import montage as M
import music
import voice

HERE = Path(__file__).resolve().parent
OUT = HERE / "out" / "videos"
W, H, FPS = 1080, 1920, 30
MIN_LEN = 62.0          # TikTok's Creator Rewards needs more than one minute
LEAD, TAIL, FADE = 0.35, 0.55, 0.4
OUTRO = 1.2             # the last picture holds a moment after the last word


def load(key: str) -> dict:
    """The story; `checked` = seconds per scene for which the framing of its footage was looked at (footage_seconds.json)."""
    d = json.loads((HERE / "stories.json").read_text())[key]
    p = HERE / "footage_seconds.json"
    seen = json.loads(p.read_text()).get(key, {}) if p.exists() else {}
    for s in d["scenes"]:
        if s["image"] in seen:
            s["checked"] = seen[s["image"]]
    return d


def pic(key: str, image: str) -> Path:
    return HERE / "assets" / "story" / key / f"{image}.png"


def missing(key: str) -> list[str]:
    return [s["image"] for s in load(key)["scenes"] if "src" not in s and not {"photo", "duo", "shots"} & set(s) and not pic(key, s["image"]).exists()]


# ----------------------------------------------------------------------------- pictures
IMAGE_SPACE = "https://mcp-tools-qwen-image-fast.hf.space"   # Qwen-Image (Apache 2.0), free ZeroGPU quota: ~5 a day


def photo(key: str, name: str) -> Path:
    return HERE / "assets" / "story" / key / f"photo_{name}.jpg"


def fetch_photos(key: str):
    """Download the story's Commons photos (free licences only) and keep their credits next to them."""
    import time
    import photos as P
    want = load(key).get("photos", {})
    if not want:
        return
    photo(key, "x").parent.mkdir(parents=True, exist_ok=True)
    cred = photo(key, "x").with_name("credits.json")
    meta = json.loads(cred.read_text()) if cred.exists() else {}
    if any(meta.get(n, {}).get("title") != t for n, t in want.items()):
        found = {x["title"]: x for x in P.info(list(want.values()))}
        meta = {n: found[t] for n, t in want.items()}
        cred.write_text(json.dumps(meta, indent=1))
    for n, x in meta.items():
        if not P.allowed(x["license"]):
            raise SystemExit(f"{x['title']}: license {x['license']!r} not allowed")
        if photo(key, n).exists():
            continue
        w = next((w for w in (3840, 1920, 1280, 960) if x["width"] > w), 960)      # standard thumbnail widths only
        photo(key, n).write_bytes(P._open(re.sub(r"/\d+px-", f"/{w}px-", x["url"]), 60))
        print("photo", n, w, flush=True)
        time.sleep(6)


def generate(key: str, seed: int = 11):
    """Make the missing pictures; stops when the free daily quota is used up. The proxy adds the token."""
    import shutil
    from gradio_client import Client
    d = load(key)
    todo = [s for s in d["scenes"] if s["image"] in missing(key)]
    client = Client(IMAGE_SPACE, verbose=False) if todo else None
    for s in todo:
        try:
            res, _ = client.predict(d["style"] + " " + s["prompt"], seed, False, "9:16", 1.0, 8, api_name="/generate_image")
        except Exception as e:               # quota or a busy Space: keep what we have, run again later
            print(f"stopped at {s['image']}: {str(e)[:200]}")
            return
        pic(key, s["image"]).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(res["path"] if isinstance(res, dict) else res, pic(key, s["image"]))
        print("picture", s["image"], flush=True)


def cut(key: str):
    """Write <image>_fg.png (cut-out) and <image>_bg.png (animal painted away) next to each picture."""
    from rembg import new_session, remove
    ses = new_session("isnet-general-use")
    for s in load(key)["scenes"]:
        if {"photo", "duo", "shots"} & set(s):
            continue
        p = pic(key, s.get("src", s["image"]))        # `src`: another shot (crop) of an earlier picture
        fg, bg = pic(key, s["image"] + "_fg"), pic(key, s["image"] + "_bg")
        if not p.exists() or (bg.exists() and bg.stat().st_mtime > p.stat().st_mtime):
            continue
        im = Image.open(p).convert("RGB")
        x0, y0, x1, y1 = s.get("crop", [0, 0, 1, 1])
        im = im.crop((int(x0 * im.width), int(y0 * im.height), int(x1 * im.width), int(y1 * im.height)))
        im = im.resize((W, H), Image.LANCZOS)
        if s.get("layer") == "flat":                  # one camera move over the whole picture, no cut-out
            im.save(bg)
            Image.new("RGBA", (W, H)).save(fg)
            print("flat", s["image"], flush=True)
            continue
        a = remove(im, session=ses)
        a.save(fg)
        mask = (np.array(a)[..., 3] > 20).astype(np.uint8) * 255
        small = cv2.resize(np.array(im), (W // 4, H // 4), interpolation=cv2.INTER_AREA)
        m = cv2.dilate(cv2.resize(mask, (W // 4, H // 4)), np.ones((9, 9), np.uint8))
        fill = cv2.resize(cv2.inpaint(small, m, 5, cv2.INPAINT_TELEA), (W, H), interpolation=cv2.INTER_CUBIC)
        soft = cv2.GaussianBlur(cv2.dilate(mask, np.ones((25, 25), np.uint8)), (0, 0), 6)[..., None] / 255.0
        if s.get("layer") == "empty":                 # the animal has left the picture
            Image.new("RGBA", (W, H)).save(fg)
        Image.fromarray((np.array(im) * (1 - soft) + fill * soft).astype(np.uint8)).save(bg)
        print("cut", s["image"], flush=True)


@lru_cache(maxsize=4)
def layers(key: str, image: str):
    p = pic(key, image + "_bg")
    if not p.exists():                       # placeholder so the timing can be judged before every picture is there
        bg = np.full((H, W, 3), (38, 40, 56), np.float32)
        return bg, np.zeros((H, W, 4), np.float32), (W / 2, H / 2, H / 2)
    bg = np.array(Image.open(p).convert("RGB")).astype(np.float32)
    fg = np.array(Image.open(pic(key, image + "_fg"))).astype(np.float32)
    fg[..., :3] *= fg[..., 3:] / 255.0       # premultiplied: no halo when warped
    ys, xs = np.where(fg[..., 3] > 128)
    return bg, fg, ((xs.min() + xs.max()) / 2, (ys.min() + ys.max()) / 2, float(ys.max())) if len(xs) else (0, 0, 0)


def affine(cx, cy, scale=1.0, sy=None, angle=0.0, dx=0.0, dy=0.0) -> np.ndarray:
    """Scale/rotate about (cx, cy), then move by (dx, dy)."""
    r = np.deg2rad(angle)
    a = np.array([[np.cos(r), -np.sin(r)], [np.sin(r), np.cos(r)]]) @ np.diag([scale, sy or scale])
    return np.c_[a, np.array([cx + dx, cy + dy]) - a @ np.array([cx, cy])]


def flap(fg: np.ndarray, t: float, wing) -> np.ndarray:
    """Beat the raised wings: squash everything above the shoulder line, right of the neck."""
    x0, yb, depth = wing[0] * W, wing[1] * H, wing[2]
    s = 1 - depth * (0.5 - 0.5 * np.cos(2 * np.pi * 1.9 * t))
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    k = np.clip((xx - x0) / 90, 0, 1)
    k = k * k * (3 - 2 * k)
    sc = 1 - (1 - s) * k
    src_y = np.where(yy < yb, yb - (yb - yy) / sc, yy).astype(np.float32)
    return cv2.remap(fg, xx, src_y, cv2.INTER_LINEAR, borderValue=(0, 0, 0, 0))


# ----------------------------------------------------------------------------- effects
def particles(img: np.ndarray, kind: str, t: float):
    rnd = np.random.default_rng(5)
    over = np.zeros((H, W), np.float32)
    if kind == "rain":
        for x, y, v in zip(rnd.uniform(-100, W + 300, 170), rnd.uniform(0, H, 170), rnd.uniform(1700, 2600, 170)):
            yy = (y + v * t) % (H + 200) - 100
            xx = x - 0.22 * yy
            cv2.line(over, (int(xx), int(yy)), (int(xx - 14), int(yy + 64)), 0.38, 2, cv2.LINE_AA)
    elif kind == "snow":
        for x, y, v, r in zip(rnd.uniform(0, W, 110), rnd.uniform(0, H, 110), rnd.uniform(90, 260, 110),
                              rnd.uniform(3, 9, 110)):
            c = (int(x + 40 * np.sin(t * 1.1 + y)), int((y + v * t) % H))
            cv2.circle(over, c, int(r), 0.85, -1, cv2.LINE_AA)
        over = cv2.GaussianBlur(over, (0, 0), 1.6)
    elif kind == "stars":
        for x, y, f, r in zip(rnd.uniform(0, W, 90), rnd.uniform(0, H * 0.5, 90), rnd.uniform(1, 4, 90),
                              rnd.uniform(1, 3.4, 90)):
            cv2.circle(over, (int(x), int(y)), int(np.ceil(r)), float(0.5 + 0.5 * np.sin(f * t + x)), -1, cv2.LINE_AA)
        over = np.maximum(over, 0) + cv2.GaussianBlur(over, (0, 0), 4)
    elif kind == "motes":
        for x, y, v, r in zip(rnd.uniform(0, W, 45), rnd.uniform(0, H, 45), rnd.uniform(15, 50, 45),
                              rnd.uniform(3, 8, 45)):
            c = (int(x + 30 * np.sin(t * 0.7 + y)), int((y - v * t) % H))
            cv2.circle(over, c, int(r), float(0.35 + 0.3 * np.sin(t * 1.5 + x)), -1, cv2.LINE_AA)
        over = cv2.GaussianBlur(over, (0, 0), 3)
    colour = np.array((255, 236, 190) if kind == "motes" else (235, 242, 255), np.float32)
    o = np.clip(over, 0, 1)[..., None]
    return img * (1 - o) + colour * o


@lru_cache(maxsize=4)
def photo_pixels(key: str, name: str) -> np.ndarray:
    return np.array(Image.open(photo(key, name)).convert("RGB"))


def cam_box(cam, p: float, w: int, h: int, ratio: float = W / H) -> tuple[float, float, float]:
    """Centre x, centre y and height (pixels) of the camera box, eased, kept inside the photo."""
    p = p * p * (3 - 2 * p)
    x, y, k = (a + (b - a) * p for a, b in zip(*cam))
    bh = min(k * h, h, w / ratio)
    bw = bh * ratio
    return min(max(x * w, bw / 2), w - bw / 2), min(max(y * h, bh / 2), h - bh / 2), bh


DUO = ((0, 900), (1150, 770))                 # y and height of the two pictures; the strip between holds caption and label


# ----------------------------------------------------------------------------- moving footage (clips.json, see pixabay.py)
CLIPS = HERE / "assets" / "clips"
SHOT_MAX = 7.0                      # seconds of footage unpacked per shot
FULL = [[0.5, 0.5, 1], [0.5, 0.5, 1]]


def all_shots(d: dict) -> list[dict]:
    return [q for s in d["scenes"] for q in s.get("shots", []) + [p for p in s.get("duo", []) if "clip" in p]]


def shot_dir(q: dict) -> Path:
    return CLIPS / "frames" / f"{q['clip']}_{q['at']}"


def fetch_clips(d: dict):
    """Download the clips a video uses (slowly: Pixabay answers 429 to bursts) and unpack the used seconds."""
    import time
    import requests
    cat = json.loads((HERE / "clips.json").read_text()) if all_shots(d) else {}
    CLIPS.mkdir(parents=True, exist_ok=True)
    for q in all_shots(d):
        p = CLIPS / f"{q['clip']}.mp4"
        if not p.exists():
            r = requests.get(cat[q["clip"]]["url"], headers={"User-Agent": "animal-video-montage/1.0"}, timeout=90)
            r.raise_for_status()
            p.write_bytes(r.content)
            time.sleep(2)
        if not shot_dir(q).exists():
            shot_dir(q).mkdir(parents=True)
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", str(q["at"]), "-t", str(SHOT_MAX), "-i", str(p),
                            "-vf", f"fps={FPS}", "-q:v", "3", str(shot_dir(q) / "%04d.jpg")], check=True)


@lru_cache(maxsize=64)
def shot_len(folder: Path) -> int:
    return len(list(folder.glob("*.jpg")))


def clip_view(q: dict, t: float, dur: float, H: int = H, checked: float | None = None) -> np.ndarray:
    """`checked`: seconds of this shot that were looked at (heads in view); a longer scene plays them a little slower."""
    have = min(shot_len(shot_dir(q)) / FPS, checked or SHOT_MAX)
    n = min(int(t * min(1, have / dur) * FPS) + 1, shot_len(shot_dir(q)))
    im = cv2.imread(str(shot_dir(q) / f"{n:04d}.jpg"))[..., ::-1]
    return framed(im, q.get("cam", FULL), min(t / dur, 1), H)


def shots_view(s: dict, t: float, dur: float) -> np.ndarray:
    """The shots of a scene share its time equally, with hard cuts."""
    each = dur / len(s["shots"])
    i = min(int(t / each), len(s["shots"]) - 1)
    return clip_view(s["shots"][i], t - i * each, each, checked=s["checked"] / len(s["shots"]) if "checked" in s else None)


def duo_view(key: str, s: dict, t: float, dur: float) -> np.ndarray:
    img = np.full((H, W, 3), 14, np.float32)
    for part, (y, h) in zip(s["duo"], DUO):
        img[y:y + h] = clip_view(part, t, dur, h, s.get("checked")) if "clip" in part else photo_view(key, part, t, dur, h)
    return img


def framed(im: np.ndarray, cam, p: float, H: int = H) -> np.ndarray:
    """The part of a photo or video frame inside the moving camera box, scaled to W x H."""
    x, y, bh = cam_box(cam, p, im.shape[1], im.shape[0], W / H)
    z = H / bh
    m = np.array([[z, 0, W / 2 - z * x], [0, z, H / 2 - z * y]])
    return cv2.warpAffine(im, m, (W, H), flags=cv2.INTER_CUBIC if z > 1 else cv2.INTER_AREA,
                          borderMode=cv2.BORDER_REFLECT).astype(np.float32)


def photo_view(key: str, s: dict, t: float, dur: float, H: int = H) -> np.ndarray:
    img = framed(photo_pixels(key, s["photo"]), s["cam"], min(t / dur, 1), H)
    if s.get("grade") == "night":
        grey = img.mean(axis=2, keepdims=True)
        img = (0.45 * img + 0.55 * grey) * np.array((0.44, 0.58, 0.80), np.float32)
    elif s.get("grade") == "dawn":
        img = img * np.array((0.86, 0.72, 0.66), np.float32)
    return img


FLASHES = (0.5, 0.72, 3.1)      # lightning, seconds into a storm scene


def scene_image(key: str, s: dict, t: float, dur: float) -> np.ndarray:
    """RGB float image of scene s at t seconds."""
    if "duo" in s:
        return duo_view(key, s, t, dur)
    if "shots" in s:
        return add_fx(shots_view(s, t, dur), s.get("fx", []), t)
    if "photo" in s:
        return add_fx(photo_view(key, s, t, dur), s.get("fx", []), t)
    bg, fg, (cx, cy, foot) = layers(key, s["image"])
    p = t / dur
    fx, move = s.get("fx", []), s.get("move", "stand")
    z = 1.05 + 0.09 * (p if s.get("push", 1) > 0 else 1 - p)
    pan = 24 * (p - 0.5) * s.get("push", 1)
    img = cv2.warpAffine(bg, affine(W / 2, H / 2, z, dx=pan), (W, H), flags=cv2.INTER_LINEAR,
                         borderMode=cv2.BORDER_REFLECT)
    if "stars" in fx:                      # stars belong behind the animal
        img = particles(img, "stars", t)
    if fg.any():
        cam = np.vstack([affine(W / 2, H / 2, z * (1 + 0.03 * p), dx=1.6 * pan), [0, 0, 1]])
        if move == "stand":                  # feet stay put, the chest breathes, a small nod
            own = affine(cx, foot, 1.0, sy=1 + 0.010 * np.sin(2 * np.pi * 0.55 * t), angle=0.7 * np.sin(1.1 * t))
        elif move == "peck":
            own = affine(cx, foot, 1.0, angle=-2.2 * max(0.0, np.sin(2 * np.pi * 0.9 * t)))
        elif move == "creep":                # slow sneaking towards the camera's left, low and wavy
            own = affine(cx, foot, 1 + 0.05 * p + 0.008 * np.sin(2 * np.pi * 0.8 * t), angle=0.8 * np.sin(2.1 * t),
                         dx=40 - 80 * p, dy=5 * np.sin(2 * np.pi * 0.8 * t))
        else:                                # fly
            if "wing" in s:
                fg = flap(fg, t, s["wing"])
            amp = s.get("amp", 26)
            own = affine(cx, cy, 1.0, angle=2.4 * np.sin(1.7 * t), dx=0.7 * amp * np.sin(0.9 * t),
                         dy=amp * np.sin(2 * np.pi * 0.42 * t) + s.get("lift", 0) * H)
        m = (cam @ np.vstack([own, [0, 0, 1]]))[:2]
        f = cv2.warpAffine(fg, m, (W, H), flags=cv2.INTER_LINEAR, borderValue=(0, 0, 0, 0))
        if "glow" in s:                      # a warm light pulsing inside the belly
            gx, gy, r = s["glow"][0] * W, s["glow"][1] * H, s["glow"][2] * W
            gx, gy = m @ np.array([gx, gy, 1])
            yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
            g = np.exp(-((xx - gx) ** 2 + (yy - gy) ** 2) / (2 * r * r)) * (0.72 + 0.2 * np.sin(2.4 * t))
            g = np.clip(g, 0, 1)[..., None]     # blend, not add: white feathers would clip and hide it
            f[..., :3] = f[..., :3] * (1 - g) + g * np.array((255, 176, 62), np.float32) * (f[..., 3:] / 255)
        img = img * (1 - f[..., 3:] / 255) + f[..., :3]
    return add_fx(img, [k for k in fx if k != "stars"], t)


def add_fx(img: np.ndarray, fx: list[str], t: float) -> np.ndarray:
    for k in fx:
        if k == "night":                     # day footage graded to dusk, darker as the scene goes on
            d = min(1.0, t / 5)
            img = img * (1 - d + d * np.array((0.26, 0.36, 0.58), np.float32))
        elif k == "lightning":
            b = sum(np.exp(-(t - f0) / 0.12) for f0 in FLASHES if t >= f0)
            img = img + 110 * min(b, 1.0)
        else:
            img = particles(img, k, t)
    return np.clip(img, 0, 255)


# ----------------------------------------------------------------------------- the video
@dataclass
class Seg:
    scene: dict
    line: voice.Line
    start: float
    dur: float


class Story:
    def __init__(self, key: str, speech: bool = True):
        self.key, self.d = key, load(key)
        lines = [voice.Line(s["image"], s["say"]) for s in self.d["scenes"]]
        voice.synthesize(lines, voice=self.d.get("voice", voice.VOICE), speed=self.d.get("speed", 0.95))
        need = [LEAD + ln.duration + s.get("hold", TAIL) for s, ln in zip(self.d["scenes"], lines)]
        need[-1] += self.d.get("outro", OUTRO)
        extra = max(0.0, self.d.get("min_len", MIN_LEN) - sum(need)) / len(need)
        self.segs, t = [], 0.0
        for s, ln, n in zip(self.d["scenes"], lines, need):
            self.segs.append(Seg(s, ln, t, n + extra))
            t += n + extra
        self.total = t

    def frame(self, n: int) -> np.ndarray:
        t = n / FPS
        i = max(k for k, g in enumerate(self.segs) if t >= g.start)
        g = self.segs[i]
        u = t - g.start
        img = scene_image(self.key, g.scene, u, g.dur + FADE)
        if i and u < FADE:
            q = self.segs[i - 1]
            a = u / FADE
            img = img * a + scene_image(self.key, q.scene, q.dur + u, q.dur + FADE) * (1 - a)
        shade = np.ones((H, 1, 1), np.float32)
        shade[1300:, 0, 0] = np.linspace(1, 0.55, H - 1300)
        canvas = Image.fromarray((img * shade).astype(np.uint8)).convert("RGBA")
        self.texts(canvas, i, u)
        return np.array(canvas.convert("RGB"))

    def texts(self, canvas, i, u):
        g = self.segs[i]
        if "beat" in g.scene:                # one big number that beats along; nothing else to read
            now, phase = pulse(g.scene["beat"], u / g.dur, g.dur)
            y = g.scene.get("beat_y", 1330)
            kick = 0.07 * np.exp(-5 * (phase % 1)) if now < 300 else 0.03 * np.sin(2 * np.pi * phase)
            M.paste(canvas, M.text(f"{round(now):,}", 230, stroke=8), W / 2, y, scale=1 + kick)
            M.paste(canvas, M.text("BEATS PER MINUTE", 54, M.GOLD, stroke=5), W / 2, y + 165)
        for words, a, b in voice.chunks(g.line.words, 4) if self.d.get("captions", True) else []:
            if a <= u - LEAD < b + 0.12:
                M.paste(canvas, M.text_fit(words, 84, 960, stroke=6), W / 2, 958 if "duo" in g.scene else 1500,
                        scale=0.9 + 0.1 * M.clamp((u - LEAD - a) / 0.12))
                break
        for part, y in zip(g.scene.get("duo", []), (790, 1084)):       # name (and a number): never on the head of the lower animal
            lab = M.text(part["label"], 64, M.GOLD, shadow=False)
            val = M.text(part["value"], 64, shadow=False) if "value" in part else None
            w = lab.width + (val.width + 40 if val else 0)
            M.paste(canvas, M.rounded(w + 70, 112, 56, (12, 12, 18, 215)), W / 2, y, alpha=M.clamp(u / 0.3))
            M.paste(canvas, lab, W / 2 - w / 2 + lab.width / 2, y, alpha=M.clamp(u / 0.3))
            if val:
                M.paste(canvas, val, W / 2 + w / 2 - val.width / 2, y, scale=M.pop(u - 0.4))
        if "tag" in g.scene:                 # small label: place, day...
            t0, t1 = g.scene.get("count", [None, None])
            label = g.scene["tag"]
            if t0 is not None:
                label = label.format(int(round(M.lerp(t0, t1, M.clamp(u / (g.dur * 0.85))))))
            tag = M.text(label, 50, M.GOLD, shadow=False)
            box = M.rounded(tag.width + 60, 92, 46, (12, 12, 18, 190))
            y = 1622 if "shots" in g.scene else 250        # footage: under the caption, so it never covers a head
            M.paste(canvas, box, W / 2, y, alpha=M.clamp(u / 0.3))
            M.paste(canvas, tag, W / 2, y, alpha=M.clamp(u / 0.3))
        if "note" in g.scene:                # small print, e.g. that the photo shows another animal
            M.paste(canvas, M.text(g.scene["note"], 34, shadow=True), W / 2, 335, alpha=M.clamp(u / 0.3))

    # ------------------------------------------------------------------ sound
    def audio(self) -> np.ndarray:
        ev = []
        for g in self.segs:
            ev.append((g.start + LEAD, g.line.audio, 1.0))
            if "beat" in g.scene:
                hb = heart(g.scene["beat"], g.dur)   # softer while he speaks
                ts = np.arange(len(hb)) / voice.SR
                ev.append((g.start, hb * np.interp(ts, [LEAD + g.line.duration, LEAD + g.line.duration + 0.5], [0.5, 1.0]), 1.0))
            fx = g.scene.get("fx", [])
            if "rain" in fx or g.scene.get("move") == "fly":
                ev.append((g.start, wind(g.dur + FADE, 0.5 if "rain" in fx else 0.12), 0.3))
            if "lightning" in fx:
                ev += [(g.start + f0, M.sfx_boom(1.6), 0.4) for f0 in FLASHES[1:]]
        if self.d.get("music") is False:     # the heartbeat is the music
            return voice.mix(self.total, ev)
        name = f"{self.d.get('format', 'story')}_{self.key}"
        return music.under(voice.mix(self.total, ev), music.pick(self.d.get("chords", "hope"), name))


HEART = 0.075           # loudness (RMS) of the heartbeats at full strength; the voice is about 0.09


def pulse(beat, p: float, dur: float) -> tuple[float, float]:
    """Heart rate now and beats so far, at fraction p of a scene. `beat`: a rate, or [from, to] (glides in the middle of the scene)."""
    a, b = beat if isinstance(beat, list) else (beat, beat)
    x = np.linspace(0, 1, 400)
    k = np.clip((x - 0.25) / 0.5, 0, 1)
    rate = a * (b / a) ** (k * k * (3 - 2 * k))       # geometric: 1260 -> 50 sounds even
    done = np.concatenate([[0], np.cumsum((rate[1:] + rate[:-1]) / 2 * np.diff(x))]) * dur / 60
    return float(np.interp(p, x, rate)), float(np.interp(p, x, done))


def heart(beat, dur: float) -> np.ndarray:
    """Heartbeats: "lub-dub" when slow, a single short thump when fast (at 1,260 a minute they are 48 ms apart)."""
    out = np.zeros(int((dur + 0.5) * voice.SR), np.float32)
    p = np.linspace(0, 1, 4000)
    at = np.array([pulse(beat, x, dur)[1] for x in p])
    for n in range(int(at[-1]) + 1):
        x = float(np.interp(n, at, p))
        now = pulse(beat, x, dur)[0]
        size = min(0.22, 60 / now * 0.9)
        for lag, f, g in ((0, 105, 1.0), (0.28, 135, 0.6)) if now < 230 else ((0, 120, 0.8),):
            t = np.arange(int(size * voice.SR)) / voice.SR
            w = 2 * np.pi * f * t                 # overtones: phone speakers play almost nothing below 200 Hz
            s = np.tanh(1.6 * np.sin(w + 3 * np.exp(-t * 60)) + 1.1 * np.sin(2 * w) + 0.8 * np.sin(3 * w) + 0.5 * np.sin(4 * w))
            i = int((x * dur + lag * min(1, 60 / now)) * voice.SR)
            s = s * np.exp(-t * 4.5 / size) * np.minimum(1, t / 0.003) * g
            out[i:i + len(s)] += s[:max(0, len(out) - i)]
    return out * HEART / float(np.sqrt(np.mean(out ** 2)))


def wind(dur: float, bright: float) -> np.ndarray:
    n = int(dur * voice.SR)
    noise = np.random.default_rng(2).standard_normal(n)
    k = max(3, int(40 * (1 - bright)))
    x = np.convolve(noise, np.ones(k) / k, "same") * np.sqrt(k) / 3
    t = np.arange(n) / voice.SR
    env = np.minimum(1, np.minimum(t / 0.4, (dur - t) / 0.4)) * (0.75 + 0.25 * np.sin(1.3 * t))
    return (x * env * 0.5).astype(np.float32)


# ----------------------------------------------------------------------------- output
_V: Story | None = None


def _frame(n: int) -> bytes:
    cv2.setNumThreads(1)
    return _V.frame(n).tobytes()


def render(v: Story, path: Path, seconds: float | None = None):
    global _V
    seconds = min(v.total, seconds or v.total)
    _V = v                                   # inherited by the forked workers
    wav = path.with_suffix(".wav")
    voice.write_wav(wav, v.audio()[: int(seconds * voice.SR)])
    ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                           "-r", str(FPS), "-i", "-", "-i", str(wav), "-c:v", "libx264", "-crf", "19", "-preset", "fast",
                           "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags",
                           "+faststart", str(path)], stdin=subprocess.PIPE)
    with Pool(4) as pool:
        for b in pool.imap(_frame, range(int(seconds * FPS)), chunksize=4):
            ff.stdin.write(b)
    ff.stdin.close()
    if ff.wait():
        raise RuntimeError("ffmpeg failed")
    wav.unlink()
    path.with_suffix(".txt").write_text(description(v.d, v.key))


def description(d: dict, key: str | None = None) -> str:
    how = "Animated illustrations made with AI (Qwen-Image); script, facts and editing by us. Voice: Qwen3-TTS (AI narrator)."
    if d.get("photos"):
        cred = json.loads(photo(key, "x").with_name("credits.json").read_text()) if key else {}
        same = "" if d.get("format") or all_shots(d) else " (they show other animals of the same species)"
        how = (f"Real photos{same}; script and editing by us. "
               "Voice: Qwen3-TTS (AI narrator).\n\nPhotos (cropped, colours changed):\n"
               + "\n".join(f'- "{x["title"].removeprefix("File:")}" by {x["author"] or "unknown"} ({x["page"]}), {x["license"]}'
                           for x in cred.values()) + "\nThis video is licensed CC BY-SA 4.0.")
    if all_shots(d):
        cat = json.loads((HERE / "clips.json").read_text())
        used = dict.fromkeys(q["clip"] for q in all_shots(d))
        clips = ("Footage from Pixabay (Pixabay Content License):\n"
                 + "\n".join(f"- {cat[k]['user']}: {cat[k]['page']}" for k in used))
        how = f"{how}\n\n{clips}" if d.get("photos") else f"Script and editing by us. Voice: Qwen3-TTS (AI narrator).\n\n{clips}"
    return (f"{d['title']}\n\n{d['summary']}\n\nSources:\n" + "\n".join(f"- {s}" for s in d["sources"])
            + f"\n\n{how}\n\n" + " ".join("#" + h for h in d["hashtags"]) + "\n")


def storyboard(v: Story, path: Path):
    th = (270, 480)
    sheet = Image.new("RGB", (len(v.segs) * (th[0] + 8), th[1]), (20, 20, 24))
    for i, g in enumerate(v.segs):
        n = int((g.start + min(g.dur * 0.6, LEAD + g.line.duration * 0.6)) * FPS)
        sheet.paste(Image.fromarray(v.frame(n)).resize(th), (i * (th[0] + 8), 0))
    sheet.save(path)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("key")
    ap.add_argument("--pictures", action="store_true", help="generate the missing pictures")
    ap.add_argument("--cut", action="store_true")
    ap.add_argument("--preview", type=float, help="render only the first N seconds")
    ap.add_argument("--storyboard", action="store_true")
    a = ap.parse_args(argv)
    OUT.mkdir(parents=True, exist_ok=True)
    fetch_photos(a.key)
    fetch_clips(load(a.key))
    if a.pictures:
        generate(a.key)
        return
    cut(a.key)
    if a.cut:
        return
    v = Story(a.key)
    if a.storyboard:
        p = OUT / f"story_{a.key}_storyboard.png"
        storyboard(v, p)
        print(p, f"{v.total:.1f} s")
        return
    if a.preview:
        render(v, OUT / "hold" / f"story_{a.key}_preview.mp4", a.preview)
        return
    if missing(a.key):
        raise SystemExit(f"pictures still missing: {', '.join(missing(a.key))} (use --storyboard until they are there)")
    p = OUT / f"{v.d.get('format', 'story')}_{a.key}.mp4"        # "diff": what is the difference between A and B?
    render(v, p)
    print(p, f"{v.total:.1f} s")


if __name__ == "__main__":
    main()
