#!/usr/bin/env python3
"""A fight that viewers asked to see again, in another arena: their comments, real footage of what changes, then the fight.

    python3 rematch.py --storyboard   # stills: out/videos/elephant_hippo_rematch_photo_storyboard.png
    python3 rematch.py                # mp4 + description

Everything that is said and shown stands in rematch.json. The winner still comes from matchup.duel() in the new arena.
"""
from __future__ import annotations

import json
import sys
from types import SimpleNamespace

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

import matchup
import montage as M
import music
import photos
import story
import voice

W, H, FPS = M.W, M.H, M.FPS
FIGHT = 7.6                                       # seconds
DIVE = (1.9, 3.7)                                 # the hippo looks for water: shown in the battle box, no hit


def load() -> dict:
    return json.loads((M.HERE / "rematch.json").read_text())


def name(d: dict) -> str:
    return f"{d['a']}_{d['b']}_rematch_photo"


def script(d: dict) -> list[voice.Line]:
    L = voice.Line
    return [L("hook", d["hook"]), *(L(f"film{i}", s["say"]) for i, s in enumerate(d["film"])),
            L("fight", d["fight"]), L("result", d["result"]), L("cta", d["cta"])]


class Rematch(M.Video):
    def __init__(self, d: dict, lines=None):
        self.d = d
        story.fetch_clips({"scenes": d["film"]})
        super().__init__(d["a"], d["b"], lines or script(d), match=SimpleNamespace(arena=d["arena"], stage=-1, number=0), matches=[None])
        self.segs, self.voice_at, self.total = self._timeline()
        self.hits = self._fight_plan()

    def _timeline(self):
        segs, at, t = [], {}, 0
        for ln in self.lines:
            lead, tail = {"hook": (0.1, 0.35), "fight": (0.0, 0), "result": (0.45, 0.7), "cta": (0.15, 1.3)}.get(ln.key, (0.08, 0.3))
            n = round((FIGHT if ln.key == "fight" else lead + ln.duration + tail) * FPS)
            at[ln.key] = t + round(lead * FPS)
            film = ln.key.startswith("film")
            segs.append(M.Seg("film" if film else ln.key, t, t + n,
                              {"scene": self.d["film"][int(ln.key[4:])], "line": ln} if film else {"line": ln}))
            t += n
        return segs, at, t

    def _fight_plan(self):
        """Another course than the usual fights: the hippo opens, looks for water in vain, and then the elephant ends it."""
        s = next((x for x in self.segs if x.kind == "fight"))
        w, l = self.winner, ("b" if self.winner == "a" else "a")
        return [(s.start + int(t * FPS), att, dmg) for att, t, dmg in ((l, 1.1, 42), (w, 4.3, 55), (w, 5.7, 45))]

    def backdrop(self, side, i, zoom=1.0):
        """The stage is always the savanna: real footage, blurred."""
        if not hasattr(self, "_stage"):
            im = story.clip_view({"clip": "126210", "at": 0, "cam": [[0.8, 0.5, 1], [0.8, 0.5, 1]]}, 0, 5).clip(0, 255)
            im = cv2.GaussianBlur(im, (0, 0), 7) * 0.72
            self._stage = Image.fromarray(im.astype(np.uint8)).convert("RGBA")
        return M.cover(self._stage, W, H, zoom) if zoom > 1.001 else self._stage

    # ---- segments
    def draw_hook(self, canvas, s, f):
        """Both faces, and on them what viewers wrote under the final (their words, without names)."""
        t, hh = s.t(f), H // 2
        self.split(canvas, f, 0, 0, 1.0, 1.1, s.p(f), off=((1 - M.ease_out(t / 0.3)) * -W, (1 - M.ease_out(t / 0.3)) * W))
        words = s.data["line"].words
        when = {w.lower().strip(".,!"): a + 0.1 for w, a, _ in words}
        t1, t2 = when.get("happy", 3.0) - 1.0, when.get("rematch", s.end / FPS - 0.7)
        if t < t1:
            M.paste(canvas, M.text("LAST TIME", 92, M.WHITE, italic=True), W / 2, hh - 75, M.pop(t - 0.1))
            M.paste(canvas, M.text("HIPPO WON", 120, M.GOLD, italic=True), W / 2, hh + 45, M.pop(t - 0.3))
            return
        canvas.alpha_composite(Image.new("RGBA", (W, 330), (10, 10, 12, 235)), (0, hh - 165))
        if t >= t2:
            M.paste(canvas, M.text_fit("REMATCH!", 210, 960, M.RED, italic=True), W / 2, hh, M.pop(t - t2, 0.25), angle=-3)
            return
        font = ImageFont.truetype(M.FONT, 76)
        for i, (c, x, y) in enumerate(zip(self.d["comments"], (330, 720), (hh - 45, hh + 45))):      # speech bubbles in the band, never on a head
            w = int(font.getlength(c)) + 90
            b = M.rounded(w, 140, 60, (250, 250, 250, 255))
            ImageDraw.Draw(b).text((w / 2, 70), c, font=font, fill=(25, 25, 30, 255), anchor="mm")
            M.paste(canvas, b, x, y, M.pop(t - t1 - 0.45 * i))

    def draw_film(self, canvas, s, f):
        t, dur, sc = s.t(f), (s.end - s.start) / FPS, s.data["scene"]
        canvas.paste(Image.fromarray(story.shots_view(sc, t, dur).clip(0, 255).astype(np.uint8)).convert("RGBA"))
        t0 = self.voice_at[s.data["line"].key] / FPS - s.start / FPS
        for words, a, b in voice.chunks(s.data["line"].words, 4):
            if a <= t - t0 < b + 0.12:
                M.paste(canvas, M.text_fit(words, 84, 960, stroke=6), W / 2, 1500, 0.9 + 0.1 * M.clamp((t - t0 - a) / 0.12))
                break
        tag = M.text(sc["tag"], 50, M.GOLD, shadow=False)
        M.paste(canvas, M.rounded(tag.width + 60, 92, 46, (12, 12, 18, 190)), W / 2, 1622, alpha=M.clamp(t / 0.3))
        M.paste(canvas, tag, W / 2, 1622, alpha=M.clamp(t / 0.3))

    def battle_box(self, canvas, msg):
        if not getattr(self, "_diving", False):
            super().battle_box(canvas, msg)

    def draw_fight(self, canvas, s, f):
        t = s.t(f)
        self._diving = DIVE[0] <= t < DIVE[1]
        super().draw_fight(canvas, s, f)
        if self._diving:
            loser = self.ani("b" if self.winner == "a" else "a")["name"].upper()
            self._diving = False
            self.battle_box(canvas, f"{loser} LOOKS FOR WATER..." if t < DIVE[0] + 0.8 else "THERE IS NO WATER!")

    def draw_result(self, canvas, s, f):
        t, name_ = s.t(f), self.ani(self.winner)["name"].upper()
        canvas.alpha_composite(self.backdrop(self.winner, 1, M.lerp(1.0, 1.08, s.p(f))))
        M.paste(canvas, M.rays(), W / 2, H * 0.58, 1, alpha=0.45 * M.ease_out(t / 0.4), angle=t * 12)
        cut = self.cut_facing(self.winner, M.ACTION.get(self.sp(self.winner), 2), 1)
        M.paste(canvas, cut, W / 2, H * 0.58, 1000 / cut.width * M.lerp(0.95, 1.05, s.p(f)) * M.pop(t, 0.35))
        M.paste(canvas, M.text_fit(name_, 190, 920, M.GOLD, italic=True), W / 2, 330, M.pop(t - 0.1, 0.3), angle=-3)
        M.paste(canvas, M.text_fit("WINS THE REMATCH!", 150, 980, italic=True), W / 2, 500, M.pop(t - 0.3, 0.3), angle=-3)
        if t > 0.6:
            self.text_box(canvas, self.d["result"].split("! ", 1)[1], H - 520, M.clamp((t - 0.6) / 0.3))

    def draw_cta(self, canvas, s, f):
        """One win each: the score between both faces."""
        t, hh = s.t(f), H // 2
        self.split(canvas, f, 0, 0, 1.0, 1.06, s.p(f))
        canvas.alpha_composite(Image.new("RGBA", (W, 400), (10, 10, 12, 235)), (0, hh - 200))
        M.paste(canvas, M.text("1 : 1", 230, M.GOLD, italic=True), W / 2, hh - 50, M.pop(t, 0.3))
        M.paste(canvas, M.text_fit("WHO IS THE REAL CHAMPION?", 74, 980), W / 2, hh + 125, M.pop(t - 0.9))

    def caption_chunks(self):
        return []

    def flash_at(self, f):
        return 0.0 if self.seg_at(f).kind in ("film", "hook") else super().flash_at(f)

    def audio(self):
        pick, music.pick = music.pick, lambda *_: pick("fight", name(self.d))      # the piece of this video, not of a cup match
        try:
            return super().audio()
        finally:
            music.pick = pick


def description(d: dict) -> str:
    cat = json.loads((M.HERE / "clips.json").read_text())
    used = dict.fromkeys(q["clip"] for s in d["film"] for q in s["shots"])
    a, b = d["a"], d["b"]
    return (f"{d['title']}\n\nLast time, the hippo won at the river, and you did not agree. This time they fight on the savanna. "
            "Who is the real champion?\n\nA hypothetical fight; the sizes, speeds and facts are real.\n\nSources:\n"
            + "\n".join(f"- {s}" for s in d["sources"]) + "\n\nScript and editing by us. Voice: Qwen3-TTS (AI narrator).\n\n"
            "Footage from Pixabay (Pixabay Content License):\n" + "\n".join(f"- {cat[k]['user']}: {cat[k]['page']}" for k in used)
            + "\n\nPhotos (Wikimedia Commons; cropped, cut out and colour-graded):\n" + "\n".join(photos.credits([a, b]))
            + f"\nThis video is licensed CC BY-SA 4.0.\n\n#{a} #{b} #rematch #whowins #animals #wildlife #shorts\n")


def storyboard(v: Rematch, path):
    at = []
    for s in v.segs:
        n = s.end - s.start
        if s.kind == "fight":
            at += [s.start + int(x * FPS) for x in (0.4, 1.2, 2.3, 3.2, 4.4, 5.75, 7)]
        else:
            k = 2 * len(s.data["scene"]["shots"]) if s.kind == "film" else 3
            at += [s.start + int(n * (i + 0.5 + (0.3 if i == k - 1 else 0)) / k) for i in range(k)]
    th = [v.frame(f).resize((216, 384), Image.LANCZOS) for f in at]
    cols = 10
    sheet = Image.new("RGB", (cols * 222, -(-len(th) // cols) * 390), (20, 20, 20))
    for i, im in enumerate(th):
        sheet.paste(im, (i % cols * 222, i // cols * 390))
    sheet.save(path)


def main():
    d = load()
    res = matchup.duel(matchup.find(matchup.load_animals(), d["a"]), matchup.find(matchup.load_animals(), d["b"]), d["arena"])
    print(res["winner"], res["number"], res["reason"])
    v, out = Rematch(d, voice.synthesize(script(d))), M.OUT / name(d)
    print(f"{v.total / FPS:.1f} s")
    if "--storyboard" in sys.argv:
        return storyboard(v, f"{out}_storyboard.png")
    M.render(v, out.with_suffix(".mp4"), out.with_suffix(".wav"))
    out.with_suffix(".wav").unlink()
    out.with_suffix(".txt").write_text(description(d))


if __name__ == "__main__":
    main()
