"""Shared kit for the illatio film: units, materials, basic shapes and rendering. Everything is made in code.

1 Blender unit = 10 cm, so use MM and CM for real sizes. Z is up. No downloads, no stock models, no photo textures.
"""
import ctypes
import fcntl
import hashlib
import math
import os
import random
import sys
import time

import bmesh
import bpy
import numpy as np
from mathutils import Euler, Matrix, Vector

CM = 0.1
MM = 0.01
# Frames, tests and drawn textures go here, outside the repository.
WORK = os.environ.get("FILM_WORK", os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "film-work"))
# How many light paths the GPU follows at once. Left alone, Blender takes several GB for it; this is hardly slower.
os.environ.setdefault("CYCLES_CONCURRENT_STATES_MAX", str(2**20))
FONTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "node_modules/@fontsource-variable")


def drawn_by(module):
    """Where a module keeps the textures it draws. The folder goes by its code: what older code drew is never taken for new."""
    with open(module, "rb") as code:
        return os.path.join(WORK, os.path.basename(module)[:-3], "textures", hashlib.md5(code.read()).hexdigest()[:8])

# --------------------------------------------------------------------------------------------- scene

def reset():
    """An empty scene in our units, rendering with Cycles on the GPU."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    s = bpy.context.scene
    s.unit_settings.system = "METRIC"
    s.unit_settings.scale_length = 0.1
    bpy.ops.preferences.addon_enable(module="cycles")
    prefs = bpy.context.preferences.addons["cycles"].preferences
    offered = [t[0] for t in prefs.get_device_types(bpy.context)]
    kind = next((t for t in ("METAL", "OPTIX", "CUDA", "HIP", "ONEAPI") if t in offered), "NONE")
    prefs.compute_device_type = kind
    prefs.get_devices()
    for d in prefs.devices:
        d.use = d.type == kind
    # Kernels specialised per scene render a little faster but take minutes to compile each time the scene changes.
    prefs.kernel_optimization_level = os.environ.get("FILM_KERNELS", "OFF")
    s.render.engine = "CYCLES"
    c = s.cycles
    c.device = os.environ.get("FILM_DEVICE", "GPU")
    c.use_adaptive_sampling = False
    c.use_auto_tile = False                                  # tiles go through the disk, which doubles the time of a 4K frame
    c.use_denoising = False                                  # see denoise()
    s.view_layers[0].cycles.denoising_store_passes = True
    c.max_bounces = 8
    c.diffuse_bounces = 3
    c.glossy_bounces = 4
    c.transmission_bounces = 8
    c.transparent_max_bounces = 16
    c.caustics_reflective = False
    c.caustics_refractive = False
    c.sample_clamp_indirect = 6
    c.blur_glossy = 0.5
    s.render.use_persistent_data = True
    s.view_settings.view_transform = "AgX"
    s.view_settings.look = "AgX - Medium High Contrast"
    _materials.clear()
    _meshes.clear()
    return s


def collection(name, parent=None):
    col = bpy.data.collections.new(name)
    (parent or bpy.context.scene.collection).children.link(col)
    return col


def put(obj, col=None, parent=None, loc=None, rot=None, scale=None):
    """Links an object, then places it. rot is in degrees. Location is in the parent's space."""
    if not obj.users_collection:
        (col or bpy.context.scene.collection).objects.link(obj)
    if parent is not None:
        obj.parent = parent
    if loc is not None:
        obj.location = loc
    if rot is not None:
        obj.rotation_euler = [math.radians(a) for a in rot]
    if scale is not None:
        obj.scale = (scale,) * 3 if isinstance(scale, (int, float)) else scale
    return obj


def pivot(name, col=None, parent=None, loc=(0, 0, 0), rot=(0, 0, 0)):
    """An empty that carries a sub-assembly, so the film can move it as one."""
    e = bpy.data.objects.new(name, None)
    e.empty_display_size = 0.1
    return put(e, col, parent, loc, rot)


# ----------------------------------------------------------------------------------------- materials
_materials = {}


def material(name, build):
    """Makes a node material once. build(nodes, links, bsdf, mat) fills it in."""
    if name in _materials:
        return _materials[name]
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    n, l = m.node_tree.nodes, m.node_tree.links
    b = next(x for x in n if x.type == "BSDF_PRINCIPLED")
    build(n, l, b, m)
    _materials[name] = m
    return m


def setp(bsdf, **values):
    """setp(b, base=(r,g,b), rough=.4, metal=1, spec=.5, coat=.3, coat_rough=.1, trans=1, ior=1.45, emit=(r,g,b), power=5)"""
    names = dict(base="Base Color", rough="Roughness", metal="Metallic", spec="Specular IOR Level", coat="Coat Weight",
                 coat_rough="Coat Roughness", trans="Transmission Weight", ior="IOR", emit="Emission Color",
                 power="Emission Strength", aniso="Anisotropic", sheen="Sheen Weight", alpha="Alpha",
                 film="Thin Film Thickness", film_ior="Thin Film IOR", sss="Subsurface Weight")
    for k, v in values.items():
        i = bsdf.inputs[names[k]]
        i.default_value = (*v, 1) if isinstance(v, (tuple, list)) and len(v) == 3 and i.type == "RGBA" else v


def _coords(n, l, scale=1.0, mode="Object"):
    c = n.new("ShaderNodeTexCoord")
    m = n.new("ShaderNodeMapping")
    m.inputs["Scale"].default_value = scale if isinstance(scale, (tuple, list)) else (scale,) * 3
    l.new(c.outputs[mode], m.inputs["Vector"])
    return m.outputs["Vector"]


def _noise(n, l, vec, scale, detail=4, rough=0.55):
    t = n.new("ShaderNodeTexNoise")
    t.inputs["Scale"].default_value = scale
    t.inputs["Detail"].default_value = detail
    t.inputs["Roughness"].default_value = rough
    l.new(vec, t.inputs["Vector"])
    return t.outputs[0]


def _range(n, l, value, lo, hi, a=0.3, b=0.7):
    r = n.new("ShaderNodeMapRange")
    for key, v in (("From Min", a), ("From Max", b), ("To Min", lo), ("To Max", hi)):
        r.inputs[key].default_value = v
    l.new(value, r.inputs["Value"])
    return r.outputs["Result"]


def _bump(n, l, b, height, strength=0.1, distance=0.002):
    u = n.new("ShaderNodeBump")
    u.inputs["Strength"].default_value = strength
    u.inputs["Distance"].default_value = distance
    l.new(height, u.inputs["Height"])
    l.new(u.outputs["Normal"], b.inputs["Normal"])


def wear(n, l, b, rough, spread=0.12, scale=2.5):
    """Nothing in a real room is evenly shiny: large soft smudges plus fine grain in the roughness."""
    v = _coords(n, l)
    big = _noise(n, l, v, scale, 5)
    fine = _noise(n, l, v, scale * 22, 3)
    mix = n.new("ShaderNodeMath")
    mix.operation = "MULTIPLY_ADD"
    l.new(fine, mix.inputs[0])
    mix.inputs[1].default_value = 0.35
    l.new(big, mix.inputs[2])
    l.new(_range(n, l, mix.outputs[0], rough - spread, rough + spread, 0.45, 0.95), b.inputs["Roughness"])
    return v


def powder_steel(shade=0.018):
    """Fine-textured powder coat, as on a PC case."""
    def build(n, l, b, m):
        setp(b, base=(shade, shade * 1.03, shade * 1.02), rough=0.55, spec=0.45)
        v = wear(n, l, b, 0.52, 0.08)
        _bump(n, l, b, _noise(n, l, v, 260, 2), 0.22, 0.004)
    return material(f"powder_{shade}", build)


def plastic(shade=0.02, rough=0.42, name=None):
    def build(n, l, b, m):
        setp(b, base=(shade, shade, shade * 1.02), rough=rough, spec=0.5)
        v = wear(n, l, b, rough, 0.09)
        _bump(n, l, b, _noise(n, l, v, 420, 2), 0.06, 0.002)
    return material(name or f"plastic_{shade}_{rough}", build)


def anodized(color=(0.03, 0.032, 0.033), rough=0.34, brushed=False, name=None):
    """Bead-blasted or brushed anodised aluminium."""
    def build(n, l, b, m):
        setp(b, base=color, metal=1, rough=rough)
        v = wear(n, l, b, rough, 0.07)
        if brushed:
            _bump(n, l, b, _noise(n, l, _coords(n, l, (3, 420, 420)), 1, 2), 0.05, 0.002)
        else:
            _bump(n, l, b, _noise(n, l, v, 700, 2), 0.05, 0.001)
    return material(name or f"anodized_{color}_{rough}_{brushed}", build)


def metal(kind="nickel"):
    colors = dict(nickel=((0.62, 0.60, 0.57), 0.22), copper=((0.80, 0.36, 0.20), 0.26), gold=((0.94, 0.66, 0.24), 0.24),
                  aluminium=((0.72, 0.73, 0.74), 0.32), steel=((0.45, 0.45, 0.46), 0.3), solder=((0.66, 0.67, 0.68), 0.35))
    def build(n, l, b, m):
        c, r = colors[kind]
        setp(b, base=c, metal=1, rough=r)
        wear(n, l, b, r, 0.09, 4)
    return material(f"metal_{kind}", build)


def epoxy(shade=0.012):
    """Moulded chip package: matte, faintly speckled."""
    def build(n, l, b, m):
        setp(b, base=(shade, shade, shade * 1.05), rough=0.6, spec=0.4)
        v = wear(n, l, b, 0.6, 0.07, 6)
        _bump(n, l, b, _noise(n, l, v, 900, 2), 0.12, 0.001)
    return material(f"epoxy_{shade}", build)


def ceramic(color=(0.42, 0.31, 0.20)):
    return material(f"ceramic_{color}", lambda n, l, b, m: setp(b, base=color, rough=0.45, spec=0.5))


def rubber():
    return material("rubber", lambda n, l, b, m: setp(b, base=(0.011, 0.011, 0.012), rough=0.8, spec=0.25))


def ink(color=(0.62, 0.63, 0.60)):
    """Silkscreen and laser marking."""
    return material(f"ink_{color}", lambda n, l, b, m: setp(b, base=color, rough=0.7, spec=0.2))


def glass(tint=(0.86, 0.88, 0.87), rough=0.0):
    """Tempered glass that lets light through without costing a caustic."""
    def build(n, l, b, m):
        setp(b, base=tint, rough=rough, trans=1, ior=1.5)
        path = n.new("ShaderNodeLightPath")
        clear = n.new("ShaderNodeBsdfTransparent")
        clear.inputs[0].default_value = (*tint, 1)
        mix = n.new("ShaderNodeMixShader")
        out = next(x for x in n if x.type == "OUTPUT_MATERIAL")
        l.new(path.outputs["Is Shadow Ray"], mix.inputs[0])
        l.new(b.outputs[0], mix.inputs[1])
        l.new(clear.outputs[0], mix.inputs[2])
        l.new(mix.outputs[0], out.inputs["Surface"])
    return material(f"glass_{tint}_{rough}", build)


def glow(color=(1.0, 0.145, 0.0098), power=20.0, name=None):
    """A plain light source. The default colour is the site's signal orange, #ff6a1f, in linear light."""
    return material(name or f"glow_{color}_{power}", lambda n, l, b, m: setp(b, base=(0, 0, 0), emit=color, power=power))


def cell_material(name="cell", base=(0.02, 0.021, 0.022), rough=0.3, metallic=0.0, gain=1.0):
    """One expert. Light it per object: obj.color = (r, g, b, power). Power 0 is asleep."""
    def build(n, l, b, m):
        setp(b, base=base, rough=rough, metal=metallic)
        info = n.new("ShaderNodeObjectInfo")
        l.new(info.outputs["Color"], b.inputs["Emission Color"])
        k = n.new("ShaderNodeMath")
        k.operation = "MULTIPLY"
        l.new(info.outputs["Alpha"], k.inputs[0])
        k.inputs[1].default_value = gain
        l.new(k.outputs[0], b.inputs["Emission Strength"])
    return material(name, build)


# -------------------------------------------------------------------------------------------- shapes
_meshes = {}


def _object(name, mesh, mat, col, parent, loc, rot):
    o = bpy.data.objects.new(name, mesh)
    if mat is not None and not mesh.materials:
        mesh.materials.append(mat)
    return put(o, col, parent, loc, rot)


def _finish(bm, name, smooth=True, angle=40):
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    if smooth:
        me.shade_smooth()
        me.set_sharp_from_angle(angle=math.radians(angle))
    return me


def box(name, size, mat, loc=(0, 0, 0), rot=(0, 0, 0), bevel=0.4 * MM, seg=2, col=None, parent=None):
    """A box centred on loc with softened edges: a perfectly sharp edge never catches light, and looks fake."""
    key = ("box", tuple(round(s, 6) for s in size), bevel, seg, mat.name if mat else "")
    if key not in _meshes:
        bm = bmesh.new()
        bmesh.ops.create_cube(bm, size=1)
        bmesh.ops.scale(bm, vec=size, verts=bm.verts)
        if bevel:
            bmesh.ops.bevel(bm, geom=bm.edges[:], offset=min(bevel, min(size) * 0.49), segments=seg, profile=0.5, affect="EDGES")
        _meshes[key] = _finish(bm, name)
    return _object(name, _meshes[key], mat, col, parent, loc, rot)


def cylinder(name, radius, depth, mat, loc=(0, 0, 0), rot=(0, 0, 0), verts=48, bevel=0.3 * MM, radius2=None, col=None, parent=None):
    """Along Z, centred on loc."""
    key = ("cyl", round(radius, 6), round(depth, 6), verts, bevel, radius2, mat.name if mat else "")
    if key not in _meshes:
        bm = bmesh.new()
        bmesh.ops.create_cone(bm, cap_ends=True, segments=verts, radius1=radius, radius2=radius if radius2 is None else radius2, depth=depth)
        if bevel:
            rim = [e for e in bm.edges if e.is_manifold and e.calc_face_angle(0) > math.radians(50)]
            bmesh.ops.bevel(bm, geom=rim, offset=min(bevel, depth * 0.45, radius * 0.45), segments=2, profile=0.5, affect="EDGES")
        _meshes[key] = _finish(bm, name)
    return _object(name, _meshes[key], mat, col, parent, loc, rot)


def prism(name, outline, depth, mat, loc=(0, 0, 0), rot=(0, 0, 0), bevel=0.4 * MM, holes=(), col=None, parent=None):
    """Extrudes a 2D outline [(x, y), ...] along Z, centred in depth. holes are more outlines, cut right through."""
    from mathutils.geometry import tessellate_polygon
    bm = bmesh.new()
    loops = [list(outline)] + [list(h) for h in holes]
    flat = [Vector((x, y, 0)) for lp in loops for x, y in lp]
    tris = tessellate_polygon([[Vector((x, y, 0)) for x, y in lp] for lp in loops])
    top = [bm.verts.new((v.x, v.y, depth / 2)) for v in flat]
    low = [bm.verts.new((v.x, v.y, -depth / 2)) for v in flat]
    for a, b, c in tris:
        up = (flat[b] - flat[a]).cross(flat[c] - flat[a]).z > 0
        bm.faces.new([top[i] for i in ((a, b, c) if up else (a, c, b))])
        bm.faces.new([low[i] for i in ((a, c, b) if up else (a, b, c))])
    o = 0
    for lp in loops:
        n = len(lp)
        for i in range(n):
            j = (i + 1) % n
            bm.faces.new((top[o + i], top[o + j], low[o + j], low[o + i]))
        o += n
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bmesh.ops.dissolve_limit(bm, angle_limit=0.001, verts=bm.verts[:], edges=bm.edges[:])
    if bevel:
        rim = [e for e in bm.edges if len(e.link_faces) == 2 and e.calc_face_angle(0) > math.radians(35)]
        bmesh.ops.bevel(bm, geom=rim, offset=bevel, segments=2, profile=0.5, affect="EDGES", clamp_overlap=True)
    return _object(name, _finish(bm, name), mat, col, parent, loc, rot)


def rounded(w, h, r, steps=6, cx=0.0, cy=0.0):
    """Outline of a rounded rectangle, for prism()."""
    pts = []
    for qx, qy, a0 in ((1, 1, 0), (-1, 1, 90), (-1, -1, 180), (1, -1, 270)):
        for i in range(steps + 1):
            a = math.radians(a0 + 90 * i / steps)
            pts.append((cx + qx * (w / 2 - r) + r * math.cos(a), cy + qy * (h / 2 - r) + r * math.sin(a)))
    return pts


def circle(r, n=48, cx=0.0, cy=0.0):
    return [(cx + r * math.cos(2 * math.pi * i / n), cy + r * math.sin(2 * math.pi * i / n)) for i in range(n)]


def lathe(name, profile, mat, steps=72, loc=(0, 0, 0), rot=(0, 0, 0), angle=40, col=None, parent=None):
    """Spins a profile [(radius, z), ...] about Z."""
    bm = bmesh.new()
    rings = []
    for r, z in profile:
        if r < 1e-6:
            rings.append([bm.verts.new((0, 0, z))])
        else:
            rings.append([bm.verts.new((r * math.cos(2 * math.pi * i / steps), r * math.sin(2 * math.pi * i / steps), z)) for i in range(steps)])
    for a, b in zip(rings, rings[1:]):
        for i in range(steps):
            j = (i + 1) % steps
            quad = [a[i % len(a)], a[j % len(a)], b[j % len(b)], b[i % len(b)]]
            f = list(dict.fromkeys(quad))
            if len(f) > 2:
                bm.faces.new(f)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    return _object(name, _finish(bm, name, True, angle), mat, col, parent, loc, rot)


def cable(name, points, radius, mat, col=None, parent=None, res=10):
    """A smooth round cable through points."""
    c = bpy.data.curves.new(name, "CURVE")
    c.dimensions = "3D"
    c.bevel_depth = radius
    c.bevel_resolution = 4
    c.resolution_u = res
    s = c.splines.new("BEZIER")
    s.bezier_points.add(len(points) - 1)
    for p, v in zip(s.bezier_points, points):
        p.co = v
        p.handle_left_type = p.handle_right_type = "AUTO"
    c.materials.append(mat)
    return put(bpy.data.objects.new(name, c), col, parent)


def text(body, size, mat, loc=(0, 0, 0), rot=(0, 0, 0), align="CENTER", mono=True, lift=0.015 * MM, col=None, parent=None):
    """Printed marking, lying in its local XY plane. Use plain technical markings only: no brands, no logos."""
    f = bpy.data.curves.new("text_" + body[:12], "FONT")
    f.body = body
    f.size = size
    f.align_x = align
    f.align_y = "CENTER"
    face = "geist-mono/files/geist-mono-latin-wght-normal.woff2" if mono else "geist/files/geist-latin-wght-normal.woff2"
    f.font = bpy.data.fonts.load(os.path.join(FONTS, face), check_existing=True)
    f.extrude = lift
    f.materials.append(mat)
    return put(bpy.data.objects.new(f.name, f), col, parent, loc, rot)


# ------------------------------------------------------------------------------------- test renders

def area(name, loc, target, size, power, color=(1, 1, 1), size_y=None, spread=180):
    d = bpy.data.lights.new(name, "AREA")
    d.energy = power
    d.color = color
    d.size = size
    d.spread = math.radians(spread)
    if size_y:
        d.shape = "RECTANGLE"
        d.size_y = size_y
    o = put(bpy.data.objects.new(name, d), None, None, loc)
    o.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    return o


def world(color=(0.006, 0.0065, 0.007), strength=1.0):
    w = bpy.data.worlds.new("world")
    bpy.context.scene.world = w
    w.use_nodes = True
    bg = next(n for n in w.node_tree.nodes if n.type == "BACKGROUND")
    bg.inputs[0].default_value = (*color, 1)
    bg.inputs[1].default_value = strength
    return w


def camera(loc, target, lens=50, fstop=None, focus=None, roll=0.0, name="cam"):
    c = bpy.data.objects.get(name) or put(bpy.data.objects.new(name, bpy.data.cameras.new(name)))
    c.data.lens = lens
    c.data.clip_start = 0.005
    c.data.clip_end = 400
    c.location = loc
    c.rotation_euler = ((Vector(target) - Vector(loc)).to_track_quat("-Z", "Y") @ Euler((0, 0, math.radians(roll))).to_quaternion()).to_euler()
    c.data.dof.use_dof = fstop is not None
    if fstop:
        c.data.dof.aperture_fstop = fstop
        c.data.dof.focus_distance = focus if focus is not None else (Vector(target) - Vector(loc)).length
    bpy.context.scene.camera = c
    return c


_oidn = {}


def denoise(color, albedo, normal):
    """Takes the grain out of a frame with Open Image Denoise, the way Blender itself does it: first out of the two guides,
    then out of the picture. Blender hands the library a 4K frame whole, and that takes 11 GB. Asked to do with less, it
    works in overlapping tiles: 2 GB, just as fast, the same result."""
    lib = ctypes.CDLL(None)                                  # Blender has loaded it already
    size, pointer, name = ctypes.c_size_t, ctypes.c_void_p, ctypes.c_char_p
    if not _oidn:
        for f, back, *takes in (("NewDevice", pointer, ctypes.c_int), ("CommitDevice", None, pointer), ("GetDeviceError", ctypes.c_int, pointer, ctypes.POINTER(name)),
                                ("NewBuffer", pointer, pointer, size), ("ReleaseBuffer", None, pointer), ("WriteBuffer", None, pointer, size, size, pointer),
                                ("ReadBuffer", None, pointer, size, size, pointer), ("NewFilter", pointer, pointer, name), ("ReleaseFilter", None, pointer),
                                ("SetFilterImage", None, pointer, name, pointer, ctypes.c_int, *[size] * 5), ("SetFilterBool", None, pointer, name, ctypes.c_bool),
                                ("SetFilterInt", None, pointer, name, ctypes.c_int), ("CommitFilter", None, pointer), ("ExecuteFilter", None, pointer)):
            _oidn[f] = getattr(lib, "oidn" + f)
            _oidn[f].restype, _oidn[f].argtypes = back, takes
        _oidn["device"] = _oidn["NewDevice"](0)
        _oidn["CommitDevice"](_oidn["device"])
    do, device = _oidn, _oidn["device"]
    h, w, _ = color.shape
    held = {}
    for key, a in (("color", color), ("albedo", albedo), ("normal", normal)):
        a = np.ascontiguousarray(a, np.float32)
        held[key] = do["NewBuffer"](device, a.nbytes)
        do["WriteBuffer"](held[key], 0, a.nbytes, a.ctypes.data)

    def run(into, *of, **flags):
        f = do["NewFilter"](device, b"RT")
        for key in of:
            do["SetFilterImage"](f, key.encode(), held[key], 3, w, h, 0, 0, 0)
        do["SetFilterImage"](f, b"output", held[into], 3, w, h, 0, 0, 0)
        for key, on in flags.items():
            do["SetFilterBool"](f, key.encode(), on)
        do["SetFilterInt"](f, b"quality", 6)
        do["SetFilterInt"](f, b"maxMemoryMB", 500)
        do["CommitFilter"](f)
        do["ExecuteFilter"](f)
        do["ReleaseFilter"](f)
    run("albedo", "albedo")
    run("normal", "normal")
    run("color", "color", "albedo", "normal", hdr=True, cleanAux=True)
    said = name()
    if do["GetDeviceError"](device, ctypes.byref(said)):
        raise RuntimeError(f"denoising failed: {said.value.decode()}")
    out = np.empty((h, w, 3), np.float32)
    do["ReadBuffer"](held["color"], 0, out.nbytes, out.ctypes.data)
    for b in held.values():
        do["ReleaseBuffer"](b)
    return out


def layer(path, name):
    """One of the layers Blender has written into an EXR file, as an array."""
    import OpenImageIO
    for i in range(OpenImageIO.ImageBuf(path).nsubimages):
        found = OpenImageIO.ImageBuf(path, i, 0)
        if f".{name}." in found.spec().channelnames[0]:
            return found.get_pixels(OpenImageIO.FLOAT)[..., :3]
    raise KeyError(f"{path} has no {name}")


def shoot(path, res=(1280, 720), samples=64):
    """Renders the current camera to a PNG with 16 bits a channel. Only one render at a time, whoever asks."""
    s = bpy.context.scene
    s.render.resolution_x, s.render.resolution_y = res
    s.render.resolution_percentage = 100
    s.cycles.samples = samples
    os.makedirs(os.path.dirname(path), exist_ok=True)
    os.makedirs(WORK, exist_ok=True)
    raw, part = os.path.join(WORK, "raw.exr"), path[:-4] + ".part.png"
    how = s.render.image_settings
    with open(os.path.join(WORK, "gpu.lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        t = time.time()
        how.media_type, how.file_format, how.color_depth, how.exr_codec = "MULTI_LAYER_IMAGE", "OPEN_EXR_MULTILAYER", "16", "NONE"
        s.render.filepath = raw
        bpy.ops.render.render(write_still=True)
        clean = denoise(*(layer(raw, name) for name in ("Combined", "Denoising Albedo", "Denoising Normal")))
        # Blender's own colour management turns it into a picture. A frame is there whole or not at all: render skips
        # what it finds on disk, and a frame cut off halfway would stay.
        img = bpy.data.images.new("frame", clean.shape[1], clean.shape[0], alpha=False, float_buffer=True)
        rgba = np.ones((*clean.shape[:2], 4), np.float32)
        rgba[..., :3] = clean[::-1]
        img.pixels.foreach_set(rgba.ravel())
        how.media_type, how.file_format, how.color_mode, how.color_depth, how.compression = "IMAGE", "PNG", "RGB", "16", 5
        img.save_render(part, scene=s)
        bpy.data.images.remove(img)
        os.replace(part, path)
        os.remove(raw)
    print(f"SHOT {path} {res[0]}x{res[1]} {samples}spp {time.time() - t:.1f}s", flush=True)


def stats():
    dg = bpy.context.evaluated_depsgraph_get()
    tris = sum(len(i.object.data.loop_triangles) if i.object.type == "MESH" else 0 for i in dg.object_instances)
    print(f"STATS objects {len(bpy.context.scene.objects)}, meshes {len(bpy.data.meshes)}, instanced triangles {tris:,}", flush=True)
