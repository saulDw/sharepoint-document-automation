"""Low-poly dieren, procedureel opgebouwd in Blender (geen externe modellen nodig).

Elk dier is een leeg 'root'-object met onderdelen als kinderen. Lokale assen:
+x = voorkant (kop), z = omhoog, voeten op z = 0. Eenheden zijn ruwweg meters / 2.
De vormen zijn karikaturen: herkenbaar silhouet, geen anatomie.
"""
from __future__ import annotations

import math

import bpy
from mathutils import Vector

R = math.radians


def _mat(naam: str, kleur: str, cache: dict):
    """cache["__maak__"] is de materiaalfabriek van scene.py (zelfde kleurbeheer)."""
    if naam not in cache:
        cache[naam] = cache["__maak__"](naam, kleur, ruw=0.55)
    return cache[naam]


class Bouwer:
    def __init__(self, root, mats: dict, kleur: str):
        self.root, self.mats, self.kleur = root, mats, kleur

    def m(self, kleur=None, naam=None):
        k = kleur or self.kleur
        return _mat(naam or f"m_{k}", k, self.mats)

    def deel(self, vorm, loc, schaal, kleur=None, rot=(0, 0, 0), sub=1):
        if vorm == "bol":
            bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=sub, radius=1)
        elif vorm == "kubus":
            bpy.ops.mesh.primitive_cube_add(size=2)
        elif vorm == "kegel":
            bpy.ops.mesh.primitive_cone_add(vertices=6, radius1=1, radius2=0, depth=2)
        elif vorm == "cil":
            bpy.ops.mesh.primitive_cylinder_add(vertices=6, radius=1, depth=2)
        else:
            raise ValueError(vorm)
        ob = bpy.context.active_object
        ob.location, ob.scale = loc, schaal
        ob.rotation_euler = tuple(R(a) for a in rot)
        ob.data.materials.append(self.m(kleur))
        ob.parent = self.root
        return ob

    # --- herbruikbare stukken ---
    def poten(self, x_voor, x_achter, y, hoogte, dikte, kleur=None, voor_hoogte=None):
        for x, h in ((x_voor, voor_hoogte or hoogte), (x_achter, hoogte)):
            for s in (-1, 1):
                self.deel("cil", (x, s * y, h / 2), (dikte, dikte, h / 2), kleur)

    def ogen(self, x, y, z, r=0.07):
        for s in (-1, 1):
            self.deel("bol", (x, s * y, z), (r, r, r), "#111111")

    def staart(self, x, z, lengte, dikte, hoek=-35, kleur=None):
        self.deel("kegel", (x - lengte / 2 * math.cos(R(-hoek)), 0, z + lengte / 2 * math.sin(R(-hoek))),
                  (dikte, dikte, lengte / 2), kleur, rot=(0, -90 - hoek, 0))


# ----------------------------------------------------------------------------- soorten
def _katachtige(b: Bouwer, manen=False, strepen=False):
    b.deel("bol", (0, 0, 1.0), (1.05, 0.42, 0.42), sub=2)                    # lijf
    b.poten(0.6, -0.65, 0.22, 0.8, 0.12)
    kop_x, kop_z = 1.15, 1.35
    if manen:
        b.deel("bol", (kop_x - 0.1, 0, kop_z), (0.5, 0.55, 0.55), "#8A4F1D")
    b.deel("bol", (kop_x, 0, kop_z), (0.34, 0.32, 0.32))                     # kop
    b.deel("kubus", (kop_x + 0.32, 0, kop_z - 0.08), (0.14, 0.14, 0.1))      # snuit
    b.deel("kegel", (kop_x - 0.05, 0.2, kop_z + 0.3), (0.09, 0.09, 0.1))
    b.deel("kegel", (kop_x - 0.05, -0.2, kop_z + 0.3), (0.09, 0.09, 0.1))
    b.ogen(kop_x + 0.25, 0.14, kop_z + 0.08)
    b.staart(-1.0, 1.05, 0.9, 0.06, hoek=-20)
    if manen:
        b.deel("bol", (-1.85, 0, 0.75), (0.1, 0.1, 0.1), "#8A4F1D")         # staartpluim
    if strepen:
        for x in (-0.55, -0.2, 0.15, 0.5):                  # strepen volgen de lijfvorm
            f = math.sqrt(max(0.0, 1 - (x / 1.05) ** 2)) * 1.04
            b.deel("bol", (x, 0, 1.0), (0.06, 0.42 * f, 0.42 * f), "#1A1A1A")


def leeuw(b):
    _katachtige(b, manen=True)


def tijger(b):
    _katachtige(b, strepen=True)


def olifant(b):
    b.deel("bol", (0, 0, 1.55), (1.25, 0.8, 0.85), sub=2)
    b.poten(0.65, -0.65, 0.42, 1.0, 0.27)
    b.deel("bol", (1.25, 0, 2.0), (0.55, 0.5, 0.55))                         # kop
    for s in (-1, 1):                                                       # oren
        b.deel("bol", (0.8, s * 0.62, 1.95), (0.35, 0.06, 0.6), "#7A7A80")
        b.deel("kegel", (1.75, s * 0.22, 1.45), (0.07, 0.07, 0.38), "#F2EBD9", rot=(0, 125, 0))
    for i, (x, z) in enumerate(((1.75, 1.75), (1.9, 1.25), (1.95, 0.8))):  # slurf
        r = 0.18 - i * 0.035
        b.deel("cil", (x, 0, z), (r, r, 0.27), rot=(0, 15 - i * 15, 0))
    b.ogen(1.55, 0.3, 2.15)
    b.staart(-1.2, 1.6, 0.6, 0.05, hoek=60)


def stier(b):
    b.deel("bol", (0, 0, 1.15), (1.05, 0.5, 0.55), sub=2)
    b.deel("bol", (0.45, 0, 1.45), (0.5, 0.45, 0.4))                         # schoft
    b.poten(0.55, -0.6, 0.27, 0.75, 0.12)
    b.deel("bol", (1.2, 0, 1.25), (0.35, 0.3, 0.33))
    b.deel("kubus", (1.48, 0, 1.12), (0.15, 0.2, 0.15), "#C9A38A")            # snuit
    for s in (-1, 1):
        b.deel("kegel", (1.15, s * 0.42, 1.55), (0.07, 0.07, 0.28), "#F2EBD9", rot=(s * -60, 0, 0))
    b.ogen(1.42, 0.2, 1.35)
    b.staart(-1.0, 1.25, 0.8, 0.04, hoek=60)


def nijlpaard(b):
    b.deel("bol", (0, 0, 1.0), (1.2, 0.7, 0.62), sub=2)
    b.poten(0.65, -0.65, 0.38, 0.45, 0.2)
    b.deel("kubus", (1.3, 0, 1.15), (0.42, 0.42, 0.38))                      # brede kop
    b.deel("kubus", (1.72, 0, 1.0), (0.2, 0.46, 0.3), "#B9A2B8")              # muil
    for s in (-1, 1):
        b.deel("bol", (1.12, s * 0.3, 1.58), (0.08, 0.08, 0.1))
        b.deel("kegel", (1.85, s * 0.3, 0.75), (0.05, 0.05, 0.12), "#F2EBD9", rot=(180, 0, 0))
    b.ogen(1.45, 0.3, 1.45, r=0.08)


def neushoorn(b):
    b.deel("bol", (0, 0, 1.2), (1.2, 0.6, 0.65), sub=2)
    b.poten(0.65, -0.65, 0.34, 0.65, 0.18)
    b.deel("bol", (1.3, 0, 1.15), (0.5, 0.35, 0.35))
    b.deel("kegel", (1.72, 0, 1.55), (0.12, 0.12, 0.35), "#E6DCC5", rot=(0, 15, 0))
    b.deel("kegel", (1.45, 0, 1.55), (0.07, 0.07, 0.16), "#E6DCC5")
    for s in (-1, 1):
        b.deel("kegel", (1.05, s * 0.2, 1.55), (0.07, 0.07, 0.12))
    b.ogen(1.42, 0.27, 1.3)


def grizzlybeer(b):
    b.deel("bol", (0, 0, 1.15), (0.95, 0.55, 0.6), sub=2)
    b.deel("bol", (0.35, 0, 1.5), (0.45, 0.45, 0.35))                        # bult
    b.poten(0.55, -0.55, 0.3, 0.75, 0.17)
    b.deel("bol", (1.05, 0, 1.4), (0.38, 0.35, 0.35))
    b.deel("kubus", (1.42, 0, 1.3), (0.15, 0.14, 0.12), "#4A2E17")
    for s in (-1, 1):
        b.deel("bol", (0.95, s * 0.25, 1.75), (0.11, 0.06, 0.11))
    b.ogen(1.35, 0.16, 1.48)


def gorilla(b):
    b.deel("bol", (0, 0, 1.25), (0.7, 0.55, 0.6), sub=2)                     # romp, schuin
    b.deel("bol", (-0.15, 0, 1.45), (0.45, 0.5, 0.3), "#8C8C94")              # zilverrug
    b.poten(0.45, -0.45, 0.38, 1.0, 0.11, voor_hoogte=1.25)                    # lange armen
    b.deel("bol", (0.8, 0, 1.75), (0.33, 0.3, 0.33))
    b.deel("bol", (1.05, 0, 1.65), (0.17, 0.2, 0.14), "#4A4A50")               # snuit
    b.ogen(1.0, 0.13, 1.85)


def krokodil(b):
    b.deel("bol", (0, 0, 0.42), (1.1, 0.5, 0.3), sub=2)
    b.poten(0.55, -0.55, 0.45, 0.25, 0.1)
    b.deel("kubus", (1.45, 0, 0.42), (0.55, 0.22, 0.12))                     # lange snuit
    b.deel("kubus", (1.42, 0, 0.3), (0.52, 0.2, 0.05), "#F2EBD9")              # tandenrij
    b.ogen(1.0, 0.15, 0.62, r=0.08)
    for i in range(5):                                                      # staart
        r = 0.25 - i * 0.045
        b.deel("bol", (-1.1 - i * 0.38, 0, 0.38 - i * 0.03), (0.3, r, r * 0.8))
    for x in (-0.6, -0.2, 0.2, 0.6, -1.2, -1.6):                            # rugschubben
        b.deel("kegel", (x, 0, 0.72 if x > -1 else 0.55), (0.07, 0.07, 0.09), "#2F4A24")


def wolf(b):
    b.deel("bol", (0, 0, 0.95), (0.85, 0.3, 0.33), sub=2)
    b.poten(0.5, -0.5, 0.16, 0.75, 0.08)
    b.deel("bol", (0.95, 0, 1.2), (0.26, 0.22, 0.24))
    b.deel("kegel", (1.28, 0, 1.12), (0.1, 0.1, 0.2), "#7D838F", rot=(0, 90, 0))
    for s in (-1, 1):
        b.deel("kegel", (0.9, s * 0.12, 1.48), (0.07, 0.05, 0.13))
    b.ogen(1.12, 0.12, 1.27, r=0.05)
    b.staart(-0.8, 1.0, 0.8, 0.1, hoek=-30)


SOORTEN = {f.__name__: f for f in (leeuw, tijger, olifant, stier, nijlpaard, neushoorn,
                                   grizzlybeer, gorilla, krokodil, wolf)}


def bouw_dier(sleutel: str, dier: dict, mats: dict, naam: str | None = None):
    """Bouwt het dier rond een nieuw leeg object en geeft (root, lengte, hoogte) terug."""
    root = bpy.data.objects.new(naam or f"dier_{sleutel}", None)
    bpy.context.collection.objects.link(root)
    SOORTEN[sleutel](Bouwer(root, mats, dier["kleur"]))
    bpy.context.view_layer.update()
    xs, zs = [], []
    for ob in root.children:
        for c in ob.bound_box:
            w = ob.matrix_world @ Vector(c)
            xs.append(w.x)
            zs.append(w.z)
    return root, max(xs) - min(xs), max(zs)
