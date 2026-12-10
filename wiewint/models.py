"""Load the downloaded Sketchfab models (assets.py) into a Blender scene.

load_animal(species) -> Animal: a pivot empty (position + facing), a tilt empty
(for falling over), the armature and its actions. The model is scaled to its
real height and stands on z = 0 at the pivot.
"""
from __future__ import annotations

import math

import bpy
from mathutils import Vector

import assets


def _import(path) -> list:
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(path))
    return [o for o in bpy.data.objects if o not in before]


def _hide_helpers(objs):
    """glTF imports an icosphere used as bone display shape; keep it out of renders."""
    for o in objs:
        if o.type == "MESH" and o.name.startswith("Icosphere"):
            o.hide_render = True
            o.hide_set(True)


def _bounds(objs) -> tuple[Vector, Vector]:
    dg = bpy.context.evaluated_depsgraph_get()
    mn, mx = Vector((1e9,) * 3), Vector((-1e9,) * 3)
    for o in objs:
        if o.type != "MESH" or o.hide_render:
            continue
        ev = o.evaluated_get(dg)
        me = ev.to_mesh()
        for v in me.vertices:
            w = ev.matrix_world @ v.co
            mn = Vector(map(min, mn, w))
            mx = Vector(map(max, mx, w))
        ev.to_mesh_clear()
    return mn, mx


def set_action(arm, name: str):
    act = bpy.data.actions.get(name)
    if arm is None or act is None:
        return
    ad = arm.animation_data or arm.animation_data_create()
    ad.action = act
    if act.slots:
        ad.action_slot = act.slots[0]


def remove_root_motion(arm, actions):
    """Game animations often move the root forward (root motion). We place the animals ourselves,
    so remove the linear drift of the top bones' and the armature's location; bobbing stays."""
    if arm is None:
        return
    top = {b.name for b in arm.data.bones if b.parent is None or b.parent.parent is None}
    paths = {f'pose.bones["{n}"].location' for n in top} | {"location"}
    for act in actions:
        for layer in act.layers:
            for strip in layer.strips:
                for cb in strip.channelbags:
                    for fc in cb.fcurves:
                        if fc.data_path not in paths or len(fc.keyframe_points) < 2:
                            continue
                        kps = fc.keyframe_points
                        x0, x1 = kps[0].co.x, kps[-1].co.x
                        drift = kps[-1].co.y - kps[0].co.y
                        if x1 <= x0 or abs(drift) < 1e-4:
                            continue
                        for kp in kps:
                            d = drift * (kp.co.x - x0) / (x1 - x0)
                            kp.co.y -= d
                            kp.handle_left.y -= d
                            kp.handle_right.y -= d


class Animal:
    def __init__(self, species: str, pivot, tilt, arm, objs, actions):
        self.species, self.pivot, self.tilt, self.arm, self.objs = species, pivot, tilt, arm, objs
        self.actions = actions              # names of this model's actions

    def has(self, action: str) -> bool:
        return action in self.actions


def load_animal(species: str, x=0.0, y=0.0, yaw_deg=0.0) -> Animal:
    uid, author, title, action, height = assets.MODELS[species]
    before_actions = set(bpy.data.actions)
    objs = _import(assets.fetch(species))
    actions = [a.name for a in bpy.data.actions if a not in before_actions]
    _hide_helpers(objs)
    arm = next((o for o in objs if o.type == "ARMATURE"), None)
    remove_root_motion(arm, [bpy.data.actions[n] for n in actions])
    set_action(arm, action)
    bpy.context.scene.frame_set(0)
    sc = bpy.context.scene.collection
    root = bpy.data.objects.new(f"{species}_root", None)
    tilt = bpy.data.objects.new(f"{species}_tilt", None)
    pivot = bpy.data.objects.new(f"{species}_pivot", None)
    for o in (root, tilt, pivot):
        sc.objects.link(o)
    for o in objs:
        if o.parent is None:
            o.parent = root
    bpy.context.view_layer.update()
    mn, mx = _bounds(objs)
    s = height / (mx.z - mn.z)
    c = (mn + mx) / 2
    root.scale = (s, s, s)
    root.parent, tilt.parent = tilt, pivot
    mid = height * 0.45                     # tilt pivot inside the body: rolling over keeps it above ground
    tilt.location = (0, 0, mid)
    root.location = (-c.x * s, -c.y * s, -mn.z * s - mid)
    pivot.location = (x, y, 0)
    pivot.rotation_euler = (0, 0, math.radians(yaw_deg))   # models face -y (towards the camera)
    animal = Animal(species, pivot, tilt, arm, objs, actions)
    animal.width = (mx.x - mn.x) * s
    animal.height, animal.mid = height, mid
    animal.length = (mx.y - mn.y) * s             # models face -y: y extent is nose-to-tail
    animal.collection = None
    return animal


def tree_collection(name: str, height: float | None = None):
    """Import a scenery model once into a hidden collection, for instancing."""
    uid, author, title, h = assets.PROPS[name]
    objs = _import(assets.fetch(name))
    _hide_helpers(objs)
    for o in objs:                                    # far-away trees: their shadows cost 2x render time
        o.visible_shadow = False
    coll = bpy.data.collections.new(f"prop_{name}")
    for o in objs:
        for c in o.users_collection:
            c.objects.unlink(o)
        coll.objects.link(o)
    root = bpy.data.objects.new(f"{name}_root", None)
    coll.objects.link(root)
    for o in objs:
        if o.parent is None:
            o.parent = root
    bpy.context.view_layer.update()
    mn, mx = Vector((1e9,) * 3), Vector((-1e9,) * 3)
    for o in objs:
        if o.type == "MESH" and not o.hide_render:
            for corner in o.bound_box:
                w = o.matrix_world @ Vector(corner)
                mn, mx = Vector(map(min, mn, w)), Vector(map(max, mx, w))
    s = (height or h) / (mx.z - mn.z)
    c = (mn + mx) / 2
    root.scale = (s, s, s)
    root.location = (-c.x * s, -c.y * s, -mn.z * s)
    for m in bpy.data.materials:                      # leaf cards: cut out by alpha, not white squares
        if hasattr(m, "surface_render_method"):
            m.surface_render_method = "DITHERED"
    return coll


def place_instance(coll, x, y, z, scale=1.0, yaw=0.0):
    ob = bpy.data.objects.new(coll.name + "_inst", None)
    ob.instance_type = "COLLECTION"
    ob.instance_collection = coll
    ob.location = (x, y, z)
    ob.scale = (scale,) * 3
    ob.rotation_euler.z = yaw
    bpy.context.scene.collection.objects.link(ob)
    return ob
