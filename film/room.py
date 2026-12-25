"""The desk, the room and the light of the whole film. Desk top at z = 0, the camera looks from -Y towards +Y.

room = build(col); room["set_time"](t) takes the room from deep night (0) through dawn to a clear morning (1).
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from kit import *
from kit import _bump, _coords, _meshes, _noise, _range

TEX = os.path.join(WORK, "room", "textures")

# ------------------------------------------------------------------------------------------ textures
# Drawn once with numpy, then kept on disk.


def _field(shape, sx, sy, rng):
    """Unit-variance noise smeared by sx, sy pixels: sx much larger than sy gives fibres along x."""
    f = np.fft.rfft2(rng.standard_normal(shape, dtype=np.float32))
    ky, kx = np.fft.fftfreq(shape[0])[:, None], np.fft.rfftfreq(shape[1])[None]
    f *= np.exp(-2 * np.pi ** 2 * ((kx * sx) ** 2 + (ky * sy) ** 2)).astype(np.float32)
    v = np.fft.irfft2(f, s=shape).astype(np.float32)
    return v / v.std()


def _step(a, b, x):
    x = np.clip((x - a) / (b - a), 0, 1)
    return x * x * (3 - 2 * x)


def _save(name, rgb):
    """rgb is (rows from the bottom, columns, 3) in 0..1, written as stored: colour maps are already sRGB."""
    path = os.path.join(TEX, name)
    os.makedirs(TEX, exist_ok=True)
    h, w = rgb.shape[:2]
    img = bpy.data.images.new(name, w, h, alpha=False, float_buffer=False)
    img.pixels.foreach_set(np.dstack([rgb, np.ones((h, w), np.float32)]).astype(np.float32).ravel())
    img.filepath_raw = path
    img.file_format = "PNG"
    img.save()
    bpy.data.images.remove(img)


def draw_oak(length=166.0, width=81.0, px=8192, seed=11):
    """Dark oak, glued up from boards. Every board is a plane cut through a trunk: growth rings round a wandering pith,
    coarse vessels crowded into the early wood of each ring, short ray ticks, fibres. Sizes in cm, grain along x.

    Returns colour (sRGB) and detail (height, roughness, 0), rows from the bottom."""
    rng = np.random.default_rng(seed)
    d = length / px                                     # cm per pixel
    x = np.arange(px, dtype=np.float32) * d
    cols, dets = [], []
    left = width
    widths = []
    while left > 0:
        w = float(rng.uniform(9.5, 13.5))
        if left - w < 8:
            w = left
        widths.append(w)
        left -= w
    # (pith to the side, pith below the face, taper): near zero sideways gives cathedral arches, far sideways straight grain
    cuts = [(0.45, 7.0, 0.010), (0.60, 5.0, -0.013), (-0.9, 4.0, 0.006), (0.40, 9.0, 0.012), (0.52, 4.5, -0.009), (1.9, 5.0, 0.007), (0.5, 6.0, 0.012), (0.3, 8.0, -0.01)]
    tones = [0.0, -0.10, 0.07, -0.04, 0.10, -0.07, 0.03, -0.02]
    for i, w in enumerate(widths):
        h = int(round(w / d))
        shape = (h, px)
        y = (np.arange(h, dtype=np.float32) * d)[:, None]
        side, deep, taper = cuts[i % len(cuts)]
        cm = 1 / d
        wander = _field((1, px), 28 * cm, 0, rng) * 0.5
        r = np.sqrt((y - w * side - wander) ** 2 + deep ** 2)
        r = r + taper * x[None] + 0.30 * _field(shape, 13 * cm, 3.2 * cm, rng) + 0.05 * _field(shape, 4 * cm, 0.8 * cm, rng) + 0.012 * _field(shape, 0.9 * cm, 0.16 * cm, rng)
        # the vessels wander a little across the board, all together
        drift = (_field((1, px), 16 * cm, 0, rng)[0] * 0.10 + (x - x.mean()) * rng.normal(0, 0.004)) * cm
        base = np.arange(h)[:, None] + drift[None]
        lo = np.floor(base).astype(np.int32)
        k = (base - lo).astype(np.float32)
        def along(sx, sy):
            f, j = _field(shape, sx * cm, sy * cm, rng), np.arange(px)[None]
            return f[lo % h, j] * (1 - k) + f[(lo + 1) % h, j] * k
        r += 0.022 * along(0.55, 0.016) + 0.016 * along(1.8, 0.035)      # ring borders are ragged: they are made of vessels
        r -= r.min()
        n = int(r.max() / 0.12) + 8
        walk = np.convolve(rng.standard_normal(n + 6), np.ones(4) / 2, "valid")[:n]
        edges = np.concatenate([[0], np.cumsum(np.clip(0.34 * np.exp(0.42 * walk), 0.13, 0.9))])
        phase = np.interp(r, edges, np.arange(n + 1)).astype(np.float32)
        ring = np.floor(phase).astype(np.int32)
        phase -= ring
        power = rng.uniform(0.5, 1.0, n + 2).astype(np.float32)[ring]
        shade = rng.normal(0, 1, n + 2).astype(np.float32)[ring]
        early = power * _step(0, 0.09, phase) * np.exp(-(phase / 0.40) ** 1.7)
        # vessels: long dark grooves along the trunk, crowded in the early wood of each ring, scattered in the late wood
        big = _step(-0.35, 0.45, along(0.50, 0.012) - (2.0 - 1.75 * early))
        small = _step(-0.3, 0.4, along(0.16, 0.009) - (1.75 - 0.9 * early))
        pore = np.clip(big + 0.55 * small, 0, 1)
        ray = _step(2.6, 3.2, along(0.34, 0.017)) * (1 - early)
        fibre, streak = along(1.3, 0.014), along(7, 0.11)
        cloud = _field(shape, 16 * cm, 1.6 * cm, rng)
        v = 1 + tones[i % len(tones)] + 0.05 * fibre + 0.055 * streak + 0.05 * cloud + 0.04 * shade
        v = v * (1 - 0.36 * early) * (1 - 0.48 * pore) * (1 - 0.34 * ray)
        seam = np.exp(-(np.minimum(y, y[::-1]) / 0.022) ** 2)
        v = np.clip(v * (1 - 0.35 * seam), 0.05, 1.5)
        warm = rng.normal(0, 0.004)
        late, dark = np.array([0.418, 0.320, 0.236]) + (warm, 0, -warm), np.array([0.105, 0.076, 0.056])
        t = np.clip(v, 0, 1.4)[..., None]
        cols.append(np.clip(dark + (late - dark) * t ** 1.05, 0, 1).astype(np.float32))
        height = 1 - 0.80 * pore - 0.16 * early - 0.5 * seam
        rough = 0.40 + 0.26 * pore + 0.06 * early + 0.012 * streak
        dets.append(np.dstack([np.clip(height, 0, 1), np.clip(rough, 0, 1), np.zeros(shape, np.float32)]).astype(np.float32))
    return np.concatenate(cols), np.concatenate(dets)


# The window in the left wall: opening (y from, y to), (z from, z to). Its outside is drawn as a mask the sun shines through.
WALL_X, WALL_Y, FLOOR, CEIL = -14.0, 4.6, -7.3, 18.5
WIN_Y, WIN_Z = (-14.0, 0.9), (1.6, 15.6)


def _blur(a, sx, sy):
    p = int(3 * max(sx, sy)) + 2
    b = np.pad(a, p, mode="edge")
    f = np.fft.rfft2(b)
    ky, kx = np.fft.fftfreq(b.shape[0])[:, None], np.fft.rfftfreq(b.shape[1])[None]
    b = np.fft.irfft2(f * np.exp(-2 * np.pi ** 2 * ((kx * sx) ** 2 + (ky * sy) ** 2)), s=b.shape)
    return b[p:-p, p:-p].astype(np.float32)


def draw_window(px=80):
    """How much sun each point of the window lets through: 1 is clear glass, 0 is wood. Rows from the sill up, columns along +Y.

    The casement next to the desk's wall (its light falls on the left of the picture) has a sheer curtain, so its bars dissolve
    into even light; the others are bare."""
    w, h = int((WIN_Y[1] - WIN_Y[0]) * px), int((WIN_Z[1] - WIN_Z[0]) * px)
    y, z = np.meshgrid(np.linspace(*WIN_Y, w), np.linspace(*WIN_Z, h))
    frame = np.ones((h, w), np.float32)
    frame[(y < WIN_Y[0] + 0.45) | (y > WIN_Y[1] - 0.30) | (z < WIN_Z[0] + 0.45) | (z > WIN_Z[1] - 0.45)] = 0
    bars = frame.copy()
    for c in MULLIONS:
        bars[np.abs(y - c) < 0.46] = 0
    for c in STILES:
        bars[np.abs(y - c) < 0.23] = 0
    for c in RAILS:
        bars[np.abs(z - c) < 0.23] = 0
    crisp = _blur(bars, 0.07 * px, 0.07 * px)
    sheer = 0.94 * _blur(frame, 0.35 * px, 0.35 * px) * (0.93 + 0.07 * _blur(bars, 0.55 * px, 0.55 * px))
    k = _step(-5.8, -2.9, y)
    return np.clip(crisp * (1 - k) + sheer * k, 0, 1)


MULLIONS, STILES, RAILS = (-4.05, -9.05), (-1.55, -6.55, -11.5), (6.2, 10.9)


def _texture(name, draw):
    """Loads a drawn map, drawing it first if this machine has not got it yet."""
    if not os.path.exists(os.path.join(TEX, name)):
        draw()
    return bpy.data.images.load(os.path.join(TEX, name), check_existing=True)


# ----------------------------------------------------------------------------------------- materials

OAK_L, OAK_W = 166.0, 81.0


def oak():
    """Dark oiled oak. Needs UVs in metres of board: see desk_uv."""
    def draw():
        c, d = draw_oak(OAK_L, OAK_W)
        _save("oak_color.png", c)
        _save("oak_detail.png", d)
    def build(n, l, b, m):
        color, detail = n.new("ShaderNodeTexImage"), n.new("ShaderNodeTexImage")
        color.image, detail.image = _texture("oak_color.png", draw), _texture("oak_detail.png", draw)
        detail.image.colorspace_settings.name = "Non-Color"
        for t in (color, detail):
            t.interpolation = "Cubic"
        l.new(color.outputs["Color"], b.inputs["Base Color"])
        parts = n.new("ShaderNodeSeparateColor")
        l.new(detail.outputs["Color"], parts.inputs[0])
        # hands, sleeves and cups leave a satin top uneven: broad soft patches in the gloss
        v = _coords(n, l)
        patch = _range(n, l, _noise(n, l, v, 0.55, 4, 0.6), -0.09, 0.09, 0.3, 0.7)
        add = n.new("ShaderNodeMath")
        l.new(parts.outputs[1], add.inputs[0])
        l.new(patch, add.inputs[1])
        l.new(add.outputs[0], b.inputs["Roughness"])
        setp(b, spec=0.5)
        _bump(n, l, b, parts.outputs[0], 0.55, 0.0009)
    return material("oak", build)


def desk_uv(co):
    """Object space to the oak maps. The grain runs on over the long edges, as on a solid top."""
    x, y, z = co
    x += z if x < -0.5 else -z
    y += z if y < 0 else -z
    return (x + 8.5 + 0.3) * 10 / OAK_L, (y + 3.6 + 0.3) * 10 / OAK_W


def plaster(color=(0.76, 0.735, 0.69), name="plaster", stipple=1.0):
    """A painted wall: the orange-peel of the roller, faint broad waves of the plaster, paint not quite even."""
    def build(n, l, b, m):
        setp(b, base=color, rough=0.82, spec=0.28)
        v = _coords(n, l)
        tone = _range(n, l, _noise(n, l, v, 0.35, 4, 0.6), 0.965, 1.02, 0.3, 0.7)
        mul = n.new("ShaderNodeVectorMath")
        mul.operation = "SCALE"
        mul.inputs[0].default_value = color
        l.new(tone, mul.inputs["Scale"])
        l.new(mul.outputs[0], b.inputs["Base Color"])
        fine, broad = _noise(n, l, v, 26, 3, 0.62), _noise(n, l, v, 0.55, 2, 0.5)
        h = n.new("ShaderNodeMath")
        h.operation = "MULTIPLY_ADD"
        l.new(broad, h.inputs[0])
        h.inputs[1].default_value = 8.0
        l.new(fine, h.inputs[2])
        _bump(n, l, b, h.outputs[0], 1.0, 0.0020 * stipple)
    return material(name, build)


def flat(name, color, rough=0.7, spec=0.3):
    return material(name, lambda n, l, b, m: setp(b, base=color, rough=rough, spec=spec))


def lcd():
    """The switched-off panel: a matt film over black glass. Wake it with obj.color = (r, g, b, power)."""
    def build(n, l, b, m):
        setp(b, base=(0.0075, 0.0078, 0.0085), rough=0.36, spec=0.5)
        v = wear(n, l, b, 0.36, 0.035, 0.5)
        _bump(n, l, b, _noise(n, l, v, 320, 2), 0.05, 0.0006)
        info, k = n.new("ShaderNodeObjectInfo"), n.new("ShaderNodeMath")
        l.new(info.outputs["Color"], b.inputs["Emission Color"])
        l.new(info.outputs["Alpha"], k.inputs[0])
        k.operation = "MULTIPLY"
        k.inputs[1].default_value = 1.0
        l.new(k.outputs[0], b.inputs["Emission Strength"])
    return material("lcd", build)


def keycap_plastic(shade=0.030):
    """Fine-grained PBT; the keys used most have been polished a little by fingers (random per key)."""
    def build(n, l, b, m):
        setp(b, base=(shade, shade * 1.01, shade * 1.03), rough=0.5, spec=0.5)
        info = n.new("ShaderNodeObjectInfo")
        l.new(_range(n, l, info.outputs["Random"], 0.38, 0.56, 0, 1), b.inputs["Roughness"])
        _bump(n, l, b, _noise(n, l, _coords(n, l), 330, 2), 0.10, 0.0012)
    return material(f"keycap_{shade}", build)


def glaze():
    """Stoneware dipped in a quiet grey glaze: iron specks, bare clay at the foot."""
    def build(n, l, b, m):
        v = _coords(n, l)
        speck = _range(n, l, _noise(n, l, v, 34, 2, 0.5), 0, 1, 0.685, 0.73)
        tone = _range(n, l, _noise(n, l, v, 2.2, 4, 0.6), 0.90, 1.05, 0.3, 0.7)
        base = n.new("ShaderNodeVectorMath")
        base.operation = "SCALE"
        base.inputs[0].default_value = (0.205, 0.202, 0.190)
        l.new(tone, base.inputs["Scale"])
        def mix(a, b_, fac):
            x = n.new("ShaderNodeMix")
            x.data_type = "RGBA"
            for key, s in (("A", a), ("B", b_)):
                i = next(q for q in x.inputs if q.name == key and q.type == "RGBA")
                if isinstance(s, tuple):
                    i.default_value = (*s, 1)
                else:
                    l.new(s, i)
            l.new(fac, x.inputs[0])
            return next(q for q in x.outputs if q.type == "RGBA")
        spotted = mix(base.outputs[0], (0.045, 0.032, 0.022), speck)
        sep = n.new("ShaderNodeSeparateXYZ")
        l.new(v, sep.inputs[0])
        wavy = n.new("ShaderNodeMath")
        wavy.operation = "MULTIPLY_ADD"
        l.new(_noise(n, l, v, 1.6, 2), wavy.inputs[0])
        wavy.inputs[1].default_value = 0.06
        l.new(sep.outputs[2], wavy.inputs[2])
        dipped = _range(n, l, wavy.outputs[0], 1, 0, 0.135, 0.15)
        l.new(mix(spotted, (0.30, 0.215, 0.145), dipped), b.inputs["Base Color"])
        l.new(_range(n, l, dipped, 0.26, 0.85, 0, 1), b.inputs["Roughness"])
        setp(b, spec=0.5)
        _bump(n, l, b, _noise(n, l, v, 5, 3), 0.12, 0.01)
    return material("glaze", build)


def leaf():
    """A waxy round leaf: deep green, paler where the stalk meets it and along faint spokes; light comes through it."""
    def build(n, l, b, m):
        v = _coords(n, l)
        sep = n.new("ShaderNodeSeparateXYZ")
        l.new(v, sep.inputs[0])
        def math_(op, a, c=None):
            x = n.new("ShaderNodeMath")
            x.operation = op
            for i, s in enumerate((a, c)):
                if s is None:
                    continue
                if isinstance(s, (int, float)):
                    x.inputs[i].default_value = s
                else:
                    l.new(s, x.inputs[i])
            return x.outputs[0]
        angle = math_("ARCTAN2", sep.outputs[1], sep.outputs[0])
        r = math_("SQRT", math_("ADD", math_("POWER", sep.outputs[0], 2.0), math_("POWER", sep.outputs[1], 2.0)))
        spokes = math_("POWER", math_("ABSOLUTE", math_("COSINE", math_("MULTIPLY", angle, 4.5))), 60.0)
        vein = math_("MULTIPLY", spokes, _range(n, l, r, 0.55, 0.0, 0.05, 0.95))
        dot = _range(n, l, r, 0.9, 0.0, 0.03, 0.11)
        pale = math_("MAXIMUM", vein, dot)
        tone = _noise(n, l, v, 1.7, 3)
        ramp = n.new("ShaderNodeMix")
        ramp.data_type = "RGBA"
        info = n.new("ShaderNodeObjectInfo")
        l.new(math_("MULTIPLY", math_("ADD", tone, info.outputs["Random"]), 0.5), ramp.inputs[0])
        a, c = [q for q in ramp.inputs if q.type == "RGBA"][:2]
        a.default_value, c.default_value = (0.028, 0.075, 0.020, 1), (0.070, 0.145, 0.032, 1)
        lit = n.new("ShaderNodeMix")
        lit.data_type = "RGBA"
        l.new(pale, lit.inputs[0])
        a, c = [q for q in lit.inputs if q.type == "RGBA"][:2]
        l.new(next(q for q in ramp.outputs if q.type == "RGBA"), a)
        c.default_value = (0.16, 0.24, 0.075, 1)
        color = next(q for q in lit.outputs if q.type == "RGBA")
        l.new(color, b.inputs["Base Color"])
        setp(b, rough=0.34, spec=0.5)
        _bump(n, l, b, math_("ADD", pale, _noise(n, l, v, 9, 3)), 0.15, 0.01)
        through, mix = n.new("ShaderNodeBsdfTranslucent"), n.new("ShaderNodeMixShader")
        through.inputs[0].default_value = (0.15, 0.27, 0.035, 1)
        mix.inputs[0].default_value = 0.28
        out = next(x for x in n if x.type == "OUTPUT_MATERIAL")
        l.new(b.outputs[0], mix.inputs[1])
        l.new(through.outputs[0], mix.inputs[2])
        l.new(mix.outputs[0], out.inputs["Surface"])
    return material("leaf", build)


def soil():
    def build(n, l, b, m):
        v = _coords(n, l)
        c = n.new("ShaderNodeValToRGB")
        c.color_ramp.elements[0].color, c.color_ramp.elements[1].color = (0.008, 0.005, 0.003, 1), (0.05, 0.032, 0.02, 1)
        l.new(_noise(n, l, v, 40, 4, 0.7), c.inputs[0])
        l.new(c.outputs[0], b.inputs["Base Color"])
        setp(b, rough=0.95, spec=0.2)
        _bump(n, l, b, _noise(n, l, v, 26, 4, 0.7), 1.0, 0.03)
    return material("soil", build)


# -------------------------------------------------------------------------------------------- shapes

def mesh_object(name, verts, faces, mat, col=None, parent=None, loc=(0, 0, 0), rot=(0, 0, 0), angle=40, uv=None, recalc=False):
    me = bpy.data.meshes.new(name)
    me.from_pydata([tuple(map(float, v)) for v in verts], [], faces)
    if recalc:
        bm = bmesh.new()
        bm.from_mesh(me)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
        bm.to_mesh(me)
        bm.free()
    me.shade_smooth()
    me.set_sharp_from_angle(angle=math.radians(angle))
    if uv:
        layer = me.uv_layers.new(name="UVMap")
        for lp in me.loops:
            layer.data[lp.index].uv = uv(me.vertices[lp.vertex_index].co)
    if mat:
        me.materials.append(mat)
    return put(bpy.data.objects.new(name, me), col, parent, loc, rot)


def loft(name, rings, mat, caps=True, **kw):
    """Skins closed outlines with the same number of points, from the bottom up (counter-clockwise seen from above)."""
    n, faces = len(rings[0]), []
    for i in range(len(rings) - 1):
        for j in range(n):
            k = (j + 1) % n
            faces.append((i * n + j, i * n + k, i * n + n + k, i * n + n + j))
    if caps:
        faces += [tuple(range(n - 1, -1, -1)), tuple(range(len(rings) * n - n, len(rings) * n))]
    return mesh_object(name, [p for r in rings for p in r], faces, mat, recalc=caps, **kw)


def slab_rings(w, h, t, radius, edge, seg=3, steps=6):
    """Outlines of a plate with rounded corners and rounded edges. Narrow flat rings beside each edge keep the big faces
    flat to the light: without them smooth shading would bow the reflections."""
    e = min(0.03 * MM, t * 0.05)
    out = []
    def ring(inset, z):
        out.append([(x, y, z) for x, y in rounded(w - 2 * inset, h - 2 * inset, max(radius - inset, 0.02 * MM), steps)])
    arc = [(edge * (1 - math.sin(a)), edge * (1 - math.cos(a))) for a in (math.pi / 2 * i / seg for i in range(seg + 1))]
    ring(edge + e, 0)
    for inset, z in arc:
        ring(inset, z)
    ring(0, edge + e)
    ring(0, t - edge - e)
    for inset, z in reversed(arc):
        ring(inset, t - z)
    ring(edge + e, t)
    return out


def slab(name, w, h, t, mat, radius=2 * MM, edge=0.8 * MM, seg=3, steps=6, **kw):
    """A plate standing on loc, z from 0 to t."""
    return loft(name, slab_rings(w, h, t, radius, edge, seg, steps), mat, **kw)


def smooth(points, n=12):
    """Catmull-Rom through points."""
    p = [Vector(q) for q in points]
    p = [p[0] * 2 - p[1]] + p + [p[-1] * 2 - p[-2]]
    out = []
    for a, b, c, d in zip(p, p[1:], p[2:], p[3:]):
        for i in range(n):
            t = i / n
            out.append(((b * 2) + (c - a) * t + (a * 2 - b * 5 + c * 4 - d) * t * t + (b * 3 - a - c * 3 + d) * t ** 3) / 2)
    return out + [p[-2]]


def tube(name, points, radius, mat, sides=12, flat_=1.0, up=(0, 0, 1), **kw):
    """A tube along points. radius is a number or a function of 0..1; flat_ squeezes it along `up`."""
    pts = [Vector(p) for p in points]
    rings, side = [], None
    for i, p in enumerate(pts):
        t = (pts[min(i + 1, len(pts) - 1)] - pts[max(i - 1, 0)]).normalized()
        if side is None:
            side = t.cross(Vector(up))
            if side.length < 1e-4:
                side = t.cross(Vector((1, 0, 0)))
        side = (side - t * side.dot(t)).normalized()
        rise = side.cross(t)
        r = radius(i / (len(pts) - 1)) if callable(radius) else radius
        rings.append([p + side * (r * math.cos(a)) + rise * (r * flat_ * math.sin(a)) for a in (2 * math.pi * j / sides for j in range(sides))])
    return loft(name, rings, mat, **kw)


def curve(*keys):
    """A monotone cubic through (t, value) keys, level at both ends: no overshoot and no corner, so no light can pop."""
    t = np.array([k[0] for k in keys], float)
    v = np.array([np.atleast_1d(np.asarray(k[1], float)) for k in keys])
    h = np.diff(t)[:, None]
    s = np.diff(v, axis=0) / h
    m = np.zeros_like(v)
    for i in range(1, len(t) - 1):
        a, b = 2 * h[i] + h[i - 1], h[i] + 2 * h[i - 1]
        same = s[i - 1] * s[i] > 0
        with np.errstate(divide="ignore", invalid="ignore"):
            m[i] = np.where(same, (a + b) / (a / s[i - 1] + b / s[i]), 0)
    def at(x):
        x = float(np.clip(x, t[0], t[-1]))
        i = int(np.clip(np.searchsorted(t, x, "right") - 1, 0, len(t) - 2))
        w = h[i, 0]
        u = (x - t[i]) / w
        r = v[i] * (1 + 2 * u) * (1 - u) ** 2 + m[i] * w * u * (1 - u) ** 2 + v[i + 1] * u * u * (3 - 2 * u) + m[i + 1] * w * u * u * (u - 1)
        return float(r[0]) if len(r) == 1 else tuple(float(q) for q in r)
    return at


# ----------------------------------------------------------------------------------------- furniture

def desk(col, parent):
    root = pivot("desk", col, parent)
    top = slab("desk_top", 16.0, 7.5, 0.3, oak(), radius=0.05, edge=0.045, seg=5, steps=8, col=col, parent=root, loc=(-0.5, 0.15, -0.3))
    # desk_uv wants room coordinates, so the mesh itself is moved there and the object goes back to the origin
    top.data.transform(Matrix.Translation(top.location))
    top.location = (0, 0, 0)
    layer = top.data.uv_layers.new(name="UVMap")
    for lp in top.data.loops:
        layer.data[lp.index].uv = desk_uv(top.data.vertices[lp.vertex_index].co)
    steel = powder_steel(0.012)
    for x in (-7.7, 6.7):
        for y in (-3.0, 3.3):
            box("desk_leg", (0.45, 0.45, 6.6), steel, (x, y, -3.75), bevel=0.02, seg=3, col=col, parent=root)
        box("desk_foot", (0.45, 7.0, 0.25), steel, (x, 0.15, -7.17), bevel=0.02, seg=3, col=col, parent=root)
        box("desk_bearer", (0.45, 6.9, 0.3), steel, (x, 0.15, -0.46), bevel=0.02, seg=3, col=col, parent=root)
    box("desk_beam", (14.0, 0.3, 0.55), steel, (-0.5, 2.6, -0.6), bevel=0.02, seg=3, col=col, parent=root)
    return root


def monitor(col, parent, loc, turn):
    """27 inch, 16:9, on a flat foot and one upright. Its panel leans back a little."""
    root = pivot("monitor", col, parent, loc, (0, 0, turn))
    shell, dark = plastic(0.017, 0.5, "monitor_shell"), anodized((0.075, 0.077, 0.08), 0.36, name="monitor_stand")
    slab("monitor_foot", 25 * CM, 18.5 * CM, 0.55 * CM, dark, radius=1.1 * CM, edge=0.14 * CM, seg=4, steps=10, col=col, parent=root, loc=(0, 2.2 * CM, 0.12 * CM))
    slab("monitor_pad", 23 * CM, 16.5 * CM, 0.13 * CM, rubber(), radius=0.8 * CM, edge=0.02 * CM, seg=1, col=col, parent=root, loc=(0, 2.2 * CM, 0))
    slab("monitor_upright", 5.2 * CM, 1.7 * CM, 27 * CM, dark, radius=0.8 * CM, edge=0.1 * CM, steps=8, col=col, parent=root, loc=(0, 6.4 * CM, 0.6 * CM))
    slab("monitor_collar", 6.4 * CM, 2.9 * CM, 0.35 * CM, dark, radius=1.2 * CM, edge=0.1 * CM, steps=8, col=col, parent=root, loc=(0, 6.4 * CM, 0.66 * CM))
    w, h, low = 61.2 * CM, 36.2 * CM, 6.6 * CM
    # the panel's own frame: x right, y up the screen, z out of it
    panel = pivot("monitor_panel", col, root, (0, 0, low + h / 2), (90 - 3.0, 0, 0))
    slab("monitor_back", w, h, 1.15 * CM, shell, radius=0.45 * CM, edge=0.22 * CM, seg=4, steps=8, col=col, parent=panel, loc=(0, 0, -1.2 * CM))
    slab("monitor_hump", 40 * CM, 23 * CM, 3.0 * CM, shell, radius=2.5 * CM, edge=1.1 * CM, seg=5, steps=8, col=col, parent=panel, loc=(0, -1 * CM, -3.6 * CM))
    box("monitor_hinge", (9 * CM, 9 * CM, 2.4 * CM), dark, (0, -1 * CM, -4.4 * CM), bevel=0.3 * CM, seg=3, col=col, parent=panel)
    side, chin = 0.18 * CM, 1.5 * CM
    prism("monitor_lip", rounded(w, h, 0.45 * CM, 8), 0.12 * CM, shell, (0, 0, 0), bevel=0.03 * CM,
          holes=[rounded(w - 2 * side, h - side - chin, 0.22 * CM, 6, 0, (chin - side) / 2)], col=col, parent=panel)
    gw, gh, gy = w - 2 * side - 0.01 * CM, h - side - chin - 0.01 * CM, (chin - side) / 2
    slab("monitor_border", gw, gh, 0.03 * CM, flat("monitor_black", (0.0035, 0.0035, 0.004), 0.33, 0.5), radius=0.2 * CM, edge=0.003 * CM, seg=1, col=col, parent=panel, loc=(0, gy, -0.02 * CM))
    screen = slab("screen", 59.8 * CM, 33.6 * CM, 0.01 * CM, lcd(), radius=0.02 * CM, edge=0.002 * CM, seg=1, steps=2, col=col, parent=panel, loc=(0, gy, 0.002 * CM))
    screen.color = (1, 1, 1, 0)
    cylinder("monitor_led", 0.055 * CM, 0.03 * CM, glow((1.0, 0.93, 0.82), 0.7, "standby"), (w / 2 - 2.4 * CM, -h / 2 + 0.62 * CM, 0.065 * CM), verts=16, bevel=0, col=col, parent=panel)
    black = rubber()
    for i, x in enumerate((-1.1, 0.9)):
        cable("monitor_cable", [(x * CM, 7.6 * CM, 17 * CM), (x * CM, 8.4 * CM, 9 * CM), ((x - 0.6) * CM, 9.6 * CM, 2.2 * CM), ((x - 2.5 + 2 * i) * CM, 12.5 * CM, 0.32 * CM),
                                ((x - 5 + 7 * i) * CM, 16.5 * CM, 0.32 * CM), ((x - 5.5 + 9 * i) * CM, 20.5 * CM, -0.4 * CM), ((x - 5.5 + 9 * i) * CM, 21.5 * CM, -12 * CM)], 0.27 * CM, black, col, root)
    return root, panel, screen


# ------------------------------------------------------------------------------- keyboard and mouse
U = 19.05 * MM
KEYS = [
    [("esc", 1)] + [(f"f{i}", 1) for i in range(1, 13)] + [("prt", 1), ("ins", 1), ("del", 1)],
    [(c, 1) for c in "`1234567890-="] + [("back", 2), ("home", 1)],
    [("tab", 1.5)] + [(c, 1) for c in "QWERTYUIOP[]"] + [("\\", 1.5), ("pgup", 1)],
    [("caps", 1.75)] + [(c, 1) for c in "ASDFGHJKL;'"] + [("enter", 2.25), ("pgdn", 1)],
    [("shift", 2.25)] + [(c, 1) for c in "ZXCVBNM,./"] + [("shift", 1.75), ("up", 1), ("end", 1)],
    [("ctrl", 1.25), ("fn", 1.25), ("alt", 1.25), ("", 6.25), ("alt", 1), ("menu", 1), ("ctrl", 1), ("left", 1), ("down", 1), ("right", 1)],
]


def keycap(u, mat):
    """A low cap: straight skirt, soft shoulder, a shallow dish for the finger. Stands on z = 0."""
    w, d, h = u * U - 1.7 * MM, U - 1.7 * MM, 4.6 * MM
    rings = []
    for inset, r, z in ((0.25, 1.6, 0), (0, 1.7, 0.25), (0.35, 1.9, 2.6), (0.65, 2.1, 3.9), (0.85, 2.2, 4.32), (1.15, 2.2, 4.55), (1.55, 2.1, 4.6)):
        rings.append([(x, y, z * MM) for x, y in rounded(w - 2 * inset * MM, d - 2 * inset * MM, r * MM, 5)])
    tw, td = w - 3.1 * MM, d - 3.1 * MM
    for k in (0.9, 0.72, 0.5, 0.25):
        rings.append([(x, y, h - 0.42 * MM * (1 - k * k) ** 1.0) for x, y in rounded(tw * k + (tw - td) * (1 - k), td * k, 2.1 * MM * k, 5)])
    key = ("keycap", u, mat.name)
    if key not in _meshes:
        _meshes[key] = loft("keycap", rings, mat).data
        bpy.data.objects.remove(bpy.data.objects["keycap"])
    return _meshes[key]


def legends(items, mat, col, parent):
    """All printing on the keys as one mesh. items: (text, size, x, y, z)."""
    verts, faces = [], []
    for body, size, x, y, z in items:
        if body in ("up", "down", "left", "right"):
            a0 = dict(up=90, down=-90, left=180, right=0)[body]
            pts = [(size * 0.42 * math.cos(math.radians(a0 + k)), size * 0.42 * math.sin(math.radians(a0 + k))) for k in (0, 128, 232)]
            faces.append(tuple(range(len(verts), len(verts) + 3)))
            verts += [(x + px, y + py, z) for px, py in pts]
            continue
        o = text(body, size, mat, lift=0, col=col)
        me = bpy.data.meshes.new_from_object(o)
        base = len(verts)
        verts += [(v.co.x + x, v.co.y + y, z) for v in me.vertices]
        faces += [tuple(base + i for i in p.vertices) for p in me.polygons]
        curve = o.data
        bpy.data.objects.remove(o)
        bpy.data.curves.remove(curve)
        bpy.data.meshes.remove(me)
    return mesh_object("key_legends", verts, faces, mat, col, parent)


def keyboard(col, parent, loc, turn):
    root = pivot("keyboard", col, parent, loc, (0, 0, turn))
    body = anodized((0.055, 0.057, 0.06), 0.40, name="keyboard_body")
    deck = pivot("keyboard_deck", col, root, (0, 0, 0.42 * CM), (3.6, 0, 0))
    w, d, t = 16 * U + 0.9 * CM, 6 * U + 0.9 * CM, 0.8 * CM
    slab("keyboard_case", w, d, t, body, radius=0.75 * CM, edge=0.16 * CM, seg=4, steps=10, col=col, parent=deck, loc=(0, d / 2, 0))
    slab("keyboard_well", 16 * U + 0.1 * CM, 6 * U + 0.1 * CM, 0.03 * CM, flat("keyboard_well", (0.006, 0.006, 0.0065), 0.6), radius=0.25 * CM, edge=0.01 * CM, seg=1, col=col, parent=deck, loc=(0, d / 2, t))
    for x in (-1, 1):
        cylinder("keyboard_foot", 0.45 * CM, 0.52 * CM, rubber(), (x * (w / 2 - 2.2 * CM), 1.4 * CM, 0.26 * CM), bevel=0.03 * CM, col=col, parent=root)
        slab("keyboard_riser", 5 * CM, 0.9 * CM, 1.12 * CM, rubber(), radius=0.3 * CM, edge=0.1 * CM, col=col, parent=root, loc=(x * (w / 2 - 4 * CM), d - 1.4 * CM, 0))
    light, dark, print_ = keycap_plastic(0.036), keycap_plastic(0.021), ink((0.42, 0.42, 0.41))
    items, rnd = [], random.Random(4)
    for r, row in enumerate(KEYS):
        x, y = -8 * U, d / 2 + (2.5 - r) * U
        for label, u in row:
            special = u > 1 and label != "" or label in ("esc", "prt", "ins", "del", "home", "pgup", "pgdn", "end", "up", "down", "left", "right", "alt", "menu", "ctrl")
            cx, z = x + u * U / 2, t + 0.17 * CM
            o = bpy.data.objects.new("key", keycap(u, dark if special else light))
            put(o, col, deck, (cx, y, z), (rnd.uniform(-0.25, 0.25), rnd.uniform(-0.25, 0.25), 0))
            if label:
                items.append((label, (3.9 if len(label) == 1 else 2.5) * MM, cx, y, z + 4.26 * MM))
            x += u * U
    if os.path.isdir(FONTS):
        legends(items, print_, col, deck)
    return root


def mouse(col, parent, loc, turn):
    """A plain two-button mouse. One lofted shell, front towards +Y, with parting lines between the buttons and behind them."""
    root = pivot("mouse", col, parent, loc, (0, 0, turn))
    L, W, split = 5.6, 3.05, 0.14                            # half length and half width in cm; where the buttons end
    back = curve((-1.0, 0.75), (-0.9, 1.62), (-0.72, 2.45), (-0.45, 3.10), (-0.15, 3.38), (0.15, 3.28), (0.45, 2.82), (0.72, 2.22), (0.9, 1.75), (1.0, 1.25))
    def half(s):
        return W * (1 - abs(s) ** 3.0) ** (1 / 2.5) * (0.955 + 0.045 * math.cos((s + 0.35) * 3.4)) + 0.01
    def skin(x, s):
        c = min(1.0, abs(x) / half(s))
        return 0.38 + (back(s) - 0.38) * (1 - c ** 2.7) ** (1 / 2.1)
    stops = sorted([math.sin(q * math.pi / 2) * 0.9993 for q in np.linspace(-1, 1, 81)] + [split + q for q in (-0.011, -0.0045, 0, 0.0045, 0.011)])
    cross = [math.cos(math.pi * i / 30) for i in range(31)]
    rings = []
    for s in stops:
        w = half(s)
        seam = (-0.05, -0.02, 0.02, 0.05) if w > 0.6 else [w * q for q in (-0.05, -0.02, 0.02, 0.05)]
        xs = sorted([w * c for c in cross if abs(c) > 1e-9] + [0.0, *seam])
        ring = []
        for x in reversed(xs):
            groove = 0.10 if (s > split and abs(x) < 0.03) or (abs(s - split) < 0.005 and abs(x) < 0.90 * w) else 0.0
            ring.append((x, s * L, skin(x, s) - groove))
        ring += [(-w * 0.975, s * L, 0.16), (-w * 0.92, s * L, 0.07), (w * 0.92, s * L, 0.07), (w * 0.975, s * L, 0.16)]
        rings.append([(x * CM, y * CM, z * CM) for x, y, z in ring])
    loft("mouse_shell", rings, plastic(0.019, 0.47, "mouse_shell"), col=col, parent=root, angle=38)
    # the wheel stands in a slot that follows the shell
    at, long, wide = 0.55, 1.35, 0.44
    pill = [(x, at + y / L) for x, y in rounded(2 * wide, 2 * long, wide * 0.99, 8)]
    slot = [[(cx * k * CM, (at + (s - at) * k) * L * CM, (skin(cx * k, at + (s - at) * k) + 0.018 * (k < 0.99)) * CM) for cx, s in pill] for k in (1.0, 0.97, 0.6, 0.2)]
    loft("mouse_slot", slot, flat("mouse_slot", (0.004, 0.004, 0.004), 0.6), col=col, parent=root)
    lathe("mouse_wheel", [(r * CM, z * CM) for r, z in [(0.8, -0.29), (1.04, -0.27), (1.10, -0.16), (1.10, 0.16), (1.04, 0.27), (0.8, 0.29), (0.8, -0.29)]], rubber(), 48,
          (0, at * L * CM, (back(at) - 0.80) * CM), (0, 90, 0), col=col, parent=root)
    return root


# ------------------------------------------------------------------------------ mug, notebook, plant

def mug(col, parent, loc, turn):
    root = pivot("mug", col, parent, loc, (0, 0, turn))
    g = glaze()
    out = [(0, 0.35), (2.7, 0.35), (2.85, 0.1), (3.05, 0.0), (3.3, 0.05), (3.62, 0.35), (3.86, 0.9), (3.98, 1.7), (4.05, 3.0), (4.08, 5.5), (4.08, 8.2), (4.05, 9.0), (3.98, 9.22), (3.87, 9.32), (3.74, 9.28), (3.66, 9.12),
           (3.62, 8.6), (3.60, 6.0), (3.55, 2.4), (3.40, 1.4), (3.0, 0.9), (2.2, 0.75), (0, 0.72)]
    lathe("mug_body", [(r * CM, z * CM) for r, z in out], g, 96, angle=60, col=col, parent=root)
    path = smooth([(3.75, 0, 7.75), (4.7, 0, 8.05), (6.1, 0, 7.55), (6.75, 0, 5.9), (6.35, 0, 4.0), (5.2, 0, 2.75), (3.8, 0, 2.35)], 8)
    tube("mug_handle", [p * CM for p in path], lambda t: (0.62 + 0.28 * abs(2 * t - 1) ** 3.5) * CM, g, 20, 0.62, up=(1, 0, 0.001), col=col, parent=root)
    coffee = flat("coffee", (0.012, 0.005, 0.002), 0.04, 0.5)
    lathe("mug_coffee", [(0, 6.55), (3.3, 6.55), (3.52, 6.58), (3.61, 6.66)], coffee, 64, angle=80, col=col, parent=root).data.transform(Matrix.Scale(CM, 4))
    return root


def notebook(col, parent, loc, turn):
    """A5, cloth boards, rounded corners, an elastic, a pen on top."""
    root = pivot("notebook", col, parent, loc, (0, 0, turn))
    def cloth(n, l, b, m):
        setp(b, base=(0.019, 0.023, 0.024), rough=0.72, spec=0.35)
        v = wear(n, l, b, 0.68, 0.08, 1.2)
        _bump(n, l, b, _noise(n, l, v, 150, 3), 0.35, 0.0025)
    def paper(n, l, b, m):
        setp(b, base=(0.62, 0.57, 0.47), rough=0.85, spec=0.2)
        _bump(n, l, b, _noise(n, l, _coords(n, l, (0.8, 0.8, 160)), 1, 2), 0.6, 0.004)
    cloth, paper = material("cloth", cloth), material("paper", paper)
    w, h = 14.6 * CM, 21.2 * CM
    slab("notebook_back", w, h, 0.22 * CM, cloth, radius=0.7 * CM, edge=0.07 * CM, steps=8, col=col, parent=root)
    slab("notebook_pages", w - 0.7 * CM, h - 0.6 * CM, 1.0 * CM, paper, radius=0.5 * CM, edge=0.02 * CM, seg=1, steps=8, col=col, parent=root, loc=(-0.12 * CM, 0, 0.2 * CM))
    slab("notebook_front", w, h, 0.22 * CM, cloth, radius=0.7 * CM, edge=0.07 * CM, steps=8, col=col, parent=root, loc=(0, 0, 1.18 * CM), rot=(0, -0.35, 0))
    slab("notebook_spine", 0.3 * CM, h, 1.36 * CM, cloth, radius=0.14 * CM, edge=0.1 * CM, col=col, parent=root, loc=(-w / 2 + 0.13 * CM, 0, 0.02 * CM))
    slab("notebook_elastic", 0.55 * CM, h + 0.1 * CM, 1.52 * CM, flat("elastic", (0.012, 0.012, 0.013), 0.9, 0.2), radius=0.05 * CM, edge=0.04 * CM, col=col, parent=root, loc=(w / 2 - 1.6 * CM, 0, -0.01 * CM))
    pen = pivot("pen", col, root, (-1.2 * CM, 0.6 * CM, 1.44 * CM + 0.47 * CM), (0, 90, 62))
    black, steel = anodized((0.022, 0.022, 0.024), 0.42, name="pen_black"), metal("steel")
    body = [(0, -7.0), (0.06, -7.0), (0.09, -6.8), (0.20, -6.1), (0.21, -6.05)]
    lathe("pen_tip", [(r * CM, z * CM) for r, z in body], steel, 32, col=col, parent=pen)
    lathe("pen_barrel", [(r * CM, z * CM) for r, z in [(0.21, -6.06), (0.36, -5.0), (0.44, -3.6), (0.47, -1.5), (0.47, 5.7), (0.45, 5.78), (0, 5.8)]], black, 40, col=col, parent=pen)
    lathe("pen_ring", [(r * CM, z * CM) for r, z in [(0.46, 1.0), (0.485, 1.03), (0.485, 1.32), (0.46, 1.35)]], steel, 40, col=col, parent=pen)
    lathe("pen_knob", [(r * CM, z * CM) for r, z in [(0.24, 5.7), (0.24, 6.65), (0.20, 6.75), (0, 6.77)]], steel, 32, col=col, parent=pen)
    slab("pen_clip", 0.10 * CM, 0.34 * CM, 4.1 * CM, steel, radius=0.04 * CM, edge=0.03 * CM, col=col, parent=pen, loc=(-0.60 * CM, 0, 1.6 * CM))
    slab("pen_clip_root", 0.28 * CM, 0.34 * CM, 0.35 * CM, steel, radius=0.04 * CM, edge=0.03 * CM, col=col, parent=pen, loc=(-0.52 * CM, 0, 5.35 * CM))
    return root


def leaf_mesh(k, mat):
    """A round blade held near its middle: one unit across the radius, the stalk meets it at the origin, facing +Z."""
    rnd = random.Random(70 + k)
    rings, spokes = 10, 40
    p = [rnd.uniform(0, 6.28) for _ in range(5)]
    cup, wave = rnd.uniform(-0.10, 0.10), rnd.uniform(0.03, 0.075)
    verts, faces = [(0, 0, 0)], []
    for i in range(1, rings + 1):
        u = i / rings
        for j in range(spokes):
            a = 2 * math.pi * j / spokes
            R = 1 + 0.045 * math.cos(a) + 0.015 * math.cos(3 * a + p[0]) + 0.010 * math.cos(5 * a + p[1])
            x, y = u * (0.20 + R * math.cos(a)), u * R * math.sin(a) * 0.97
            r = math.hypot(x, y)
            z = cup * r * r + wave * r * r * math.cos(2 * a + p[2]) + 0.35 * wave * r ** 3 * math.cos(5 * a + p[3]) + 0.05 * (1 - math.exp(-(r / 0.16) ** 2)) - 0.05 * _step(0.8, 1.0, u) * u
            verts.append((x, y, z))
    for j in range(spokes):
        faces.append((0, 1 + j, 1 + (j + 1) % spokes))
    for i in range(rings - 1):
        for j in range(spokes):
            a, b = 1 + i * spokes + j, 1 + i * spokes + (j + 1) % spokes
            faces.append((a, a + spokes, b + spokes, b))
    o = mesh_object("leaf", verts, faces, mat, angle=80)
    me = o.data
    bpy.data.objects.remove(o)
    return me


def plant(col, parent, loc, turn=0, light=(-0.8, -0.35, 0.5), count=27, seed=5):
    """A pancake plant in a plain pot: round leaves on thin stalks, spiralling up a short stem and leaning to the window."""
    root = pivot("plant", col, parent, loc, (0, 0, turn))
    rnd = random.Random(seed)
    def clay(n, l, b, m):
        setp(b, base=(0.30, 0.285, 0.265), rough=0.8, spec=0.3)
        v = wear(n, l, b, 0.78, 0.08, 2)
        _bump(n, l, b, _noise(n, l, v, 60, 4, 0.7), 0.25, 0.004)
    clay = material("pot_clay", clay)
    lathe("pot", [(r * CM, z * CM) for r, z in [(0, 0.9), (4.1, 0.9), (4.35, 0.98), (4.45, 1.2), (5.35, 9.6), (5.36, 9.9), (5.28, 10.05), (5.05, 10.08), (4.9, 9.95), (4.86, 9.6), (4.75, 8.4), (0, 8.4)]], clay, 96, col=col, parent=root)
    lathe("saucer", [(r * CM, z * CM) for r, z in [(0, 0), (4.9, 0), (5.1, 0.1), (5.7, 1.1), (5.72, 1.28), (5.6, 1.36), (5.45, 1.3), (4.95, 0.62), (0, 0.6)]], clay, 96, col=col, parent=root)
    n, verts, faces = 26, [], []
    for i in range(n):
        for j in range(40):
            r, a = 4.83 * CM * (i + 0.02) / (n - 1), 2 * math.pi * j / 40
            verts.append((r * math.cos(a), r * math.sin(a), (8.9 + rnd.gauss(0, 0.07) + 0.35 * math.cos(1.5 * r / CM / 4.8)) * CM))
    for i in range(n - 1):
        for j in range(40):
            k = (j + 1) % 40
            faces.append((i * 40 + j, i * 40 + 40 + j, i * 40 + 40 + k, i * 40 + k))
    mesh_object("soil", verts, faces, soil(), col, root, angle=180)
    bark = flat("stem", (0.10, 0.085, 0.045), 0.8)
    stalk = flat("stalk", (0.17, 0.17, 0.055), 0.45, 0.5)
    stem = smooth([(0, 0, 8.6), (0.25, 0.1, 11.5), (-0.1, 0.25, 14.2), (-0.35, 0.1, 16.2)], 8)
    tube("stem", [p * CM for p in stem], lambda t: (0.52 - 0.22 * t) * CM, bark, 14, col=col, parent=root)
    leaves, green = [leaf_mesh(k, leaf()) for k in range(6)], None
    sun = Vector(light).normalized()
    for i in range(count):
        t = i / (count - 1)                                # 0 is the oldest, at the bottom
        a = math.radians(137.508 * i + rnd.uniform(-9, 9))
        start = stem[int((0.22 + 0.76 * t) * (len(stem) - 1))]
        lift = math.radians(12 + 62 * t ** 1.25 + rnd.uniform(-7, 7))
        reach = (4.5 + 8.6 * math.sin(math.pi * (0.16 + 0.72 * (1 - t)))) * rnd.uniform(0.85, 1.1)
        out = Vector((math.cos(a), math.sin(a), 0))
        d = out * math.cos(lift) + Vector((0, 0, math.sin(lift)))
        mid = start + d * reach * 0.5 + Vector((0, 0, 0.5))
        end = start + d * reach + sun * reach * 0.12 + Vector((0, 0, -0.9 * (1 - t)))
        path = smooth([start, start + d * reach * 0.2, mid, end], 6)
        tube("stalk", [p * CM for p in path], lambda u: (0.135 - 0.04 * u) * CM, stalk, 8, col=col, parent=root)
        tip = (path[-1] - path[-3]).normalized()
        normal = (tip * 0.55 + Vector((0, 0, 0.65)) + sun * 0.55 + Vector([rnd.gauss(0, 0.13) for _ in range(3)])).normalized()
        size = (1.25 + 2.05 * math.sin(math.pi * (0.10 + 0.62 * (1 - t))) ** 1.1) * rnd.uniform(0.9, 1.08)
        droop = (out - normal * out.dot(normal)).normalized()
        frame = Matrix((droop, normal.cross(droop), normal)).transposed().to_4x4()
        o = put(bpy.data.objects.new("leaf", leaves[i % 6]), col, root)
        o.matrix_local = Matrix.Translation(path[-1] * CM) @ frame @ Matrix.Scale(size * CM, 4)
    return root


# ---------------------------------------------------------------------------------- the room's shell

def shell(col, parent):
    """Walls, ceiling, floor, the window. Behind the camera it is there for the light to bounce in and for glass to mirror."""
    root = pivot("shell", col, parent)
    paint, plain = plaster(), flat("paint", (0.72, 0.70, 0.66), 0.85, 0.2)
    x0, x1, y0, y1, z0, z1 = WALL_X, 21.0, -30.0, WALL_Y, FLOOR, CEIL
    def quad(name, a, b, c, d, mat):
        return mesh_object(name, [a, b, c, d], [(0, 1, 2, 3)], mat, col, root)
    quad("wall_desk", (x0, y1, z0), (x1, y1, z0), (x1, y1, z1), (x0, y1, z1), paint)
    quad("wall_back", (x1, y0, z0), (x0, y0, z0), (x0, y0, z1), (x1, y0, z1), plain)
    quad("wall_right", (x1, y1, z0), (x1, y0, z0), (x1, y0, z1), (x1, y1, z1), plain)
    quad("ceiling", (x0, y1, z1), (x1, y1, z1), (x1, y0, z1), (x0, y0, z1), flat("ceiling", (0.80, 0.79, 0.77), 0.9, 0.1))
    quad("floor", (x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0), flat("floor", (0.115, 0.075, 0.048), 0.5, 0.4))
    (wy0, wy1), (wz0, wz1), t = WIN_Y, WIN_Z, 0.3
    for name, ya, yb, za, zb in (("near", y0, wy0, z0, z1), ("far", wy1, y1, z0, z1), ("low", wy0, wy1, z0, wz0), ("high", wy0, wy1, wz1, z1)):
        box("wall_window_" + name, (t, yb - ya, zb - za), plain, (x0 - t / 2, (ya + yb) / 2, (za + zb) / 2), bevel=0, col=col, parent=root)
    white = flat("window_paint", (0.70, 0.69, 0.66), 0.4, 0.5)
    bars = [((wy0 + wy1) / 2, z, wy1 - wy0, s) for z, s in [(wz0 + 0.2, 0.5), (wz1 - 0.2, 0.5)] + [(r, 0.46) for r in RAILS]]
    ups = [(y, (wz0 + wz1) / 2, s, wz1 - wz0) for y, s in [(wy0 + 0.2, 0.5), (wy1 - 0.15, 0.4)] + [(m, 0.9) for m in MULLIONS] + [(m, 0.46) for m in STILES]]
    for y, z, w, h in bars + ups:
        o = box("window_bar", (0.35, w, h), white, (x0 - 0.22, y, z), bevel=0.03, col=col, parent=root)
        o.visible_shadow = False                      # what the sun sees of the window is the mask below
    box("window_sill", (1.7, wy1 - wy0 + 0.6, 0.22), white, (x0 + 0.65, (wy0 + wy1) / 2, wz0 - 0.12), bevel=0.05, seg=3, col=col, parent=root)

    def pane(n, l, b, m):
        t = n.new("ShaderNodeTexImage")
        t.image = _texture("window.png", lambda: _save("window.png", np.repeat(draw_window()[..., None], 3, 2)))
        t.image.colorspace_settings.name = "Non-Color"
        t.interpolation = "Cubic"
        t.extension = "EXTEND"
        uv, clear = n.new("ShaderNodeTexCoord"), n.new("ShaderNodeBsdfTransparent")
        l.new(uv.outputs["UV"], t.inputs["Vector"])
        l.new(t.outputs["Color"], clear.inputs[0])
        l.new(clear.outputs[0], next(x for x in n if x.type == "OUTPUT_MATERIAL").inputs["Surface"])
    x = x0 - 0.16
    mask = mesh_object("window_mask", [(x, wy0, wz0), (x, wy1, wz0), (x, wy1, wz1), (x, wy0, wz1)], [(0, 1, 2, 3)], material("window_mask", pane), col, root,
                       uv=lambda c: ((c.y - wy0) / (wy1 - wy0), (c.z - wz0) / (wz1 - wz0)))
    mask.visible_camera = mask.visible_diffuse = mask.visible_glossy = mask.visible_transmission = mask.visible_volume_scatter = False
    return root


# --------------------------------------------------------------------------------------------- light

# Powers of the lights that are never quite out are interpolated as logarithms, the way the eye reads them.
SKY = curve((0, math.log(26)), (0.25, math.log(70)), (0.45, math.log(330)), (0.6, math.log(1000)), (0.8, math.log(2600)), (1, math.log(4200)))
SKY_COLOR = curve((0, (0.40, 0.58, 1.0)), (0.3, (0.36, 0.52, 1.0)), (0.5, (0.62, 0.66, 1.0)), (0.62, (0.86, 0.74, 0.92)), (0.8, (0.80, 0.86, 1.0)), (1, (0.70, 0.84, 1.0)))
MOON = curve((0, 0.36), (0.12, 0.34), (0.42, 0.0), (1, 0.0))
SUN = curve((0, 0.0), (0.40, 0.0), (0.55, 2.4), (0.75, 9.0), (1, 21.0))
SUN_COLOR = curve((0, (1.0, 0.42, 0.20)), (0.45, (1.0, 0.42, 0.20)), (0.6, (1.0, 0.52, 0.28)), (0.8, (1.0, 0.66, 0.40)), (1, (1.0, 0.77, 0.53)))
SUN_HEIGHT = curve((0, 1.0), (0.4, 1.4), (0.55, 4.0), (0.8, 10.5), (1, 15.0))
SUN_TURN = curve((0, 35.0), (0.4, 35.0), (1, 30.0))
LAMP = curve((0, 26.0), (0.2, 22.0), (0.55, 0.0), (1, 0.0))
HALL = curve((0, 60.0), (0.2, 52.0), (0.55, 0.0), (1, 0.0))
AIR = curve((0, math.log(0.0006)), (0.5, math.log(0.004)), (1, math.log(0.02)))
MOON_AIM = (16.0, 18.0)


def heading(turn, height):
    """The way light travels when its source stands `height` degrees up and shines `turn` degrees in from the wall's own line."""
    a, e = math.radians(turn), math.radians(height)
    return Vector((math.cos(e) * math.cos(a), math.cos(e) * math.sin(a), -math.sin(e)))


def look(t):
    """Every light at time t, as plain numbers: name -> (power, colour)."""
    return dict(sky=(math.exp(SKY(t)), SKY_COLOR(t)), moon=(MOON(t), (0.50, 0.68, 1.0)), sun=(SUN(t), SUN_COLOR(t)),
                lamp=(LAMP(t), (1.0, 0.60, 0.30)), hall=(HALL(t), (1.0, 0.66, 0.38)), air=(math.exp(AIR(t)), SKY_COLOR(t)))


def lights(col, parent):
    def add(name, kind, loc=(0, 0, 0), aim=None, **values):
        d = bpy.data.lights.new("room_" + name, kind)
        for k, v in values.items():
            setattr(d, k, v)
        o = put(bpy.data.objects.new("room_" + name, d), col, parent, loc)
        if aim is not None:
            o.rotation_euler = Vector(aim).to_track_quat("-Z", "Y").to_euler()
        return o
    (y0, y1), (z0, z1) = WIN_Y, WIN_Z
    out = dict(
        sky=add("sky", "AREA", (WALL_X - 0.75, (y0 + y1) / 2, (z0 + z1) / 2), (1, 0, 0), shape="RECTANGLE", size=y1 - y0, size_y=z1 - z0),
        sun=add("sun", "SUN", (-24, -14, 12), heading(30, 15), angle=math.radians(1.1)),
        moon=add("moon", "SUN", (-24, -10, 14), heading(*MOON_AIM), angle=math.radians(4.0)),
        lamp=add("lamp", "POINT", (14.6, 1.2, 2.6), shadow_soft_size=1.1),
        # a door standing open to a lit hall, behind the camera on the right: what the dark screen has to mirror at night
        hall=add("hall", "AREA", (15.0, -29.7, 2.4), (0, 1, 0), shape="RECTANGLE", size=8.0, size_y=19.0))
    w = bpy.context.scene.world or bpy.data.worlds.new("world")
    bpy.context.scene.world = w
    w.use_nodes = True
    air = next(n for n in w.node_tree.nodes if n.type == "BACKGROUND")

    def set_time(t):
        """0 is deep night, 0.4 the blue hour, 0.55 the first sun on the wall, 1 a clear morning."""
        now = look(max(0.0, min(1.0, t)))
        for name, o in out.items():
            o.data.energy, o.data.color = now[name][0], now[name][1]
        out["sun"].rotation_euler = heading(SUN_TURN(t), SUN_HEIGHT(t)).to_track_quat("-Z", "Y").to_euler()
        air.inputs[0].default_value = (*now["air"][1], 1)
        air.inputs[1].default_value = now["air"][0]
        return now
    return out, set_time


# --------------------------------------------------------------------------------------------- build

PC_AT, PC_TURN = (2.6, 1.0, 0.0), -14.0
CAMERA = dict(loc=(-2.6, -13.5, 4.3), target=(0.1, 0.8, 1.9), lens=42)


def build(col, parent=None):
    root = pivot("room", col, parent)
    shell(col, root)
    parts = dict(root=root, desk=desk(col, root))
    parts["monitor"], parts["monitor_panel"], parts["screen"] = monitor(col, root, (-3.15, 1.85, 0), 8)
    parts["keyboard"] = keyboard(col, root, (-3.1, -2.55, 0), 1.5)
    parts["mouse"] = mouse(col, root, (-0.98, -1.95, 0), 7)
    parts["mug"] = mug(col, root, (-0.62, 0.05, 0), -38)
    parts["notebook"] = notebook(col, root, (-5.35, 0.2, 0), 9)
    parts["plant"] = plant(col, root, (6.45, 2.55, 0))
    parts["pc_anchor"] = pivot("pc_anchor", col, root, PC_AT, (0, 0, PC_TURN))
    parts["lights"], parts["set_time"] = lights(col, root)
    parts["set_time"](0)
    return parts


# ------------------------------------------------------------------------------------------ look-dev

def stand_in(col, parent):
    """A plain dark box where the PC goes, open to the eye through its glass, with a weak warm light in it."""
    steel = powder_steel(0.014)
    w, d, h, t = 4.5, 2.2, 4.7, 0.05
    body = pivot("pc", col, parent)
    for s, p in (((w, d, t), (0, 0, 0.2)), ((w, d, t), (0, 0, h - t / 2)), ((t, d, h - 0.2), (-w / 2 + t / 2, 0, h / 2 + 0.1)), ((t, d, h - 0.2), (w / 2 - t / 2, 0, h / 2 + 0.1)), ((w, t, h - 0.2), (0, d / 2 - t / 2, h / 2 + 0.1))):
        box("pc_side", s, steel, p, bevel=0.02, seg=3, col=col, parent=body)
    for s, p in (((w, 0.12, 0.16), (0, -d / 2 + 0.06, h - 0.08)), ((w, 0.12, 0.16), (0, -d / 2 + 0.06, 0.26)), ((0.16, 0.12, h - 0.2), (-w / 2 + 0.08, -d / 2 + 0.06, h / 2 + 0.1)), ((0.16, 0.12, h - 0.2), (w / 2 - 0.08, -d / 2 + 0.06, h / 2 + 0.1))):
        box("pc_frame", s, steel, p, bevel=0.03, seg=3, col=col, parent=body)
    for x in (-1.8, 1.8):
        for y in (-0.8, 0.8):
            cylinder("pc_foot", 0.2, 0.18, rubber(), (x, y, 0.09), col=col, parent=body)
    box("pc_glass", (w - 0.02, 0.04, h - 0.24), glass(), (0, -d / 2 - 0.02, h / 2 + 0.1), bevel=0.006, col=col, parent=body)
    box("pc_card", (3.0, 1.3, 0.5), plastic(0.02, 0.4), (-0.55, 0.05, 1.9), bevel=0.05, seg=3, col=col, parent=body)
    box("pc_tower", (0.6, 1.4, 1.5), anodized((0.4, 0.4, 0.41), 0.35), (-0.9, 0.1, 3.3), bevel=0.02, col=col, parent=body)
    box("pc_shroud", (4.2, 2.0, 0.85), steel, (0, 0, 0.65), bevel=0.03, seg=3, col=col, parent=body)
    for i in range(10):
        box("ember", (0.05, 0.03, 0.05), glow(power=14.0), (-0.9 + 0.09 * (i % 5), -0.62, 1.86 + 0.09 * (i // 5)), bevel=0.004, col=col, parent=body)
    d_ = bpy.data.lights.new("pc_light", "POINT")
    d_.energy, d_.color, d_.shadow_soft_size = 6.0, (1.0, 0.62, 0.36), 0.25
    o = put(bpy.data.objects.new("pc_light", d_), col, body, (0.6, -0.3, 3.9))
    o.visible_camera = o.visible_glossy = o.visible_transmission = False
    return body


def groups(scene, room):
    """One render, one layer per light: the balance can then be tuned without rendering again."""
    vl = bpy.context.view_layer
    lit = dict(room["lights"])
    second = bpy.data.objects.new("room_sun_low", room["lights"]["sun"].data.copy())
    scene.collection.objects.link(second)
    second.rotation_euler = heading(SUN_TURN(0.55), SUN_HEIGHT(0.55)).to_track_quat("-Z", "Y").to_euler()
    room["lights"]["sun"].rotation_euler = heading(SUN_TURN(1), SUN_HEIGHT(1)).to_track_quat("-Z", "Y").to_euler()
    lit["dawn"] = second
    for name, power in GROUP_POWER.items():
        vl.lightgroups.add(name=name)
        if name in lit:
            lit[name].lightgroup = name
            lit[name].data.energy, lit[name].data.color = power, (1, 1, 1)
    for o in scene.objects:
        if o.name.startswith(("ember", "pc_light")):
            o.lightgroup = "pc"
    vl.cycles.denoising_store_passes = True
    s = scene.render.image_settings
    if hasattr(s, "media_type"):
        s.media_type = "MULTI_LAYER_IMAGE"
    s.file_format = "OPEN_EXR_MULTILAYER"
    s.color_depth = "16"
    s.exr_codec = "ZIP"


def shoot_all(jobs, res, samples):
    """Like kit.shoot, but keeps the lock for a handful of short renders. jobs: (path, function that sets the scene)."""
    s = bpy.context.scene
    s.render.resolution_x, s.render.resolution_y = res
    s.render.resolution_percentage = 100
    s.cycles.samples = samples
    with open(os.path.join(WORK, "gpu.lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        t = time.time()
        for path, ready in jobs:
            ready()
            s.render.filepath = path
            bpy.ops.render.render(write_still=True)
    print(f"SHOT {len(jobs)} stills {res[0]}x{res[1]} {samples}spp {time.time() - t:.1f}s: " + " ".join(os.path.basename(p) for p, _ in jobs), flush=True)


# look-dev close-ups: camera, target, lens
VIEWS = dict(
    wide=(CAMERA["loc"], CAMERA["target"], CAMERA["lens"]),
    keys=((-3.4, -6.4, 2.2), (-2.9, -1.9, 0.1), 50),
    mouse=((-1.7, -4.4, 1.3), (-0.98, -1.85, 0.15), 60),
    mug=((-1.4, -4.0, 1.7), (-0.52, 0.05, 0.45), 60),
    book=((-4.9, -4.2, 2.1), (-5.2, 0.2, 0.1), 50),
    plant=((5.0, -4.5, 2.8), (6.4, 2.5, 1.2), 55),
    stand=((-2.4, -4.6, 1.8), (-2.6, 1.9, 0.7), 50),
    wood=((1.6, -8.0, 2.4), (2.4, -1.8, 0.0), 50),
    corner=((-1.6, -5.0, 4.4), (-0.3, 2.2, 3.8), 60),
)
GROUP_POWER = dict(sky=600.0, sun=6.0, dawn=6.0, moon=6.0, lamp=600.0, hall=3000.0, pc=0)

if __name__ == "__main__":
    args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    opt = dict(a.split("=", 1) for a in args if "=" in a)
    scene = reset()
    room = build(collection("room"))
    stand_in(collection("test"), room["pc_anchor"])
    camera(**CAMERA)
    out = os.path.join(WORK, "room", opt.get("out", "test"))
    res = tuple(int(q) for q in opt.get("res", "1280x720").split("x"))
    spp = int(opt.get("spp", 48))
    if "cam" in opt:                                  # cam=x,y,z,tx,ty,tz,lens
        q = [float(v) for v in opt["cam"].split(",")]
        camera(q[:3], q[3:6], q[6])
    if "part" in opt:                                 # part=x0,y0,x1,y1 of the frame, from the top left, 0..1
        x0, y0, x1, y1 = [float(v) for v in opt["part"].split(",")]
        r = scene.render
        r.use_border = r.use_crop_to_border = True
        r.border_min_x, r.border_max_x, r.border_min_y, r.border_max_y = x0, x1, 1 - y1, 1 - y0
    if "groups" in args:
        groups(scene, room)
        shoot(out + ".exr", res, spp)
    elif "stats" in args:
        pass
    else:
        jobs = []
        for view in opt.get("views", "wide").split(","):
            for t in opt.get("t", "0,1").split(","):
                jobs.append((f"{out}_{view}_{int(round(float(t) * 100)):03d}.png", lambda view=view, t=t: (camera(*VIEWS[view]), room["set_time"](float(t)))))
        shoot_all(jobs, res, spp)
    stats()
