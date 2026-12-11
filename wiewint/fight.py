"""Who wins? Realistic fight clip: real animal models in a meadow, English on-screen text.

    python fight.py lion tiger --storyboard   # key frames only, for approval
    python fight.py lion tiger --fast         # quick preview clip (half res, 1 sample)
    python fight.py lion tiger                # test clip (full res)

Structure: hook (0-2 s) -> stats -> stylized fight (no blood: shakes, flashes, K.O.) ->
result with reason -> "Disagree? Tell us in the comments!"
"""
from __future__ import annotations

import argparse
import math
import random
import shutil
import subprocess
import sys
import time
from pathlib import Path

import bpy
from mathutils import Vector

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import assets  # noqa: E402
import environment  # noqa: E402
import matchup  # noqa: E402
import models  # noqa: E402

FONT = "/usr/share/fonts/opentype/inter/Inter-Black.otf"
FPS, WIDTH, HEIGHT = 30, 1080, 1920
R = math.radians


STATS_ROWS = [  # (field, label, format)
    ("weight_kg", "WEIGHT", lambda v: f"{v:,.0f} kg"),
    ("speed_kmh", "TOP SPEED", lambda v: f"{v:g} km/h"),
    ("bite_N", "BITE FORCE", lambda v: f"{v:,.0f} N"),
    ("weapons", "WEAPONS", lambda v: f"{v}/10"),
    ("armor", "ARMOR", lambda v: f"{v}/10"),
]
IMPACT_WORDS = ("BAM!", "POW!", "K.O.!")


def sec(frames_or_s: float) -> int:
    return int(math.ceil(frames_or_s * FPS))


class Timeline:
    """All key frames of a video. With voice lines the timing follows the spoken words."""

    def __init__(self, lines=None):
        d = {ln.key: ln.duration for ln in (lines or [])}
        self.lines = lines or []
        self.line_at = {}
        self.line_at["hook"] = 4
        self.stats = max(60, 4 + sec(d.get("hook", 0)) + 6)
        t = self.stats + 6
        self.stat_at = {}
        for f, _, _ in STATS_ROWS:
            self.stat_at[f] = t
            self.line_at[f"stat:{f}"] = t
            t += sec(d[f"stat:{f}"]) + 6 if f"stat:{f}" in d else (16 if not d else 0)
        self.fight = t + 14
        self.line_at["fight"] = self.fight + 2
        self.clashes = (self.fight + 36, self.fight + 70, self.fight + 100)   # the last one is the K.O.
        self.result = self.fight + 145
        self.line_at["result"] = self.result + 12
        self.line_at["cta"] = self.result + 12 + (sec(d["result"]) + 8 if d else 28)
        self.end = self.line_at["cta"] + (sec(d["cta"]) + 45 if d else 75)
        self.storyboard = (40, self.stat_at["armor"] + 20, self.clashes[0], self.clashes[2] + 18,
                           self.end - 10)

    @property
    def seconds(self) -> float:
        return self.end / FPS


# ----------------------------------------------------------------------------- helpers
def hex_rgba(h: str, a: float = 1.0):
    h = h.lstrip("#")
    srgb = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return (*[c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in srgb], a)


def unlit(name: str, color: str, alpha: float = 1.0, strength: float = 1.0):
    """Emission-only material: text and UI keep their exact colour whatever the lighting."""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = hex_rgba(color)
    em.inputs["Strength"].default_value = strength
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    if alpha < 1:
        tr = nt.nodes.new("ShaderNodeBsdfTransparent")
        mix = nt.nodes.new("ShaderNodeMixShader")
        mix.inputs["Fac"].default_value = alpha
        nt.links.new(tr.outputs[0], mix.inputs[1])
        nt.links.new(em.outputs[0], mix.inputs[2])
        nt.links.new(mix.outputs[0], out.inputs["Surface"])
        m.surface_render_method = "BLENDED"
    else:
        nt.links.new(em.outputs[0], out.inputs["Surface"])
    return m


def _fcurves(ob, path):
    act = ob.animation_data.action if ob.animation_data else None
    if act is None:
        return []
    return [fc for layer in act.layers for strip in layer.strips for cb in strip.channelbags
            for fc in cb.fcurves if fc.data_path == path]


def key(ob, path, frame, value, interp="BEZIER"):
    """Insert a key and set its interpolation (applies to the segment after this key).
    Blender 5 ignores the new-key preference when scripting, so set it on the key itself."""
    setattr(ob, path, value)
    ob.keyframe_insert(path, frame=frame)
    for fc in _fcurves(ob, path):
        for kp in fc.keyframe_points:
            if abs(kp.co.x - frame) < 1e-3:
                kp.interpolation = interp
                if interp in ("BACK", "BOUNCE", "ELASTIC", "SINE", "QUAD"):
                    kp.easing = "EASE_OUT" if interp in ("BACK", "BOUNCE", "ELASTIC") else "EASE_IN_OUT"


def show(ob, f_in, f_out=None, pop=True):
    """Pop in at f_in (small overshoot), vanish at f_out. Scale 0 = invisible."""
    target = tuple(ob.scale)
    key(ob, "scale", 0, (0, 0, 0), "CONSTANT")
    key(ob, "scale", f_in, (0, 0, 0), "BACK" if pop else "LINEAR")
    key(ob, "scale", f_in + (8 if pop else 1), target, "CONSTANT")
    if f_out is not None:
        key(ob, "scale", f_out, target, "LINEAR")
        key(ob, "scale", f_out + 6, (0, 0, 0), "CONSTANT")


def wrap(text: str, width: int) -> str:
    lines, cur = [], ""
    for w in text.split():
        if cur and len(cur) + 1 + len(w) > width:
            lines.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    return "\n".join(lines + [cur])


def value_text(field: str, animal: dict) -> str:
    v = animal[field]
    if v is None:
        return "n/a"
    fmt = dict((f, fm) for f, _, fm in STATS_ROWS)[field]
    return ("~" if field in animal["uncertain"] else "") + fmt(v)


# ----------------------------------------------------------------------------- screen-space UI
class Screen:
    """Text and bars in camera space. u: -0.5 (left) .. 0.5 (right), v: -0.5 (bottom) .. 0.5 (top)."""

    def __init__(self, rig, cam, depth: float = 2.0):
        self.rig, self.depth = rig, depth
        self.h = depth * cam.data.sensor_height / cam.data.lens
        self.w = self.h * WIDTH / HEIGHT
        self.font = bpy.data.fonts.load(FONT)
        self.black = unlit("ui_black", "#000000")

    def pos(self, u, v, dz=0.0):
        return (u * self.w, v * self.h, -self.depth + dz)

    def _curve(self, body, size, mat, align, offset=0.0):
        cu = bpy.data.curves.new("txt", "FONT")
        cu.body, cu.font, cu.size = body, self.font, size * self.h
        cu.align_x, cu.align_y = align, "CENTER"
        cu.offset = offset * self.h
        cu.space_line = 0.9
        cu.materials.append(mat)
        ob = bpy.data.objects.new("txt_" + body[:10], cu)
        bpy.context.scene.collection.objects.link(ob)
        return ob

    def text(self, body, u, v, size, color="#FFFFFF", align="CENTER", rot=0.0):
        """Text with a black outline, parented to the camera rig."""
        holder = bpy.data.objects.new("ui_" + body[:10], None)
        bpy.context.scene.collection.objects.link(holder)
        holder.parent = self.rig
        holder.location = self.pos(u, v)
        holder.rotation_euler.z = rot
        fill = self._curve(body, size, unlit("ui_" + color, color), align)
        edge = self._curve(body, size, self.black, align, offset=size * 0.07)
        for o, dz in ((fill, 0.0), (edge, -0.002)):
            o.parent = holder
            o.location.z = dz
        return holder

    def star(self, u, v, r, color, spikes=12, inner=0.45, dz=0.0):
        """Flat comic starburst facing the camera."""
        pts = [(0.0, 0.0, 0.0)]
        for i in range(spikes * 2):
            a = math.pi * i / spikes
            rr = r * self.h * (1.0 if i % 2 == 0 else inner)
            pts.append((rr * math.cos(a), rr * math.sin(a), 0.0))
        n = len(pts) - 1
        faces = [(0, 1 + i, 1 + (i + 1) % n) for i in range(n)]
        me = bpy.data.meshes.new("star")
        me.from_pydata(pts, [], faces)
        ob = bpy.data.objects.new("star", me)
        ob.data.materials.append(unlit(f"starburst_{color}", color, strength=1.2))
        bpy.context.scene.collection.objects.link(ob)
        ob.parent = self.rig
        ob.location = self.pos(u, v, dz)
        return ob

    def rect(self, u0, v0, u1, v1, color, alpha=1.0, dz=0.0, anchor="left"):
        """Bar from (u0, v0) to (u1, v1); origin at the anchor edge so scaling x grows it."""
        x0, x1 = u0 * self.w, u1 * self.w
        y0, y1 = v0 * self.h, v1 * self.h
        ax = x0 if anchor == "left" else x1 if anchor == "right" else (x0 + x1) / 2
        me = bpy.data.meshes.new("rect")
        me.from_pydata([(x0 - ax, y0, 0), (x1 - ax, y0, 0), (x1 - ax, y1, 0), (x0 - ax, y1, 0)], [], [(0, 1, 2, 3)])
        ob = bpy.data.objects.new("rect", me)
        ob.data.materials.append(unlit(f"rect_{color}_{alpha}", color, alpha))
        bpy.context.scene.collection.objects.link(ob)
        ob.parent = self.rig
        ob.location = (ax, 0, -self.depth + dz)
        return ob


# ----------------------------------------------------------------------------- scene
def setup_render(scale: float, samples: int, end: int):
    s = bpy.context.scene
    s.render.engine = "BLENDER_EEVEE"
    s.render.resolution_x, s.render.resolution_y = WIDTH, HEIGHT
    s.render.resolution_percentage = int(scale * 100)
    s.render.fps = FPS
    s.frame_start, s.frame_end = 0, end - 1
    s.eevee.taa_render_samples = samples
    s.view_settings.view_transform = "Standard"
    s.render.image_settings.file_format = "PNG"


def camera_rig(tl, k: float = 1.0, cx: float = 0.0):
    cam = environment.perspective_camera(loc=(0, 0, 0), target=(0, 1, 0), lens=24)
    rig = bpy.data.objects.new("cam_rig", None)
    bpy.context.scene.collection.objects.link(rig)
    cam.parent = rig
    cam.location, cam.rotation_euler = (0, 0, 0), (0, 0, 0)

    def aim(frame, loc, target, interp="BEZIER"):
        def sc(p):                     # bigger animals: same composition, camera further away
            return Vector((cx + p[0] * k, 0.9 + (p[1] - 0.9) * k, p[2] * k))
        loc, target = sc(loc), sc(target)
        d = Vector(target) - Vector(loc)
        rig.location = loc
        rig.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
        rig.keyframe_insert("location", frame=frame)
        rig.keyframe_insert("rotation_euler", frame=frame)

    bpy.context.preferences.edit.keyframe_new_interpolation_type = "BEZIER"
    aim(0, (0, -9.0, 1.6), (0, 1, 1.35))               # fast push-in for the hook
    aim(min(50, tl.stats - 10), (0, -7.9, 1.5), (0, 1, 1.55))
    aim(tl.fight, (0, -7.6, 1.45), (0, 1, 1.5))
    aim(tl.result, (0, -7.0, 1.35), (0, 1, 1.45))
    aim(tl.end, (0.3, -6.6, 1.3), (0.15, 1, 1.4))
    return rig, cam


def shake(cam, f0, frames=10, amp=0.06, seed=0):
    rnd = random.Random(seed)
    for i in range(frames + 1):
        a = amp * (1 - i / frames)
        key(cam, "location", f0 + i, (rnd.uniform(-a, a), rnd.uniform(-a, a), 0), "LINEAR")
    key(cam, "location", f0 + frames + 1, (0, 0, 0), "LINEAR")


def play(animal, action: str, start: int, end: int, speed: float = 1.0):
    """Loop an action between start and end with NLA strips (one track per strip)."""
    act = bpy.data.actions.get(action)
    if act is None or animal.arm is None:
        return
    ad = animal.arm.animation_data or animal.arm.animation_data_create()
    ad.action = None
    track = ad.nla_tracks.new()
    strip = track.strips.new(action, int(start), act)
    length = max(1.0, act.frame_range[1] - act.frame_range[0])
    strip.scale = 1 / speed
    strip.repeat = max(1.0, (end - start) / (length / speed))
    strip.extrapolation = "NOTHING"
    strip.blend_type = "REPLACE"


ROLES = {  # action role -> name fragments, best first (matched case-insensitively)
    "idle": ("01_idle", "idle", "iddle"),
    "run": ("gallop", "sprint", "run", "trot", "walk"),
    "attack": ("roar", "attack_standangry", "attack", "stomp", "hit"),
}
AVOID = ("die", "death", "dead", "eat", "sleep", "lying", "sitting", "trans_", "turn", "loco_", "sneak")


def pick(animal, role: str):
    """Best action of this model for a role; the model's default action otherwise."""
    usable = [a for a in animal.actions if not any(x in a.lower() for x in AVOID)]
    for frag in ROLES[role]:
        hit = next((a for a in usable if frag in a.lower()), None)
        if hit:
            return hit
    default = assets.MODELS[animal.species][3]
    return default if animal.has(default) else (usable or animal.actions or [None])[0]


def burst(ui, frame, u=0.0, v=-0.1, big=1.0):
    """Stylized impact flash: comic starburst (yellow with white core) that pops and fades."""
    for r, color, dz in ((0.11, "#FFB400", -0.004), (0.075, "#FFF27A", -0.002), (0.035, "#FFFFFF", 0.0)):
        ob = ui.star(u, v, r * big, color, dz=dz)
        key(ob, "scale", 0, (0, 0, 0), "CONSTANT")
        key(ob, "scale", frame - 1, (0, 0, 0), "LINEAR")
        key(ob, "scale", frame + 2, (1.25, 1.25, 1.25), "LINEAR")
        key(ob, "scale", frame + 6, (1.0, 1.0, 1.0), "LINEAR")
        key(ob, "scale", frame + 10, (0, 0, 0), "CONSTANT")
        key(ob, "rotation_euler", frame, (0, 0, 0), "LINEAR")
        key(ob, "rotation_euler", frame + 10, (0, 0, R(25)), "LINEAR")


def dizzy_stars(center, f0, f1):
    spin = bpy.data.objects.new("dizzy", None)
    bpy.context.scene.collection.objects.link(spin)
    spin.location = center
    mat = unlit("star", "#FFE14D", strength=1.5)
    for i in range(3):
        a = i * 2 * math.pi / 3
        bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=0, radius=0.1,
                                              location=(0.35 * math.cos(a), 0.35 * math.sin(a), 0))
        st = bpy.context.active_object
        st.data.materials.append(mat)
        st.parent = spin
    show(spin, f0, pop=True)
    key(spin, "rotation_euler", f0, (0, 0, 0), "LINEAR")
    key(spin, "rotation_euler", f1, (0, 0, R(720)), "LINEAR")


def show_caption(ob, f0, f1):
    target = tuple(ob.scale)
    key(ob, "scale", 0, (0, 0, 0), "CONSTANT")
    key(ob, "scale", f0, (0.6, 0.6, 0.6), "BACK")
    key(ob, "scale", f0 + 4, target, "CONSTANT")
    key(ob, "scale", f1, (0, 0, 0), "CONSTANT")


def captions(ui, tl: Timeline):
    """TikTok-style captions: 1-3 words at a time, in sync with the voice."""
    import voice
    for ln in tl.lines:
        start = tl.line_at.get(ln.key)
        if start is None:
            continue
        cs = voice.chunks(ln.words)
        for i, (text, t0, t1) in enumerate(cs):
            f0 = start + int(t0 * FPS)
            f1 = start + int((cs[i + 1][1] if i + 1 < len(cs) else t1 + 0.25) * FPS)
            ob = ui.text(text.upper(), 0, -0.2, 0.05, "#FFFFFF" if i % 2 == 0 else "#FFE14D")
            show_caption(ob, f0, max(f1, f0 + 6))


Y = 0.9            # the fight line (depth) in the meadow


class Layout:
    """Where two animals stand, meet and bounce back, scaled to their real sizes."""

    def __init__(self, a, b, gap: float = 0.5):
        def reach(an):           # half the x extent of an animal turned 70 degrees
            return 0.5 * (an.length * math.sin(R(70)) + an.width * math.cos(R(70)))
        self.reach = {a: reach(a), b: reach(b)}
        self.x = {}
        for an, side in ((a, -1), (b, 1)):
            r = self.reach[an]
            self.x[an] = {"start": side * (r + gap + 0.4), "contact": side * (r - 0.12),
                          "back": side * (r + gap), "ko": side * (r + gap + 0.25)}
        width = self.reach[a] + self.reach[b] + 2 * gap + 0.8
        tallest = max(a.height, b.height)
        self.k = max(1.0, width / 3.6, tallest / 1.35)      # 1.0 = lion vs tiger framing
        self.cx = 0.0
        for an in (a, b):
            an.pivot.location.x = self.x[an]["start"]

    def at(self, an, where: str, dx: float = 0.0, dy: float = 0.0, dz: float = 0.0):
        return (self.x[an][where] + dx, Y + dy, dz)


def stage(scale, samples, grass, end):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    setup_render(scale, samples, end)
    environment.build_meadow(grass_near=int(140000 * grass), grass_far=int(60000 * grass))


def stats_panel(ui, A, B, tl):
    panel = ui.rect(-0.47, 0.0, 0.47, 0.35, "#000000", alpha=0.45, dz=-0.02, anchor="center")
    show(panel, tl.stats - 4, tl.fight, pop=False)
    for i, (field, label, _) in enumerate(STATS_ROWS):
        v = 0.30 - i * 0.065
        f0 = tl.stat_at[field]
        for o in (ui.text(label, 0, v, 0.024, "#FFFFFF"),
                  ui.text(value_text(field, A), -0.44, v, 0.026, "#FFFFFF", align="LEFT"),
                  ui.text(value_text(field, B), 0.44, v, 0.026, "#FFFFFF", align="RIGHT")):
            show(o, f0, tl.fight)
        va, vb = A[field] or 0, B[field] or 0
        top = max(va, vb) or 1
        for val, sign, color in ((va, -1, A["color"]), (vb, 1, B["color"])):
            length = 0.42 * max(val / top, 0.02 if val else 0.0)
            u0 = sign * 0.015
            bar = ui.rect(min(u0, u0 + sign * length), v - 0.034, max(u0, u0 + sign * length), v - 0.02,
                          color, anchor="right" if sign < 0 else "left")
            key(bar, "scale", 0, (0, 1, 1), "CONSTANT")
            key(bar, "scale", f0 + 2, (0, 1, 1), "BACK")
            key(bar, "scale", f0 + 20, (1, 1, 1), "CONSTANT")
            key(bar, "scale", tl.fight, (1, 1, 1), "LINEAR")
            key(bar, "scale", tl.fight + 6, (0, 1, 1), "CONSTANT")


def charges(an, lay, side, hits, knock_back=True, dx=0.0, dy=0.0, final_back=False):
    """Run in, lunge at each hit, bounce back between hits. hits: (run_from, hit) frame pairs;
    dx/dy: offset of this animal inside a group."""
    p = an.pivot
    run = pick(an, "run")
    x0 = lay.at(an, "start", dx)[0]
    for n, (last, hit) in enumerate(hits):
        key(p, "location", last, (x0, Y + dy, 0))
        play(an, run, last, hit)
        steps = max(1, (hit - last) // 5)                  # gallop bounce on top of the animation
        xc = lay.at(an, "contact", dx)[0]
        for k in range(1, steps):
            f = last + k * (hit - last) / steps
            key(p, "location", int(f), (x0 + (xc - x0) * k / steps, Y + dy, 0.07 if k % 2 else 0.0), "SINE")
        key(p, "location", hit, lay.at(an, "contact", dx, dy), "LINEAR")
        key(an.tilt, "rotation_euler", hit - 4, (0, 0, 0))
        key(an.tilt, "rotation_euler", hit, (R(8), 0, 0))           # head-first lunge
        key(an.tilt, "rotation_euler", hit + 8, (0, 0, 0))
        if knock_back and (n < len(hits) - 1 or final_back):
            key(p, "location", hit + 12, lay.at(an, "back", dx, dy), "BACK")
            key(p, "location", hit + 14, lay.at(an, "back", dx, dy))
            x0 = lay.at(an, "back", dx)[0]


def impact(ui, cam, hit, n, word, last=False, color="#FFE14D"):
    burst(ui, hit, 0.0, -0.06, 1.0 + (0.5 if last else 0.15 * min(n, 2)))
    shake(cam, hit, amp=0.08 if last else 0.05, seed=n)
    w = ui.text(word, (-0.12, 0.14, 0.0)[n % 3] if not last else 0.0, 0.1 - 0.02 * (n % 3),
                0.09 if last else 0.07, color, rot=R((-8, 7, -4)[n % 3]))
    show(w, hit, hit + (40 if last else 16))


def knock_out(loser, lay, side, ko, end):
    """Knocked back, rolls onto its side, dizzy stars. Cartoon K.O., no injuries."""
    lp = loser.pivot
    key(lp, "location", ko + 2, lay.at(loser, "contact"), "LINEAR")
    key(lp, "location", ko + 10, lay.at(loser, "ko", dz=0.5))
    key(lp, "location", ko + 18, lay.at(loser, "ko"), "BOUNCE")
    key(loser.tilt, "rotation_euler", ko + 8, (0, 0, 0))
    key(loser.tilt, "rotation_euler", ko + 18, (0, R(88) * side, 0), "BOUNCE")
    key(loser.tilt, "location", ko + 2, (0, 0, loser.mid))
    key(loser.tilt, "location", ko + 18, (0, 0, loser.width * 0.5), "BOUNCE")
    play(loser, pick(loser, "idle"), ko + 2, end)
    dizzy_stars((lay.at(loser, "ko")[0], Y, loser.width + 0.35 + 0.15 * loser.height), ko + 18, end)


def victory(winner, lay, side, ko, end, dx=0.0, dy=0.0, hop=0.35):
    wp = winner.pivot
    home = lay.at(winner, "contact", dx + side * 0.3, dy)
    key(wp, "location", ko + 10, home)
    for j in range(3):                                   # victory hops
        f = ko + 18 + j * 14
        key(wp, "location", f, home, "QUAD")
        key(wp, "location", f + 7, (home[0], home[1], hop * min(1.0, winner.height)), "QUAD")
    key(wp, "location", ko + 60, home)
    play(winner, pick(winner, "attack"), ko + 6, end)


def result_texts(ui, tl, head, reason):
    show(ui.text(head, 0, 0.36, 0.085 if len(head) < 14 else 0.065, "#FFE14D"), tl.result)
    show(ui.text(wrap(reason, 26), 0, 0.235, 0.034), tl.line_at["result"])
    show(ui.text("Disagree? Tell us in the comments!", 0, 0.12, 0.028), tl.line_at["cta"])
    show(ui.text("WHICH FIGHT NEXT?", 0, 0.065, 0.04, "#FFE14D"), tl.line_at["cta"] + 12)
    if tl.lines:
        captions(ui, tl)


def build(a_key: str, b_key: str, scale: float = 1.0, samples: int = 4, grass: float = 1.0,
          lines=None):
    db = matchup.load_animals()
    A, B = matchup.find(db, a_key), matchup.find(db, b_key)
    ka = next(k for k, v in db.items() if v is A)
    kb = next(k for k, v in db.items() if v is B)
    for k in (ka, kb):
        if k not in assets.MODELS:
            raise SystemExit(f"No 3D model yet for {k!r}. Available: {', '.join(assets.MODELS)}")
    result = matchup.duel(A, B)
    tl = Timeline(lines)
    stage(scale, samples, grass, tl.end)
    an_a = models.load_animal(ka, 0, Y, 70)
    an_b = models.load_animal(kb, 0, Y, -70)
    lay = Layout(an_a, an_b)
    rig, cam = camera_rig(tl, lay.k, lay.cx)
    ui = Screen(rig, cam)
    for an in (an_a, an_b):
        play(an, pick(an, "attack"), 0, tl.stats)
        play(an, pick(an, "idle"), tl.stats, tl.fight + 8)

    # hook
    show(ui.text(f"{A['name'].upper()} vs {B['name'].upper()}", 0, 0.39, 0.065), 3, tl.fight)
    show(ui.text("WHO WINS?", 0, 0.31, 0.08, "#FFE14D", rot=R(4)), 14, tl.stats + 6)
    stats_panel(ui, A, B, tl)

    # fight: three clashes, the last one is the K.O. (stylized, no blood)
    for an, side in ((an_a, -1), (an_b, 1)):
        c = tl.clashes
        charges(an, lay, side, [(tl.fight + 8, c[0]), (c[0] + 14, c[1]), (c[1] + 14, c[2])])
    for n, hit in enumerate(tl.clashes):
        impact(ui, cam, hit, n, IMPACT_WORDS[n], last=n == len(tl.clashes) - 1)
    ko = tl.clashes[-1]
    if result["winner"]:
        winner_left = result["winner"] == A["name"]
        loser, winner = (an_b, an_a) if winner_left else (an_a, an_b)
        side = 1 if winner_left else -1
        knock_out(loser, lay, side, ko, tl.end)
        victory(winner, lay, -side, ko, tl.end)

    head = f"{result['winner'].upper()} WINS!" if result["winner"] else "IT'S A DRAW!"
    result_texts(ui, tl, head, result["reason"])
    return result, ka, kb, tl


MAX_SHOWN = 24          # more animals than this are implied by the counter


class GroupTimeline(Timeline):
    """1 vs N: hook, stats, then one short clash per count until the tipping point."""

    def __init__(self, lines, counts):
        super().__init__(lines)
        d = {ln.key: ln.duration for ln in (lines or [])}
        t = self.fight
        self.steps = []
        for i, c in enumerate(counts):
            self.line_at[f"step:{i}"] = t + 2
            run = t + max(sec(d.get(f"step:{i}", 0)) + 2, 26)
            hit = run + 22
            self.steps.append({"count": c, "appear": t, "run": run, "hit": hit})
            t = hit + 24
        self.clashes = tuple(st["hit"] for st in self.steps)
        self.result = self.steps[-1]["hit"] + 50
        self.line_at["result"] = self.result + 12
        self.line_at["cta"] = self.result + 12 + (sec(d["result"]) + 8 if d else 40)
        self.end = self.line_at["cta"] + (sec(d["cta"]) + 45 if d else 75)
        self.storyboard = (40, self.stat_at["armor"] + 20, self.steps[0]["hit"],
                           self.steps[-1]["hit"] + 18, self.end - 10)


def formation(i: int, an) -> tuple[float, float]:
    """Offset (back, depth) of group member i: a loose pack behind the leader."""
    if i == 0:
        return 0.0, 0.0
    cols = (0.0, 1.0, -0.7, 2.0, 3.0)
    row, col = divmod(i, len(cols))
    sx, sy = an.length * 0.95 + 0.3, an.width * 2.6 + 0.45
    return -(row * sx + (col % 2) * 0.35 * sx), cols[col] * sy + row * 0.15


def build_group(g_key: str, s_key: str, scale: float = 1.0, samples: int = 4, grass: float = 1.0,
                lines=None):
    """1 vs N video: how many g_key animals does it take to beat one s_key?"""
    import voice
    db = matchup.load_animals()
    G, S = matchup.find(db, g_key), matchup.find(db, s_key)
    kg = next(k for k, v in db.items() if v is G)
    ks = next(k for k, v in db.items() if v is S)
    for k in (kg, ks):
        if k not in assets.MODELS:
            raise SystemExit(f"No 3D model yet for {k!r}. Available: {', '.join(assets.MODELS)}")
    result = matchup.group_duel(G, S)
    counts = voice.group_counts(result)
    n = result.get("tipping_point")
    tl = GroupTimeline(lines, counts)
    stage(scale, samples, grass, tl.end)

    single = models.load_animal(ks, 0, Y, -70)
    shown = min(max(counts), MAX_SHOWN)
    pack = [models.load_animal(kg, 0, Y, 70) for _ in range(shown)]
    lay = Layout(pack[0], single)
    for m in pack[1:]:
        lay.x[m] = lay.x[pack[0]]
        lay.reach[m] = lay.reach[pack[0]]
    rig, cam = camera_rig(tl, lay.k * (1.2 if shown > 5 else 1.05), lay.cx - 0.3)
    ui = Screen(rig, cam)

    play(single, pick(single, "attack"), 0, tl.stats)
    play(single, pick(single, "idle"), tl.stats, tl.fight + 8)
    show(ui.text(f"HOW MANY {G['plural'].upper()}", 0, 0.39, 0.06), 3, tl.fight)
    show(ui.text(f"TO BEAT 1 {S['name'].upper()}?", 0, 0.32, 0.055, "#FFE14D", rot=R(3)), 10, tl.stats + 6)
    stats_panel(ui, G, S, tl)

    group_wins = n is not None
    for i, m in enumerate(pack):
        dx, dy = formation(i, m)
        appear = next(st["appear"] for st in tl.steps if st["count"] > i)
        m.pivot.location = lay.at(m, "start", dx, dy)
        show(m.pivot, appear if i else 0, pop=True)
        play(m, pick(m, "idle"), 0, appear + 4)
        hits = [(st["run"], st["hit"]) for st in tl.steps if st["count"] > i]
        charges(m, lay, -1, hits, dx=dx, dy=dy, final_back=not group_wins)
    charges(single, lay, 1, [(st["run"], st["hit"]) for st in tl.steps], final_back=group_wins is False and False)

    for j, st in enumerate(tl.steps):
        c = st["count"]
        label = f"{c} {(G['name'] if c == 1 else G['plural']).upper()}"
        nxt = tl.steps[j + 1]["appear"] if j + 1 < len(tl.steps) else tl.result
        show(ui.text(label, 0, 0.36, 0.075, "#FFFFFF"), st["appear"], nxt - 2)
        final = j == len(tl.steps) - 1
        win = final and group_wins
        impact(ui, cam, st["hit"], j, "K.O.!" if win else "NOT ENOUGH!", last=final,
               color="#FFE14D" if win else "#FF5A4D")
    ko = tl.steps[-1]["hit"]
    if group_wins:
        knock_out(single, lay, 1, ko, tl.end)
        for i, m in enumerate(pack):
            dx, dy = formation(i, m)
            victory(m, lay, -1, ko, tl.end, dx, dy, hop=0.25)
        head = f"{n} {(G['name'] if n == 1 else G['plural']).upper()} WIN!"
    else:
        victory(single, lay, 1, ko, tl.end)
        head = f"THE {S['name'].upper()} WINS!"
    result_texts(ui, tl, head, result["reason"])
    return result, kg, ks, tl


def render_frames(out: Path, frames):
    s = bpy.context.scene
    out.mkdir(parents=True, exist_ok=True)
    t = time.time()
    for i, f in enumerate(frames):
        s.frame_set(f)
        s.render.filepath = str(out / f"f{f:04d}.png")
        bpy.ops.render.render(write_still=True)
        if i in (0, 4) or i % 30 == 0:
            el = time.time() - t
            print(f"frame {f} ({i + 1}/{len(frames)}) {el / (i + 1):.1f} s/frame", flush=True)


def main(argv=None):
    p = argparse.ArgumentParser(description="Who wins? realistic fight clip")
    p.add_argument("animal_a")
    p.add_argument("animal_b")
    p.add_argument("--fast", action="store_true", help="half resolution, 1 sample, less grass")
    p.add_argument("--storyboard", action="store_true", help="render key frames only")
    p.add_argument("--samples", type=int, default=4)
    p.add_argument("--out", default=str(HERE / "out" / "fight"))
    args = p.parse_args(argv)
    scale, samples, grass = (0.5, 1, 0.5) if args.fast else (1.0, args.samples, 1.0)
    if args.storyboard:
        scale, samples = 0.5, max(samples, 8)
    result, ka, kb, tl = build(args.animal_a, args.animal_b, scale, samples, grass)
    name = f"{ka}_{kb}"
    out = Path(args.out) / name
    if out.exists():
        shutil.rmtree(out)
    frames = tl.storyboard if args.storyboard else range(tl.end)
    render_frames(out / "frames", frames)
    if args.storyboard:
        inputs = sum([["-i", str(out / "frames" / f"f{f:04d}.png")] for f in frames], [])
        sheet = out / "storyboard.png"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *inputs, "-filter_complex",
                        f"hstack=inputs={len(frames)}", str(sheet)], check=True)
        print("storyboard:", sheet)
    else:
        mp4 = out / f"{name}.mp4"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(FPS), "-i",
                        str(out / "frames" / "f%04d.png"), "-c:v", "libx264", "-pix_fmt", "yuv420p",
                        "-crf", "18", str(mp4)], check=True)
        print("video:", mp4)
    print("credits:\n" + assets.credits([ka, kb, *assets.PROPS]))
    print(result["reason"])


if __name__ == "__main__":
    main()
