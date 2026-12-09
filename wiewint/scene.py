"""Blender-template voor "Wie wint?" (stap 2: twee blokken + groeiende stat-balken).

Draait headless met de bpy-module:
    python scene.py leeuw tijger                     # testclip (frames -> mp4)
    python scene.py leeuw tijger --storyboard        # alleen sleutelbeelden + overzichtsblad
    python scene.py leeuw tijger --schaal 0.5        # halve resolutie (sneller)

Per video wisselen alleen de dieren en cijfers; layout, camera, licht en timing liggen hier vast.
"""
from __future__ import annotations

import argparse
import math
import shutil
import subprocess
import sys
import time
from pathlib import Path

import bpy

HIER = Path(__file__).resolve().parent
sys.path.insert(0, str(HIER))
import matchup  # noqa: E402

FONT = "/usr/share/fonts/opentype/inter/Inter-Black.otf"
FPS = 30
BREEDTE, HOOGTE = 1080, 1920
ORTHO = 16.0                      # zichtbare hoogte in meters -> breedte 9 m

# --- layout (meters, x = horizontaal, z = verticaal, camera kijkt langs +y) ---
TITEL_Z = 6.4
BLOK_Z, BLOK_X, BLOK = 2.6, 2.3, 2.0
BALK_Z0, BALK_DZ = -0.6, 1.25     # eerste stat-rij, afstand tussen rijen
BALK_X0, BALK_MAX, BALK_H = 0.25, 3.6, 0.42

# --- timing (frames) ---
T_BLOK_IN = (0, 18)               # blokken vallen in
T_TITEL = (8, 20)
T_BALK_START, T_BALK_DUUR, T_BALK_STAP = 30, 22, 14
DUUR_TEST = 150                   # testclip 5 s

STATS = [  # (sleutel, label, formatter)
    ("gewicht_kg", "GEWICHT", lambda v: f"{v:,.0f} kg".replace(",", ".")),
    ("snelheid_kmh", "SNELHEID", lambda v: f"{v:g} km/u".replace(".", ",")),
    ("bijtkracht_N", "BIJTKRACHT", lambda v: f"{v:,.0f} N".replace(",", ".")),
    ("wapens", "WAPENS", lambda v: f"{v}/10"),
    ("pantser", "PANTSER", lambda v: f"{v}/10"),
]


# ----------------------------------------------------------------------------- helpers
def hex_rgba(h: str, a: float = 1.0):
    h = h.lstrip("#")
    srgb = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    lin = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in srgb]
    return (*lin, a)


def is_licht(h: str) -> bool:
    r, g, b, _ = hex_rgba(h)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b > 0.18


def materiaal(naam: str, kleur: str, emissie: float = 0.0, ruw: float = 0.6):
    m = bpy.data.materials.new(naam)
    m.use_nodes = True
    bsdf = m.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = hex_rgba(kleur)
    bsdf.inputs["Roughness"].default_value = ruw
    if emissie:
        bsdf.inputs["Emission Color"].default_value = hex_rgba(kleur)
        bsdf.inputs["Emission Strength"].default_value = emissie
    return m


def doos(naam: str, x0, x1, y0, y1, z0, z1, mat):
    """Balk met eigen afmetingen; de oorsprong ligt op (0,0,0) zodat schalen vanaf de rand groeit."""
    v = [(x, y, z) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)]
    f = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    me = bpy.data.meshes.new(naam)
    me.from_pydata(v, [], f)
    me.update()
    ob = bpy.data.objects.new(naam, me)
    ob.data.materials.append(mat)
    bpy.context.collection.objects.link(ob)
    return ob


def tekst(body: str, x, z, grootte, mat, uitlijn="CENTER", y=-0.6):
    cu = bpy.data.curves.new(f"txt_{body[:12]}", "FONT")
    cu.body = body
    cu.font = FONT_OBJ
    cu.size = grootte
    cu.align_x = uitlijn
    cu.align_y = "CENTER"
    cu.extrude = 0.02
    ob = bpy.data.objects.new(cu.name, cu)
    ob.location = (x, y, z)
    ob.rotation_euler = (math.radians(90), 0, 0)   # tekstvlak naar de camera
    ob.data.materials.append(mat)
    ob.visible_shadow = False                      # tekst werpt geen schaduw op balken
    bpy.context.collection.objects.link(ob)
    return ob


def key(ob, pad, frame, waarde, interp="BEZIER"):
    bpy.context.preferences.edit.keyframe_new_interpolation_type = interp
    setattr(ob, pad, waarde)
    ob.keyframe_insert(pad, frame=frame)


def pop_in(ob, f0, f1):
    """Schaal 0 -> 1 met een kleine overshoot (BACK)."""
    doel = tuple(ob.scale)
    key(ob, "scale", f0, (0, 0, 0), "BACK")
    key(ob, "scale", f1, doel, "BACK")


# ----------------------------------------------------------------------------- scène
def leeg_maken():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def render_instellingen(schaal: float, frames: int, samples: int = 4):
    s = bpy.context.scene
    s.render.engine = "BLENDER_EEVEE"
    s.render.resolution_x, s.render.resolution_y = BREEDTE, HOOGTE
    s.render.resolution_percentage = int(schaal * 100)
    s.render.fps = FPS
    s.frame_start, s.frame_end = 0, frames - 1
    s.eevee.taa_render_samples = samples       # tijd schaalt ~lineair: 16 spp = 20 s/frame op CPU
    s.view_settings.view_transform = "Standard"     # felle, ongedempte kleuren
    s.render.image_settings.file_format = "PNG"
    w = bpy.data.worlds.new("wereld")
    w.use_nodes = True
    w.node_tree.nodes["Background"].inputs["Color"].default_value = hex_rgba("#151528")
    w.node_tree.nodes["Background"].inputs["Strength"].default_value = 1.0
    s.world = w


def camera_en_licht():
    cam = bpy.data.cameras.new("cam")
    cam.type = "ORTHO"
    cam.ortho_scale = ORTHO
    cam.sensor_fit = "VERTICAL"
    ob = bpy.data.objects.new("cam", cam)
    ob.location = (0, -30, 0)
    ob.rotation_euler = (math.radians(90), 0, 0)
    bpy.context.collection.objects.link(ob)
    bpy.context.scene.camera = ob

    zon = bpy.data.lights.new("zon", "SUN")
    zon.energy = 3.5
    zon.angle = math.radians(8)
    zo = bpy.data.objects.new("zon", zon)
    zo.rotation_euler = (math.radians(55), math.radians(-20), math.radians(-25))
    bpy.context.collection.objects.link(zo)

    vul = bpy.data.lights.new("vul", "AREA")
    vul.energy = 600
    vul.size = 12
    vo = bpy.data.objects.new("vul", vul)
    vo.location = (3, -12, 4)
    vo.rotation_euler = (math.radians(70), 0, math.radians(15))
    bpy.context.collection.objects.link(vo)


def achtergrond():
    # vlak achter alles + een "podium" onder de blokken
    wand = materiaal("achter", "#000000", ruw=1.0)
    bsdf = wand.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Emission Color"].default_value = hex_rgba("#1f1f3a")
    bsdf.inputs["Emission Strength"].default_value = 1.0
    bsdf.inputs["Specular IOR Level"].default_value = 0.0   # geen glans -> geen zichtbare schaduw
    doos("achterwand", -6, 6, 3, 3.2, -10, 10, wand)
    doos("podium", -4.4, 4.4, -1.4, 1.4, BLOK_Z - BLOK / 2 - 0.35, BLOK_Z - BLOK / 2,
         materiaal("podium", "#2c2c52", ruw=0.8))


def blok(dier: dict, kant: int):
    mat = materiaal(f"blok_{dier['naam']}", dier["kleur"], ruw=0.45)
    h = BLOK / 2
    ob = doos(f"blok_{dier['naam']}", -h, h, -h, h, -h, h, mat)
    ob.rotation_euler = (math.radians(-8), 0, math.radians(30 * kant))
    x = BLOK_X * kant
    key(ob, "location", T_BLOK_IN[0], (x, 0, BLOK_Z + 9), "BOUNCE")
    key(ob, "location", T_BLOK_IN[1], (x, 0, BLOK_Z), "BOUNCE")
    return ob


def waarde_tekst(sleutel: str, fmt, dier: dict) -> str:
    v = dier[sleutel]
    if v is None:
        return "–"
    s = fmt(v)
    return f"~{s}" if sleutel in dier["onzeker"] else s


def bouw(a: dict, b: dict) -> dict:
    """Bouwt de complete scène; geeft sleutelframes terug voor het storyboard."""
    global FONT_OBJ
    FONT_OBJ = bpy.data.fonts.load(FONT)
    wit = materiaal("wit", "#FFFFFF", emissie=1.0)
    geel = materiaal("geel", "#FFD23F", emissie=1.2)
    grijs = materiaal("grijs", "#9EA3C0", emissie=0.6)
    donker = materiaal("donker", "#151528", emissie=0.0, ruw=1.0)
    camera_en_licht()
    achtergrond()

    # titel / hook
    t1 = tekst("WIE WINT?", 0, TITEL_Z, 1.15, geel)
    t2 = tekst(f"{a['naam'].upper()}  vs  {b['naam'].upper()}", 0, TITEL_Z - 1.2, 0.55, wit)
    pop_in(t1, *T_TITEL)
    pop_in(t2, T_TITEL[0] + 4, T_TITEL[1] + 4)

    blok(a, -1)
    blok(b, +1)
    vs = tekst("VS", 0, BLOK_Z, 0.9, geel, y=-2)
    pop_in(vs, T_BLOK_IN[1], T_BLOK_IN[1] + 10)
    for dier, kant in ((a, -1), (b, 1)):
        n = tekst(dier["naam"].upper(), BLOK_X * kant, BLOK_Z - BLOK / 2 - 0.85, 0.5, wit, y=-2)
        pop_in(n, T_BLOK_IN[1], T_BLOK_IN[1] + 10)

    # stat-balken: links groeit naar links, rechts naar rechts
    mat_a = materiaal("balk_a", a["kleur"], emissie=0.35, ruw=0.4)
    mat_b = materiaal("balk_b", b["kleur"], emissie=0.35, ruw=0.4)
    for i, (sleutel, label, fmt) in enumerate(STATS):
        z = BALK_Z0 - i * BALK_DZ
        f0 = T_BALK_START + i * T_BALK_STAP
        f1 = f0 + T_BALK_DUUR
        lab = tekst(label, 0, z + 0.48, 0.3, grijs)
        pop_in(lab, f0 - 6, f0 + 4)
        if a[sleutel] is None and b[sleutel] is None:   # bv. bijtkracht bij twee planteneters
            nvt = tekst("n.v.t.", 0, z - 0.12, 0.3, grijs, y=-0.8)
            pop_in(nvt, f1 - 4, f1 + 6)
            continue
        va, vb = a[sleutel] or 0, b[sleutel] or 0
        top = max(va, vb) or 1
        for dier, v, kant, mat in ((a, va, -1, mat_a), (b, vb, 1, mat_b)):
            lengte = max(0.04, v / top) * BALK_MAX      # lineair: eerlijk vergelijken
            hz = BALK_H / 2
            if kant < 0:
                bar = doos(f"balk_{sleutel}_a", -1, 0, -0.15, 0.15, -hz, hz, mat)
            else:
                bar = doos(f"balk_{sleutel}_b", 0, 1, -0.15, 0.15, -hz, hz, mat)
            bar.location = (BALK_X0 * kant, -0.4, z - 0.12)
            key(bar, "scale", f0, (0, 0, 0), "QUINT")
            key(bar, "scale", f0 + 1, (0.001, 1, 1), "QUINT")
            key(bar, "scale", f1, (lengte, 1, 1), "QUINT")
            binnen = lengte >= 1.6
            txt = tekst(waarde_tekst(sleutel, fmt, dier), (BALK_X0 + 0.08) * kant, z - 0.12, 0.3,
                        donker if binnen and is_licht(dier["kleur"]) else wit,
                        uitlijn="RIGHT" if kant < 0 else "LEFT", y=-0.8)
            # waarde staat in de balk; bij een korte balk ernaast
            if not binnen:
                txt.location.x = (BALK_X0 + lengte + 0.1) * kant
                txt.data.align_x = "LEFT" if kant > 0 else "RIGHT"
            else:
                txt.location.x = (BALK_X0 + 0.12) * kant
                txt.data.align_x = "LEFT" if kant > 0 else "RIGHT"
            pop_in(txt, f1 - 4, f1 + 6)

    voet = tekst("~ = onzekere waarde · volgens ons model", 0, -7.3, 0.24, grijs)
    pop_in(voet, T_BALK_START, T_BALK_START + 10)
    laatste = T_BALK_START + (len(STATS) - 1) * T_BALK_STAP + T_BALK_DUUR
    return {"hook": T_TITEL[1] + 6, "stats": laatste + 8}


# ----------------------------------------------------------------------------- render
def render_frames(map_: Path, frames: list[int] | None = None) -> float:
    s = bpy.context.scene
    map_.mkdir(parents=True, exist_ok=True)
    t = time.time()
    if frames is None:
        s.render.filepath = str(map_ / "f_")
        bpy.ops.render.render(animation=True)
    else:
        for f in frames:
            s.frame_set(f)
            s.render.filepath = str(map_ / f"sb_{f:04d}.png")
            bpy.ops.render.render(write_still=True)
    return time.time() - t


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("dier_a")
    p.add_argument("dier_b")
    p.add_argument("--schaal", type=float, default=1.0)
    p.add_argument("--samples", type=int, default=4)
    p.add_argument("--snel", action="store_true", help="preview: 1 sample, halve resolutie")
    p.add_argument("--storyboard", action="store_true")
    p.add_argument("--uit", default=str(HIER / "out" / "stap2"))
    args = p.parse_args(argv)

    dieren = matchup.laad_dieren()
    a, b = matchup.zoek(dieren, args.dier_a), matchup.zoek(dieren, args.dier_b)
    uit = Path(args.uit)
    if uit.exists():
        shutil.rmtree(uit)

    leeg_maken()
    if args.snel:
        args.samples, args.schaal = 1, 0.5
    render_instellingen(args.schaal, DUUR_TEST, args.samples)
    kf = bouw(a, b)

    if args.storyboard:
        dt = render_frames(uit, list(kf.values()))
        beelden = sorted(uit.glob("sb_*.png"))
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *sum((["-i", str(x)] for x in beelden), []),
                        "-filter_complex", f"hstack=inputs={len(beelden)}" if len(beelden) > 1 else "null",
                        str(uit / "storyboard.png")], check=True)
        print(f"storyboard: {len(beelden)} beelden in {dt:.0f} s -> {uit / 'storyboard.png'}")
        return
    dt = render_frames(uit / "frames")
    mp4 = uit / "test.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(FPS),
                    "-i", str(uit / "frames" / "f_%04d.png"), "-c:v", "libx264", "-crf", "18",
                    "-pix_fmt", "yuv420p", "-vf", f"scale={BREEDTE}:{HOOGTE}:flags=lanczos", str(mp4)],
                   check=True)
    print(f"{DUUR_TEST} frames in {dt:.0f} s ({dt / DUUR_TEST:.2f} s/frame) -> {mp4}")


if __name__ == "__main__":
    main()
