"""Shared kit for the illatio film: units, materials, small parts and test renders. Everything is made in code.

1 Blender unit = 10 cm, so use MM and CM for real sizes. Z is up. No downloads, no stock models, no photo textures.
"""
import fcntl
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
FONTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "node_modules/@fontsource-variable")

# --------------------------------------------------------------------------------------------- scene

def reset():
    """An empty scene in our units, rendering with Cycles on the GPU."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    s = bpy.context.scene
    s.unit_settings.system = "METRIC"
    s.unit_settings.scale_length = 0.1
    bpy.ops.preferences.addon_enable(module="cycles")
    prefs = bpy.context.preferences.addons["cycles"].preferences
    prefs.compute_device_type = "METAL"
    prefs.get_devices()
    for d in prefs.devices:
        d.use = d.type == "METAL"
    # Kernels specialised per scene render a little faster but take minutes to compile each time the scene changes.
    prefs.kernel_optimization_level = os.environ.get("FILM_KERNELS", "OFF")
    s.render.engine = "CYCLES"
    c = s.cycles
    c.device = os.environ.get("FILM_DEVICE", "GPU")
    c.use_adaptive_sampling = True
    c.adaptive_threshold = 0.03
    c.samples = 96
    c.use_denoising = True
    c.denoiser = "OPENIMAGEDENOISE"
    c.denoising_use_gpu = True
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
    s.render.image_settings.file_format = "PNG"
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


def copy_of(obj, col=None, parent=None, loc=None, rot=None, scale=None):
    """A linked duplicate: shares the mesh, costs almost nothing."""
    return put(bpy.data.objects.new(obj.name, obj.data), col, parent, loc, rot, scale)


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


def circuit_board(name, w, h, seed=1, color=(0.010, 0.012, 0.011), trace=(0.022, 0.026, 0.024), density=1.0, keepout=(), px=2048):
    """Solder mask over routed copper: traces, vias and pads drawn into an image, used for colour, gloss and relief.

    w, h are the board size in Blender units; the material uses the object's generated XY, so apply it to a flat board
    whose bounding box is the board. keepout is a list of (x0, y0, x1, y1) in 0..1 to leave clear."""
    path = os.path.join(WORK, "textures", f"pcb_{name}_{seed}.png")
    aspect = h / w
    W, H = (px, max(8, int(px * aspect))) if aspect <= 1 else (max(8, int(px / aspect)), px)
    if not os.path.exists(path):
        rnd = random.Random(seed)
        a = np.zeros((H, W), np.float32)
        clear = np.zeros((H, W), bool)
        for x0, y0, x1, y1 in keepout:
            clear[int(y0 * H):int(y1 * H), int(x0 * W):int(x1 * W)] = True
        def stroke(pts, r):
            for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
                n = int(max(abs(x1 - x0), abs(y1 - y0))) + 1
                xs, ys = np.linspace(x0, x1, n).round().astype(int), np.linspace(y0, y1, n).round().astype(int)
                for ox in range(-r, r + 1):
                    for oy in range(-r, r + 1):
                        a[np.clip(ys + oy, 0, H - 1), np.clip(xs + ox, 0, W - 1)] = 1
        def lane(pts, d):
            """The polyline moved sideways by d, mitred at its corners, so a bundle keeps its spacing on diagonals."""
            normals = []
            for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
                q = math.hypot(x1 - x0, y1 - y0) or 1
                normals.append((-(y1 - y0) / q, (x1 - x0) / q))
            out = []
            for i, (x, y) in enumerate(pts):
                n1, n2 = normals[max(0, i - 1)], normals[min(i, len(normals) - 1)]
                k = d / (1 + n1[0] * n2[0] + n1[1] * n2[1])
                out.append((x + (n1[0] + n2[0]) * k, y + (n1[1] + n2[1]) * k))
            return out
        def via(x, y, r):
            x, y = int(round(x)), int(round(y))
            if r + 2 < x < W - r - 2 and r + 2 < y < H - r - 2:
                yy, xx = np.ogrid[-r - 1:r + 2, -r - 1:r + 2]
                d = np.sqrt(xx * xx + yy * yy)
                patch = a[y - r - 1:y + r + 2, x - r - 1:x + r + 2]
                patch[d <= r + 0.5] = 1.6
                patch[d <= r * 0.45] = 0.0
        dirs = [(1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1), (0, -1), (1, -1)]
        for _ in range(int(5200 * density)):          # buses: parallel lines that turn together and never cross another bus
            lanes, gap, r = rnd.choice([1, 1, 2, 2, 4, 8, 12]), rnd.choice([5, 6, 7]), rnd.choice([0, 1, 1])
            x, y, d = rnd.randrange(W), rnd.randrange(H), rnd.randrange(0, 8, 2)
            pts = [(x, y)]
            for leg in range(rnd.randrange(2, 5)):
                n = rnd.randrange(24, 210) if leg % 2 == 0 else rnd.randrange(24, 90)
                x, y = x + dirs[d][0] * n, y + dirs[d][1] * n
                pts.append((x, y))
                d = (d + rnd.choice([-1, 1])) % 8
            half = (lanes - 1) * gap / 2 + 5
            if any(not (half < px_ < W - half and half < py_ < H - half) for px_, py_ in pts):
                continue
            free = True
            for side in np.arange(-half, half + 1, 2.0):
                for (x0, y0), (x1, y1) in zip(lane(pts, side), lane(pts, side)[1:]):
                    n = int(max(abs(x1 - x0), abs(y1 - y0)) / 2) + 1
                    if a[np.linspace(y0, y1, n).astype(int), np.linspace(x0, x1, n).astype(int)].any():
                        free = False
                        break
                if not free:
                    break
            if not free:
                continue
            for k in range(lanes):
                run = lane(pts, (k - (lanes - 1) / 2) * gap)
                stroke(run, r)
                via(*run[0], 2 + r)
                via(*run[-1], 2 + r)
        for _ in range(int(260 * density)):           # stitching vias in small regular groups, only where there is room
            x, y, nx, ny = rnd.randrange(W), rnd.randrange(H), rnd.randrange(1, 6), rnd.randrange(1, 4)
            if x + nx * 13 < W - 8 and y + ny * 13 < H - 8 and not a[max(0, y - 8):y + ny * 13, max(0, x - 8):x + nx * 13].any():
                for i in range(nx):
                    for j in range(ny):
                        via(x + i * 13, y + j * 13, 3)
        a[clear] = 0
        os.makedirs(os.path.dirname(path), exist_ok=True)
        img = bpy.data.images.new("pcb", W, H, alpha=False, float_buffer=False)
        v = np.clip(a / 1.6, 0, 1)
        img.pixels.foreach_set(np.dstack([v, v, v, np.ones_like(v)]).astype(np.float32).ravel())
        img.filepath_raw = path
        img.file_format = "PNG"
        img.save()
        bpy.data.images.remove(img)
    def build(n, l, b, m):
        setp(b, base=color, rough=0.36, spec=0.5, coat=0.35, coat_rough=0.18)
        t = n.new("ShaderNodeTexImage")
        t.image = bpy.data.images.load(path, check_existing=True)
        t.image.colorspace_settings.name = "Non-Color"
        c = n.new("ShaderNodeTexCoord")
        l.new(c.outputs["Generated"], t.inputs["Vector"])
        mix = n.new("ShaderNodeMix")
        mix.data_type = "RGBA"
        mix.inputs["A"].default_value = (*color, 1)
        mix.inputs["B"].default_value = (*trace, 1)
        l.new(t.outputs["Color"], mix.inputs["Factor"])
        l.new(mix.outputs["Result"], b.inputs["Base Color"])
        _bump(n, l, b, t.outputs["Color"], 0.35, 0.0016)
    return material(f"pcb_{name}_{seed}", build)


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


# --------------------------------------------------------------------------------------- small parts

def screw(col=None, parent=None, loc=(0, 0, 0), rot=(0, 0, 0), radius=2.6 * MM, height=1.7 * MM, mat=None):
    """Button head with a hexagonal socket. The head stands on loc, pointing along +Z."""
    mat = mat or metal("steel")
    root = pivot("screw", col, parent, loc, rot)
    h = height
    lathe("screw_head", [(radius * 0.5, h * 0.42), (radius * 0.55, h), (radius * 0.78, h * 0.93), (radius * 0.97, h * 0.55), (radius, 0)], mat, 32, col=col, parent=root)
    cylinder("screw_socket", radius * 0.52, h * 0.2, plastic(0.006, 0.6), (0, 0, h * 0.34), verts=6, bevel=0, col=col, parent=root)
    return root


def capacitor(col=None, parent=None, loc=(0, 0, 0), radius=3.2 * MM, height=8 * MM):
    """Polymer can with a cut mark on top."""
    root = pivot("capacitor", col, parent, loc)
    r, h = radius, height
    lathe("can", [(0, h), (r * 0.9, h), (r, h - r * 0.12), (r, h * 0.16), (r * 0.93, h * 0.12), (r, h * 0.07), (r, 0)], metal("aluminium"), 40, col=col, parent=root)
    box("can_mark", (r * 1.7, r * 0.55, 0.05 * MM), plastic(0.01, 0.6), (0, r * 0.45, h), bevel=0, col=col, parent=root)
    return root


def chip(name, w, h, t, marking=(), col=None, parent=None, loc=(0, 0, 0), rot=(0, 0, 0), legs=0):
    """A moulded package lying on loc, facing +Z, with laser marking and optional gull-wing legs on two sides."""
    root = pivot(name, col, parent, loc, rot)
    box(name + "_body", (w, h, t), epoxy(), (0, 0, t / 2 + 0.08 * MM), bevel=0.18 * MM, col=col, parent=root)
    cylinder(name + "_dot", min(w, h) * 0.035, 0.02 * MM, ink((0.28, 0.28, 0.27)), (-w * 0.42, h * 0.38, t + 0.09 * MM), bevel=0, verts=20, col=col, parent=root)
    for i, line in enumerate(marking):
        text(line, min(h * 0.16, w * 1.5 / max(6, len(line))), ink((0.30, 0.30, 0.29)), (0, h * (0.16 - 0.2 * i), t + 0.085 * MM), col=col, parent=root)
    for i in range(legs):
        for s in (-1, 1):
            box(name + "_leg", (w * 0.55 / legs, 0.8 * MM, 0.14 * MM), metal("solder"), (-w / 2 + w * (i + 0.5) / legs, s * (h / 2 + 0.3 * MM), 0.12 * MM), bevel=0, col=col, parent=root)
    return root


def fan(diameter=9 * CM, depth=1.6 * CM, blades=11, ring=True, col=None, parent=None, loc=(0, 0, 0), rot=(0, 0, 0), mat=None, hub_mat=None, sweep=38, pitch=34):
    """Rotor facing +Z. Returns the rotor's pivot: turn it about its own Z."""
    mat = mat or plastic(0.016, 0.38)
    root = pivot("rotor", col, parent, loc, rot)
    R, hub = diameter / 2, diameter * 0.19
    lathe("hub", [(0, depth * 0.5), (hub * 0.8, depth * 0.5), (hub * 0.96, depth * 0.44), (hub, depth * 0.34), (hub, -depth * 0.4), (0, -depth * 0.4)], hub_mat or mat, 64, col=col, parent=root)
    key = ("blade", diameter, depth, blades, sweep, pitch, mat.name)
    if key not in _meshes:
        bm = bmesh.new()
        rows, cols, thick = 12, 9, 0.7 * MM
        tip = R * (0.965 if ring else 0.98)
        grid = []
        for i in range(rows + 1):
            u = i / rows
            r = hub * 0.97 + (tip - hub * 0.97) * u
            chord = (2 * math.pi / blades) * (0.98 - 0.16 * u)
            ang0 = math.radians(sweep) * u ** 1.5
            tilt = math.radians(pitch - 14 * u)
            row = []
            for j in range(cols + 1):
                v = j / cols - 0.5
                a = ang0 + chord * v
                z = -math.tan(tilt) * chord * v * r * 0.55 + depth * 0.05 * math.cos(v * math.pi)
                row.append(bm.verts.new((r * math.cos(a), r * math.sin(a), max(-depth * 0.42, min(depth * 0.42, z)))))
            grid.append(row)
        for i in range(rows):
            for j in range(cols):
                bm.faces.new((grid[i][j], grid[i + 1][j], grid[i + 1][j + 1], grid[i][j + 1]))
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
        bmesh.ops.solidify(bm, geom=bm.faces[:], thickness=thick)
        _meshes[key] = _finish(bm, "blade", True, 50)
    for i in range(blades):
        _object("blade", _meshes[key], mat, col, root, (0, 0, 0), (0, 0, 360 * i / blades))
    if ring:
        w = 0.9 * MM
        lathe("ring", [(R * 0.985 - w, depth * 0.36), (R * 0.985, depth * 0.36), (R * 0.985, -depth * 0.36), (R * 0.985 - w, -depth * 0.36), (R * 0.985 - w, depth * 0.36)], mat, 96, col=col, parent=root)
    return root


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


def bounds(objects=None):
    bpy.context.view_layer.update()
    pts = [o.matrix_world @ Vector(c) for o in (objects or bpy.context.scene.objects) if o.type in {"MESH", "CURVE", "FONT"} for c in o.bound_box]
    lo = Vector([min(p[i] for p in pts) for i in range(3)])
    hi = Vector([max(p[i] for p in pts) for i in range(3)])
    return lo, hi


def studio(center, radius):
    """Neutral look-dev light, close to how the parts are lit in the film: dark room, one big soft key, a thin rim."""
    world()
    k = radius * radius
    area("key", center + Vector((-1.6, -1.5, 2.0)) * radius, center, radius * 1.6, 95 * k, (1, 0.95, 0.88))
    area("rim", center + Vector((1.9, 1.5, 1.1)) * radius, center, radius * 0.5, 80 * k, (0.80, 0.88, 1), size_y=radius * 2.2)
    area("fill", center + Vector((1.5, -2.2, 0.3)) * radius, center, radius * 2.4, 11 * k, (0.85, 0.92, 1))


def shoot(path, res=(1280, 720), samples=64):
    """Renders the current camera. One render at a time across all sessions: this Mac is shared."""
    s = bpy.context.scene
    s.render.resolution_x, s.render.resolution_y = res
    s.render.resolution_percentage = 100
    s.cycles.samples = samples
    s.render.filepath = path
    os.makedirs(os.path.dirname(path), exist_ok=True)
    os.makedirs(WORK, exist_ok=True)
    with open(os.path.join(WORK, "gpu.lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        t = time.time()
        bpy.ops.render.render(write_still=True)
    print(f"SHOT {path} {res[0]}x{res[1]} {samples}spp {time.time() - t:.1f}s", flush=True)


def turntable(out, views=((-35, 25), (40, 18)), objects=None, res=(1280, 720), samples=64, lens=70, fstop=None, margin=0.72):
    """Look-dev stills of whatever is in the scene: views are (azimuth, elevation) in degrees, azimuth 0 = from -Y."""
    lo, hi = bounds(objects)
    c, r = (lo + hi) / 2, (hi - lo).length / 2
    if "key" not in bpy.data.objects:
        studio(c, r)
    d = r * margin / math.sin(math.atan(36 / 2 / lens * res[1] / res[0]))
    for i, (az, el) in enumerate(views):
        a, e = math.radians(az), math.radians(el)
        camera(c + Vector((math.sin(a) * math.cos(e), -math.cos(a) * math.cos(e), math.sin(e))) * d, c, lens, fstop)
        shoot(f"{out}_{i + 1}.png", res, samples)


def stats():
    dg = bpy.context.evaluated_depsgraph_get()
    tris = sum(len(i.object.data.loop_triangles) if i.object.type == "MESH" else 0 for i in dg.object_instances)
    print(f"STATS objects {len(bpy.context.scene.objects)}, meshes {len(bpy.data.meshes)}, instanced triangles {tris:,}", flush=True)
