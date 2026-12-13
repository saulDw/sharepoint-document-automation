"""Naturalistic outdoor arena: rolling meadow with dense grass, tree line, sky, haze, birds.

    build_meadow(seed=1)   # ground at z = 0 around the origin (the fight area stays flat)
"""
from __future__ import annotations

import math
import random

import bpy
from mathutils import Vector

from animals3d import flat_material, _srgb_to_lin

R = math.radians


def _hill_height(x: float, y: float) -> float:
    """Flat fight area near the origin, rising hills towards the back and sides."""
    d = math.hypot(x, y * 0.6)
    rise = max(0.0, d - 6.0) * 0.12
    return rise + 0.9 * math.sin(x * 0.11) * math.cos(y * 0.07) * min(1.0, d / 12)


def _patch(size: float, res: int, offset_y: float = 0.0):
    bpy.ops.mesh.primitive_grid_add(x_subdivisions=res, y_subdivisions=res, size=size,
                                    location=(0, offset_y, 0))
    g = bpy.context.active_object
    bpy.ops.object.transform_apply(location=True)
    for v in g.data.vertices:
        v.co.z = _hill_height(v.co.x, v.co.y) + 0.01
    g.data.update()
    return g


def _ground(size: float = 120, res: int = 120):
    bpy.ops.mesh.primitive_grid_add(x_subdivisions=res, y_subdivisions=res, size=size)
    g = bpy.context.active_object
    g.name = "ground"
    for v in g.data.vertices:
        v.co.z = _hill_height(v.co.x, v.co.y)
    g.data.update()
    m = bpy.data.materials.new("ground_mat")
    m.use_nodes = True
    nt = m.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    bsdf.inputs["Roughness"].default_value = 0.95
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 0.35
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].color = _srgb_to_lin("#5C5A2A")   # dry earth/grass
    ramp.color_ramp.elements[1].color = _srgb_to_lin("#7E8B34")   # green
    nt.links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    g.data.materials.append(m)
    return g


def _blade():
    """One curved, tapered grass blade (instanced thousands of times)."""
    verts, faces = [], []
    seg = 4
    for i in range(seg + 1):
        t = i / seg
        w = 0.035 * (1 - t)
        bend = 0.12 * t * t
        verts += [(-w, bend, t), (w, bend, t)]
    for i in range(seg):
        a = 2 * i
        faces.append((a, a + 1, a + 3, a + 2))
    me = bpy.data.meshes.new("blade")
    me.from_pydata(verts, [], faces)
    ob = bpy.data.objects.new("blade", me)
    bpy.context.collection.objects.link(ob)
    m = bpy.data.materials.new("blade_mat")
    m.use_nodes = True
    nt = m.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    bsdf.inputs["Roughness"].default_value = 0.6
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].color = _srgb_to_lin("#2E4A16")    # dark base
    ramp.color_ramp.elements[1].color = _srgb_to_lin("#9DB34A")    # sunlit tip
    nt.links.new(tc.outputs["Generated"], sep.inputs[0])
    nt.links.new(sep.outputs["Z"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    ob.data.materials.append(m)
    ob.hide_render = True
    ob.location = (0, 0, -50)
    return ob


def _grass(ground, blade, count: int, seed: int):
    ps = ground.modifiers.new("grass", "PARTICLE_SYSTEM").particle_system
    st = ps.settings
    st.type = "HAIR"
    st.count = count
    st.hair_length = 1.0
    st.render_type = "OBJECT"
    st.instance_object = blade
    st.particle_size = 0.55
    st.size_random = 0.6
    st.use_advanced_hair = True
    st.use_rotations = True
    st.rotation_mode = "NOR"
    st.phase_factor_random = 2.0
    st.rotation_factor_random = 0.25
    ps.seed = seed
    st.display_percentage = 5
    if ground.name != "ground":
        ground.show_instancer_for_render = False        # patch itself invisible, only its grass


def _tree(x, y, h, rnd):
    z0 = _hill_height(x, y)
    bark = flat_material("bark", "#4A3A2A")
    leaf = flat_material(rnd.choice(["leaf_a", "leaf_b"]), rnd.choice(["#3F5E2A", "#55703A"]))
    bpy.ops.mesh.primitive_cylinder_add(vertices=6, radius=0.12 * h / 6, depth=h, location=(x, y, z0 + h / 2))
    bpy.context.active_object.data.materials.append(bark)
    for k in range(4):                                           # stacked pine-ish canopy
        r = (1.1 - k * 0.22) * h / 6
        bpy.ops.mesh.primitive_cone_add(vertices=7, radius1=r, radius2=0, depth=h * 0.35,
                                        location=(x, y, z0 + h * (0.45 + k * 0.15)))
        o = bpy.context.active_object
        o.rotation_euler.z = rnd.random() * 6
        o.data.materials.append(leaf)


def _trees(n: int, rnd):
    for _ in range(n):
        a = rnd.uniform(R(20), R(160))                           # behind the fight (camera at -y)
        d = rnd.uniform(18, 45)
        _tree(d * math.cos(a), d * math.sin(a), rnd.uniform(5, 9), rnd)


def _model_trees(n: int, rnd) -> bool:
    """Scatter real tree models (Sketchfab, CC BY) behind the fight. False if none are available."""
    try:
        import models
        colls = [models.tree_collection(k) for k in ("acacia", "acacia_big", "tree", "tree_small")]
    except Exception as e:                       # no token / offline: fall back to procedural trees
        print("model trees unavailable:", e)
        return False
    for i in range(n):
        a = rnd.uniform(R(25), R(155))
        d = rnd.uniform(24, 60)
        x, y = d * math.cos(a), d * math.sin(a)
        coll = colls[i % len(colls)]
        models.place_instance(coll, x, y, _hill_height(x, y) - 0.1, rnd.uniform(0.8, 1.25), rnd.uniform(0, 6.3))
    return True


def _birds(n: int, rnd):
    mat = flat_material("bird", "#1A1A1A")
    for _ in range(n):
        x, y, z = rnd.uniform(-8, 8), rnd.uniform(15, 30), rnd.uniform(7, 12)
        me = bpy.data.meshes.new("bird")
        me.from_pydata([(-0.35, 0, 0.12), (0, 0, 0), (0.35, 0, 0.12), (0, 0.05, -0.03)], [],
                       [(0, 1, 3), (1, 2, 3)])
        ob = bpy.data.objects.new("bird", me)
        ob.location = (x, y, z)
        ob.data.materials.append(mat)
        bpy.context.collection.objects.link(ob)


def _sky_and_haze(sun_elev: float = 22, haze: bool = False):
    w = bpy.data.worlds.new("sky")
    w.use_nodes = True
    nt = w.node_tree
    bg = nt.nodes["Background"]
    # vertical gradient sky (bright hazy horizon -> blue-grey top); robust on every Blender build
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = _srgb_to_lin("#DCE3E6")
    ramp.color_ramp.elements[1].position = 0.45
    ramp.color_ramp.elements[1].color = _srgb_to_lin("#7E95A8")
    nt.links.new(tc.outputs["Generated"], sep.inputs[0])
    nt.links.new(sep.outputs["Z"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bg.inputs["Color"])
    bg.inputs["Strength"].default_value = 1.0
    # atmospheric haze for depth
    vol = nt.nodes.new("ShaderNodeVolumePrincipled")
    vol.inputs["Density"].default_value = 0.012
    vol.inputs["Color"].default_value = _srgb_to_lin("#C9D3D8")
    if haze:  # world volume is very slow/dark on CPU-only Eevee; off by default
        nt.links.new(vol.outputs[0], nt.nodes["World Output"].inputs["Volume"])
    bpy.context.scene.world = w

    sun = bpy.data.lights.new("sun", "SUN")
    sun.energy = 4.5
    sun.angle = R(3)
    sun.color = (1.0, 0.90, 0.76)              # warm late-afternoon light
    so = bpy.data.objects.new("sun", sun)
    so.rotation_euler = (R(90 - sun_elev), 0, R(140))
    bpy.context.collection.objects.link(so)


def build_meadow(seed: int = 1, grass_near: int = 140000, grass_far: int = 60000, trees: int = 45,
                 birds: int = 5, model_trees: bool = True):
    rnd = random.Random(seed)
    g = _ground()
    blade = _blade()
    _grass(_patch(34, 68, offset_y=8), blade, grass_near, seed)       # dense around the fight
    _grass(g, blade, grass_far, seed + 1)                               # sparse on the hills
    if not (model_trees and _model_trees(max(8, trees // 2), rnd)):
        _trees(trees, rnd)
    _birds(birds, rnd)
    _sky_and_haze()
    return g


def perspective_camera(loc=(0, -9.5, 1.6), target=(0, 0, 1.0), lens: float = 30):
    cam = bpy.data.cameras.new("cam")
    cam.lens = lens
    cam.sensor_fit = "VERTICAL"
    cam.clip_end = 300
    ob = bpy.data.objects.new("cam", cam)
    ob.location = loc
    d = Vector(target) - Vector(loc)
    ob.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
    bpy.context.collection.objects.link(ob)
    bpy.context.scene.camera = ob
    return ob
