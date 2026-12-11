"""Detailed low-poly animals: organic body (Skin modifier) + real armature + posable bones.

Each animal is an Armature object ("rig"); body and detail meshes are deformed by it, so posing a bone
moves fur, mane, eyes, etc. Local axes: +x = front (head), z = up, feet at z = 0.

    rig = build("lion")
    pose(rig, POSES["pounce"])
"""
from __future__ import annotations

import math

import bpy
from mathutils import Matrix, Vector

R = math.radians


# ----------------------------------------------------------------------------- materials
def _srgb_to_lin(h: str, a: float = 1.0):
    h = h.lstrip("#")
    c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return (*[x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c], a)


def flat_material(name: str, color: str, rough: float = 0.7):
    m = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = _srgb_to_lin(color)
    b.inputs["Roughness"].default_value = rough
    return m


def fur_material(name: str, base: str, belly: str, stripes: str | None = None,
                 stripe_scale: float = 9.0, belly_height: float = 0.38):
    """Fur with a lighter belly (by height) and optional wavy stripes (along the body).
    Uses Generated coordinates, so the pattern sticks to the body when the rig moves."""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    n, l = nt.nodes, nt.links
    bsdf = n["Principled BSDF"]
    bsdf.inputs["Roughness"].default_value = 0.75
    tc = n.new("ShaderNodeTexCoord")
    sep = n.new("ShaderNodeSeparateXYZ")
    l.new(tc.outputs["Generated"], sep.inputs[0])
    # belly mask: faces that point down (underside of torso, chin) get the belly colour
    geo = n.new("ShaderNodeNewGeometry")
    nsep = n.new("ShaderNodeSeparateXYZ")
    l.new(geo.outputs["Normal"], nsep.inputs[0])
    mr = n.new("ShaderNodeMapRange")
    mr.inputs["From Min"].default_value = -0.55
    mr.inputs["From Max"].default_value = -0.15
    mr.inputs["To Min"].default_value = 1.0
    mr.inputs["To Max"].default_value = 0.0
    l.new(nsep.outputs["Z"], mr.inputs["Value"])
    mix_b = n.new("ShaderNodeMix")
    mix_b.data_type = "RGBA"
    mix_b.inputs["A"].default_value = _srgb_to_lin(base)
    mix_b.inputs["B"].default_value = _srgb_to_lin(belly)
    l.new(mr.outputs["Result"], mix_b.inputs["Factor"])
    out = mix_b.outputs["Result"]
    if stripes:
        wave = n.new("ShaderNodeTexWave")
        wave.wave_type = "BANDS"
        wave.bands_direction = "X"
        wave.inputs["Scale"].default_value = stripe_scale
        wave.inputs["Distortion"].default_value = 6.0
        wave.inputs["Detail"].default_value = 1.5
        l.new(tc.outputs["Generated"], wave.inputs["Vector"])
        ramp = n.new("ShaderNodeValToRGB")
        ramp.color_ramp.interpolation = "CONSTANT"
        ramp.color_ramp.elements[0].position = 0.0
        ramp.color_ramp.elements[0].color = (1, 1, 1, 1)
        ramp.color_ramp.elements[1].position = 0.78
        ramp.color_ramp.elements[1].color = (0, 0, 0, 1)
        l.new(wave.outputs["Fac"], ramp.inputs["Fac"])
        mix_s = n.new("ShaderNodeMix")
        mix_s.data_type = "RGBA"
        mix_s.inputs["B"].default_value = _srgb_to_lin(stripes)
        l.new(out, mix_s.inputs["A"])
        # stripes = ramp black areas -> factor = 1 - ramp
        inv = n.new("ShaderNodeMath")
        inv.operation = "SUBTRACT"
        inv.inputs[0].default_value = 1.0
        l.new(ramp.outputs["Color"], inv.inputs[1])
        l.new(inv.outputs[0], mix_s.inputs["Factor"])
        out = mix_s.outputs["Result"]
    l.new(out, bsdf.inputs["Base Color"])
    return m


# ----------------------------------------------------------------------------- skeleton -> mesh + rig
class Body:
    def __init__(self, name: str):
        self.name = name
        self.points: list[tuple[str, tuple, float, float]] = []
        self.edges: list[tuple[str, str]] = []

    def p(self, name, pos, rx, ry=None, parent=None):
        self.points.append((name, pos, rx, ry if ry is not None else rx))
        if parent:
            self.edges.append((parent, name))
        return self


def _build_rig(body: Body, root: str, fur, decimate: float = 0.5):
    idx = {n: i for i, (n, *_) in enumerate(body.points)}
    me = bpy.data.meshes.new(body.name)
    me.from_pydata([p for _, p, *_ in body.points], [(idx[a], idx[b]) for a, b in body.edges], [])
    ob = bpy.data.objects.new(f"{body.name}_body", me)
    bpy.context.collection.objects.link(ob)
    for o in bpy.context.selected_objects:
        o.select_set(False)
    bpy.context.view_layer.objects.active = ob
    ob.select_set(True)
    skin = ob.modifiers.new("Skin", "SKIN")
    skin.use_smooth_shade = False
    for i, (_, _, rx, ry) in enumerate(body.points):
        me.skin_vertices[0].data[i].radius = (rx, ry)
    me.skin_vertices[0].data[idx[root]].use_root = True
    bpy.ops.object.skin_armature_create(modifier="Skin")
    rig = next(o for o in bpy.context.scene.objects if o.type == "ARMATURE" and o.parent is None
               and o.get("animal") is None)
    rig.name = body.name
    rig["animal"] = body.name
    # bake the organic mesh (weights carry over), then soften + facet it for the low-poly look
    bpy.context.view_layer.objects.active = ob
    bpy.ops.object.modifier_apply(modifier="Skin")
    sub = ob.modifiers.new("Sub", "SUBSURF")
    sub.levels = sub.render_levels = 1
    bpy.ops.object.modifier_apply(modifier="Sub")
    dec = ob.modifiers.new("Dec", "DECIMATE")
    dec.ratio = decimate
    bpy.ops.object.modifier_apply(modifier="Dec")
    arm_mod = next(m for m in ob.modifiers if m.type == "ARMATURE")
    arm_mod.object = rig
    ob.data.materials.append(fur)
    for poly in ob.data.polygons:
        poly.use_smooth = False
    ob.parent = rig
    # bone lookup: point name -> bone whose tail sits on that point
    names = {}
    for b in rig.data.bones:
        tail = Vector(b.tail_local)
        names[min(body.points, key=lambda v: (Vector(v[1]) - tail).length)[0]] = b.name
    rig["bones"] = names
    rig["body"] = ob.name
    return rig, ob


def _driving_bone(rig, loc) -> str | None:
    """Bone with the highest weight on the body vertex closest to `loc` (rest pose)."""
    body = bpy.data.objects[rig["body"]]
    p = Vector(loc)
    v = min(body.data.vertices, key=lambda v: (v.co - p).length_squared)
    if not v.groups:
        return None
    g = max(v.groups, key=lambda g: g.weight)
    return body.vertex_groups[g.group].name


def _snap(rig, loc, scale, sink: float):
    """Move `loc` onto the body surface (closest point), pushed out along the normal so that a
    fraction (1 - sink) of the detail sticks out. Keeps faces on the head instead of floating."""
    body = bpy.data.objects[rig["body"]]
    ok, p, n, _ = body.closest_point_on_mesh(Vector(loc))
    if not ok:
        return loc
    size = min(scale)
    return tuple(p + n * size * (1.0 - 2.0 * sink))


def detail(rig, point: str, loc, scale, color: str, sub: int = 1, rot=(0, 0, 0), shape="ico",
           noise: float = 0.0, snap: float | None = None):
    """Extra mesh (mane, eye, nose, ear...) rigidly attached to the rig.
    snap=0.3 puts it on the body surface with 30% sunk in; None keeps `loc` as given."""
    if snap is not None:
        loc = _snap(rig, loc, scale, snap)
    if shape == "ico":
        bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=sub, radius=1, location=loc)
    elif shape == "cone":
        bpy.ops.mesh.primitive_cone_add(vertices=6, radius1=1, radius2=0, depth=2, location=loc)
    elif shape == "cube":
        bpy.ops.mesh.primitive_cube_add(size=2, location=loc)
    o = bpy.context.active_object
    o.scale = scale
    o.rotation_euler = tuple(R(a) for a in rot)
    bpy.ops.object.transform_apply(location=False, rotation=True, scale=True)
    if noise:
        tex = bpy.data.textures.new(f"n_{o.name}", "CLOUDS")
        tex.noise_scale = 0.3
        d = o.modifiers.new("shag", "DISPLACE")
        d.texture, d.strength = tex, noise
        bpy.ops.object.modifier_apply(modifier="shag")
    o.data.materials.append(flat_material(f"m_{color}", color))
    # follow the bone that moves the skin right under this detail (so it never floats off)
    vg = o.vertex_groups.new(name=_driving_bone(rig, loc) or rig["bones"][point])
    vg.add(list(range(len(o.data.vertices))), 1.0, "REPLACE")
    m = o.modifiers.new("rig", "ARMATURE")
    m.object = rig
    o.parent = rig
    return o


# ----------------------------------------------------------------------------- species
def _cat_body(name: str, s: float = 1.0) -> Body:
    """Big cat skeleton; s scales thickness (tiger slightly heavier)."""
    b = Body(name)
    b.p("chest", (0.42, 0, 1.06), 0.38 * s, 0.42 * s)
    b.p("belly", (-0.2, 0, 1.0), 0.34 * s, 0.33 * s, "chest")
    b.p("hips", (-0.75, 0, 1.02), 0.31 * s, 0.32 * s, "belly")
    b.p("neck", (0.78, 0, 1.32), 0.28 * s, 0.29 * s, "chest")
    b.p("head", (1.08, 0, 1.5), 0.31, 0.32, "neck")
    b.p("muzzle", (1.4, 0, 1.42), 0.16, 0.18, "head")
    b.p("jaw", (1.34, 0, 1.3), 0.11, 0.14, "head")
    for side, y in (("l", 0.2), ("r", -0.2)):
        b.p(f"f{side}_sh", (0.45, y, 0.84), 0.16 * s, 0.14, "chest")
        b.p(f"f{side}_el", (0.52, y * 1.1, 0.46), 0.1 * s, 0.1, f"f{side}_sh")
        b.p(f"f{side}_wr", (0.5, y * 1.1, 0.14), 0.085, 0.085, f"f{side}_el")
        b.p(f"f{side}_paw", (0.58, y * 1.1, 0.06), 0.11, 0.07, f"f{side}_wr")
        b.p(f"b{side}_hip", (-0.82, y, 0.86), 0.2 * s, 0.17, "hips")
        b.p(f"b{side}_knee", (-0.6, y * 1.1, 0.5), 0.12 * s, 0.11, f"b{side}_hip")
        b.p(f"b{side}_hock", (-0.88, y * 1.1, 0.24), 0.075, 0.075, f"b{side}_knee")
        b.p(f"b{side}_paw", (-0.78, y * 1.1, 0.06), 0.1, 0.07, f"b{side}_hock")
    b.p("t1", (-1.1, 0, 1.08), 0.07, 0.07, "hips")
    b.p("t2", (-1.45, 0, 0.92), 0.055, 0.055, "t1")
    b.p("t3", (-1.75, 0, 0.7), 0.045, 0.045, "t2")
    b.p("t4", (-1.92, 0, 0.5), 0.04, 0.04, "t3")
    return b


def _cat_face(rig, ear: str, inner_ear: str, nose: str, muzzle_col: str, eye: str = "#C8901E"):
    detail(rig, "muzzle", (1.38, 0, 1.36), (0.1, 0.12, 0.08), muzzle_col, sub=2, snap=0.55)
    detail(rig, "muzzle", (1.55, 0, 1.46), (0.04, 0.06, 0.035), nose, snap=0.35)
    detail(rig, "jaw", (1.33, 0, 1.22), (0.08, 0.09, 0.04), muzzle_col, snap=0.5)
    for s in (-1, 1):
        e = (1.3, s * 0.15, 1.58)
        detail(rig, "head", e, (0.034, 0.034, 0.028), eye, snap=0.45)                    # iris
        detail(rig, "head", (1.34, s * 0.15, 1.58), (0.016, 0.016, 0.022), "#0D0A06", snap=0.2)  # pupil
        detail(rig, "head", (1.28, s * 0.14, 1.66), (0.07, 0.03, 0.015), "#3A2410",     # brow
               rot=(0, -12, 0), snap=0.5)
        detail(rig, "head", (1.02, s * 0.16, 1.75), (0.08, 0.04, 0.09), ear, rot=(s * 15, 0, 0), snap=0.35)
        detail(rig, "head", (1.04, s * 0.17, 1.75), (0.045, 0.02, 0.055), inner_ear, snap=0.1)


def lion():
    rig, _ = _build_rig(_cat_body("lion"), "chest",
                        fur_material("lion_fur", "#D6A04A", "#F0D9A8", belly_height=0.36))
    # shaggy mane: big noisy mass + layered tufts around head and neck
    detail(rig, "neck", (0.86, 0, 1.45), (0.34, 0.42, 0.48), "#8A4F1D", sub=3, noise=0.14)
    for i in range(9):
        a = R(i * 360 / 9)
        detail(rig, "neck", (0.95, 0.34 * math.cos(a), 1.48 + 0.36 * math.sin(a)),
               (0.17, 0.12, 0.17), ("#7A431A", "#9A5A24")[i % 2], sub=1, noise=0.05)
    detail(rig, "chest", (0.62, 0, 1.05), (0.25, 0.3, 0.32), "#8A4F1D", sub=2, noise=0.1)   # chest mane
    detail(rig, "t4", (-1.97, 0, 0.44), (0.11, 0.1, 0.13), "#6B3A16", sub=2, noise=0.04)   # tail tuft
    _cat_face(rig, "#C08A3C", "#8A5A2A", "#3A2418", "#F0D9A8")
    return rig


def tiger():
    rig, _ = _build_rig(_cat_body("tiger", 1.06), "chest",
                        fur_material("tiger_fur", "#E8742A", "#F6EEDC", stripes="#1C1410",
                                     stripe_scale=11.0, belly_height=0.33))
    detail(rig, "t4", (-1.95, 0, 0.47), (0.06, 0.06, 0.07), "#1C1410")                    # black tail tip
    _cat_face(rig, "#E8742A", "#1C1410", "#C0706A", "#F6EEDC", eye="#D9B23A")
    return rig


BUILDERS = {"lion": lion, "tiger": tiger}


def build(species: str):
    return BUILDERS[species]()


# ----------------------------------------------------------------------------- posing
def bend(rig, point: str, deg: float, axis: str = "Y"):
    """Rotate the bone ending at `point` around its head (rig space). +Y bends a downward leg backward."""
    pb = rig.pose.bones[rig["bones"][point]]
    h = Vector(pb.head)
    pb.matrix = Matrix.Translation(h) @ Matrix.Rotation(R(deg), 4, axis) @ Matrix.Translation(-h) @ pb.matrix
    bpy.context.view_layer.update()


def reset_pose(rig):
    for pb in rig.pose.bones:
        pb.matrix_basis = Matrix.Identity(4)
    bpy.context.view_layer.update()


POSES = {
    "stand": [],
    # mid-air: front legs reach forward, hind legs push back, tail streams up
    "pounce": [("chest", -12), *[(f"f{s}_el", -60) for s in "lr"], *[(f"f{s}_paw", -30) for s in "lr"],
               *[(f"b{s}_knee", 40) for s in "lr"], *[(f"b{s}_hock", 30) for s in "lr"],
               ("t1", 35), ("neck", 10)],
    # rearing paw swipe: body up, one paw raised high, jaw open
    "swipe": [("_rear", 32), ("neck", 30), ("head", 10), ("fl_el", -120), ("fl_wr", -45), ("fr_el", -45),
              ("jaw", 32), ("t1", 25), *[(f"b{s}_knee", -10) for s in "lr"]],
    # roar: head low and forward, jaw wide
    "roar": [("neck", 12), ("head", 10), ("jaw", 40), *[(f"f{s}_el", -15) for s in "lr"], ("t1", 25)],
}


HIND_PAW_X = -0.78


def pose(rig, name: str):
    """Apply a named pose. '_rear' pitches the whole body up around the hind paws (stays grounded)."""
    reset_pose(rig)
    rig["rear"] = 0.0
    for point, deg in POSES[name]:
        if point == "_rear":
            rig["rear"] = deg
        else:
            bend(rig, point, deg)
    if rig["rear"]:
        # rotate every root bone around the hind-paw contact point (rig space, about Y)
        piv = Vector((HIND_PAW_X, 0, 0.06))
        rot = Matrix.Translation(piv) @ Matrix.Rotation(R(-rig["rear"]), 4, "Y") @ Matrix.Translation(-piv)
        for pb in rig.pose.bones:
            if pb.parent is None:
                pb.matrix = rot @ pb.matrix
        bpy.context.view_layer.update()
