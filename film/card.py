"""The graphics card: shroud with three fans, finned heatsink on a cold plate, populated board, backplate, bracket.

Lengths in this file are millimetres; Part.mesh() converts to Blender units. Frame: the PCB's component side is z = 0,
components and cooler on +Z, bracket at -X, gold fingers on -Y. Every pivot rests at (0, 0, 0), so the film can use plain
offsets along Z."""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import struct
import zlib

import kit
from kit import *

ART = os.path.join(WORK, "card", "textures")

FRONT, BACK = 46.5, -5.5                # the closed card is 52 mm thick
MID = 13.0                              # centre line of the cooler
FANS = (-96.4, -3.2, 90.0)
GPU = (5.0, 6.0)                        # centre of the processor package, 50 x 42
PCB = (-146.0, -56.0, 124.0, 56.0)      # 270 x 112
PCB_T = 1.6
PIPE_Y = [12 + (i - 2.5) * 13 for i in range(6)]        # where the pipes run in the outer fin stacks
PIPE_C = [GPU[1] + (i - 2.5) * 8 for i in range(6)]     # and side by side over the processor
PIPE_Z, PIPE_LOW = 20.0, 8.0
GAPS = (-49.8, 43.4)                    # between the fin stacks, in line with the gaps between the fans
MOUNT = [(GPU[0] + sx * 37.1, GPU[1] + sy * 31) for sx in (-1, 1) for sy in (-1, 1)]

# ------------------------------------------------------------------------------------------- geometry


class Part:
    """Geometry as arrays, so hundreds of small things can be placed and joined into one mesh with exact normals."""

    def __init__(self):
        self.mats, self.chunks, self._mesh = [], [], None

    def flat(self):
        if len(self.chunks) != 1:
            v, lv, ft, n, mi, base = [], [], [], [], [], 0
            for a, b, c, d, e in self.chunks:
                v.append(a), lv.append(b + base), ft.append(c), n.append(d), mi.append(e)
                base += len(a)
            self.chunks = [tuple(np.concatenate(x) for x in (v, lv, ft, n, mi))]
        return self.chunks[0]

    def add(self, other, at=(0, 0, 0), rot=0.0, m=None, scale=1.0):
        """Places a copy of another part: m is a 3 x 3 matrix, or rot turns it about Z (degrees)."""
        v, lv, ft, n, mi = other.flat()
        if m is None:
            c, s = math.cos(math.radians(rot)), math.sin(math.radians(rot))
            m = ((c, -s, 0), (s, c, 0), (0, 0, 1))
        r = np.array(m, float)
        slots = []
        for mat in other.mats:
            if mat not in self.mats:
                self.mats.append(mat)
            slots.append(self.mats.index(mat))
        self.chunks.append((v @ r.T * scale + np.array(at, float), lv, ft, n @ r.T, np.array(slots)[mi]))
        self._mesh = None
        return self

    def mesh(self, name="part"):
        if self._mesh is None:
            v, lv, ft, n, mi = self.flat()
            me = bpy.data.meshes.new(name)
            me.vertices.add(len(v))
            me.vertices.foreach_set("co", (v * MM).astype(np.float32).ravel())
            me.loops.add(len(lv))
            me.loops.foreach_set("vertex_index", lv.astype(np.int32))
            me.polygons.add(len(ft))
            me.polygons.foreach_set("loop_start", np.concatenate([[0], np.cumsum(ft)[:-1]]).astype(np.int32))
            for mat in self.mats:
                me.materials.append(mat)
            me.polygons.foreach_set("material_index", mi.astype(np.int32))
            me.update(calc_edges=True)
            me.shade_smooth()
            me.normals_split_custom_set(n.astype(np.float32))
            self._mesh = me
        return self._mesh

    def obj(self, name, col, parent=None, at=(0, 0, 0), rot=(0, 0, 0)):
        """An object showing this part; call it again for a linked copy."""
        return put(bpy.data.objects.new(name, self.mesh(name)), col, parent, [c * MM for c in at], rot)

    def repaint(self, mat, where):
        """Gives the faces whose normal passes where(n) another material."""
        v, lv, ft, n, mi = self.flat()
        first = n[np.concatenate([[0], np.cumsum(ft)[:-1]])]
        if mat not in self.mats:
            self.mats.append(mat)
        mi = np.where(where(first), self.mats.index(mat), mi)
        self.chunks = [(v, lv, ft, n, mi)]
        return self


YZ = ((0, 0, 1), (1, 0, 0), (0, 1, 0))      # a slab drawn in (y, z), its thickness along x
XZ = ((1, 0, 0), (0, 0, -1), (0, 1, 0))     # drawn in (x, z), its thickness along -y


def solid(bm, mat, sharp=48):
    """bmesh to Part with area-weighted normals: flat faces stay flat right up to their bevels."""
    bm.normal_update()
    limit = math.radians(sharp)
    weight = {f: f.calc_area() ** 2 + 1e-12 for f in bm.faces}
    fan = {}
    for v in bm.verts:
        left = set(v.link_faces)
        while left:
            group, stack = [], [left.pop()]
            while stack:
                f = stack.pop()
                group.append(f)
                for e in f.edges:
                    if v in e.verts and len(e.link_faces) == 2 and e.calc_face_angle(0) < limit:
                        for g in e.link_faces:
                            if g in left:
                                left.discard(g)
                                stack.append(g)
            n = Vector()
            for f in group:
                n += f.normal * weight[f]
            n.normalize()
            for f in group:
                fan[f, v] = n
    bm.verts.index_update()
    lv, ft, ns = [], [], []
    for f in bm.faces:
        ft.append(len(f.verts))
        for v in f.verts:
            lv.append(v.index)
            ns.append(fan[f, v])
    p = Part()
    p.mats.append(mat)
    p.chunks.append((np.array([v.co[:] for v in bm.verts], float).reshape(-1, 3), np.array(lv, np.int64), np.array(ft, np.int64),
                     np.array([n[:] for n in ns], float).reshape(-1, 3), np.zeros(len(ft), np.int64)))
    bm.free()
    return p


def soften_edges(bm, width, seg=2, least=30.0, most=181.0):
    edges = [e for e in bm.edges if len(e.link_faces) == 2 and least < math.degrees(e.calc_face_angle(0)) < most]
    if width and edges:
        bmesh.ops.bevel(bm, geom=edges, offset=width, segments=seg, profile=0.5, affect="EDGES", clamp_overlap=True)


def signed_area(p):
    return sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(p, p[1:] + p[:1])) / 2


def slab(outline, z0, z1, mat, holes=(), pockets=(), bevel=0.3, seg=2, least=30):
    """Extrudes a 2D outline from z0 to z1. holes go right through; pockets are (outline, depth) sunk into the top."""
    from mathutils.geometry import tessellate_polygon
    bm = bmesh.new()

    def cap(loops, z, up):
        loops = [list(lp) for lp in loops]
        rings = [[bm.verts.new((x, y, z)) for x, y in lp] for lp in loops]
        if len(loops) == 1:
            bm.faces.new(rings[0] if (signed_area(loops[0]) > 0) == up else rings[0][::-1])
        else:
            flat = [Vector((x, y, 0)) for lp in loops for x, y in lp]
            verts = [v for r in rings for v in r]
            for a, b, c in tessellate_polygon([[Vector((x, y, 0)) for x, y in lp] for lp in loops]):
                ccw = (flat[b] - flat[a]).cross(flat[c] - flat[a]).z > 0
                bm.faces.new([verts[i] for i in ((a, b, c) if ccw == up else (a, c, b))])
        return rings

    top = cap([outline, *holes, *[p for p, _ in pockets]], z1, True)
    low = cap([outline, *holes], z0, False)
    low += [cap([p], z1 - d, True)[0] for p, d in pockets]
    for a, b in zip(top, low):
        for i in range(len(a)):
            j = (i + 1) % len(a)
            bm.faces.new((a[i], a[j], b[j], b[i]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bmesh.ops.dissolve_limit(bm, angle_limit=0.001, verts=bm.verts[:], edges=bm.edges[:])
    soften_edges(bm, bevel, seg, least)
    return solid(bm, mat)


def rect(w, h, cx=0.0, cy=0.0, cut=0.0):
    """Rectangle outline, corners optionally cut at 45 degrees."""
    x, y = w / 2, h / 2
    if not cut:
        return [(cx - x, cy - y), (cx + x, cy - y), (cx + x, cy + y), (cx - x, cy + y)]
    p = [(-x + cut, -y), (x - cut, -y), (x, -y + cut), (x, y - cut), (x - cut, y), (-x + cut, y), (-x, y - cut), (-x, -y + cut)]
    return [(cx + a, cy + b) for a, b in p]


def block(w, h, d, mat, at=(0, 0, 0), bevel=0.2, seg=2):
    """A softened box standing on at."""
    x, y, z = at
    return slab(rect(w, h, x, y), z, z + d, mat, bevel=bevel, seg=seg)


def turn(profile, mat, steps=96, closed=False, sharp=40, turnover=360.0):
    """Spins a profile [(radius, z), ...] about Z. closed joins its ends, for tubes."""
    bm = bmesh.new()
    rings = []
    for r, z in profile:
        if r < 1e-6:
            rings.append([bm.verts.new((0, 0, z))])
        else:
            rings.append([bm.verts.new((r * math.cos(2 * math.pi * i / steps), r * math.sin(2 * math.pi * i / steps), z)) for i in range(steps)])
    for a, b in zip(rings, rings[1:] + (rings[:1] if closed else [])):
        for i in range(steps):
            j = (i + 1) % steps
            f = list(dict.fromkeys([a[i % len(a)], a[j % len(a)], b[j % len(b)], b[i % len(b)]]))
            if len(f) > 2:
                bm.faces.new(f)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    return solid(bm, mat, sharp)


def soft(pts, r, n=3, closed=False):
    """Rounds the corners of a 2D polyline with radius r, less where a side is too short."""
    out, k = [], len(pts)
    for i, p in enumerate(pts):
        if not closed and i in (0, k - 1):
            out.append(tuple(p))
            continue
        p, a, b = Vector(p), Vector(pts[i - 1]), Vector(pts[(i + 1) % k])
        u, w = a - p, b - p
        half = u.angle(w) / 2
        if half > math.radians(89):
            out.append(tuple(p))
            continue
        t = min(r / math.tan(half), u.length * 0.49, w.length * 0.49)
        rr = t * math.tan(half)
        u, w = u.normalized(), w.normalized()
        c = p + (u + w).normalized() * (rr / math.sin(half))
        s, e = p + u * t - c, p + w * t - c
        full = s.angle(e)
        for j in range(n + 1):
            q = j / n
            d = (s * math.sin((1 - q) * full) + e * math.sin(q * full)) / math.sin(full)
            out.append(tuple(c + d))
    return out


def inset(path, d, closed=False):
    """Moves a 2D path sideways by d to the right of its direction, with mitred corners."""
    k, out = len(path), []
    for i, p in enumerate(path):
        sides = []
        for a, b in ((i - 1, i), (i, i + 1)):
            if closed or (a >= 0 and b < k):
                q = Vector(path[b % k]) - Vector(path[a % k])
                q.normalize()
                sides.append(Vector((q.y, -q.x)))
        m = sides[0] if len(sides) == 1 else (sides[0] + sides[1]) / (1 + sides[0].dot(sides[1]))
        out.append((p[0] + m.x * d, p[1] + m.y * d))
    return out


def rail(path, profile, mat, bevel=0.3, seg=2):
    """Carries a closed profile [(inset, z), ...] along an open path with mitred corners and capped ends."""
    bm = bmesh.new()
    lanes = [inset(path, d) for d, _ in profile]
    rings = [[bm.verts.new((*lanes[k][i], profile[k][1])) for k in range(len(profile))] for i in range(len(path))]
    n = len(profile)
    for a, b in zip(rings, rings[1:]):
        for k in range(n):
            bm.faces.new((a[k], a[(k + 1) % n], b[(k + 1) % n], b[k]))
    bm.faces.new(rings[0])
    bm.faces.new(rings[-1][::-1])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    soften_edges(bm, bevel, seg, 20)
    return solid(bm, mat)


def tube(points, section, mat, n=20, cap=True):
    """Sweeps a rounded section along 3D points. section(i) gives (width, height, squareness); width lies level."""
    pts = [Vector(p) for p in points]
    bm = bmesh.new()
    rings = []
    for i, p in enumerate(pts):
        t = (pts[min(i + 1, len(pts) - 1)] - pts[max(i - 1, 0)]).normalized()
        side = Vector((0, 0, 1)).cross(t).normalized()
        up = t.cross(side)
        w, h, q = section(i)
        ring = []
        for k in range(n):
            a = 2 * math.pi * k / n
            c, s = math.cos(a), math.sin(a)
            ring.append(bm.verts.new(p + side * (w / 2 * math.copysign(abs(c) ** (2 / q), c)) + up * (h / 2 * math.copysign(abs(s) ** (2 / q), s))))
        rings.append(ring)
    for a, b in zip(rings, rings[1:]):
        for k in range(n):
            bm.faces.new((a[k], a[(k + 1) % n], b[(k + 1) % n], b[k]))
    if cap:
        bm.faces.new(rings[0])
        bm.faces.new(rings[-1][::-1])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    return solid(bm, mat, 50)


def glyphs(body, size, mat, align="CENTER", res=2):
    """Flat printed text as a Part, centred on its origin."""
    f = bpy.data.curves.new("glyphs", "FONT")
    f.body, f.size, f.align_x, f.align_y, f.resolution_u = body, size, align, "CENTER", res
    f.font = bpy.data.fonts.load(os.path.join(FONTS, "geist-mono/files/geist-mono-latin-wght-normal.woff2"), check_existing=True)
    o = bpy.data.objects.new("glyphs", f)
    me = bpy.data.meshes.new_from_object(o)
    v = np.empty(len(me.vertices) * 3, np.float32)
    me.vertices.foreach_get("co", v)
    lv = np.empty(len(me.loops), np.int32)
    me.loops.foreach_get("vertex_index", lv)
    ft = np.empty(len(me.polygons), np.int32)
    me.polygons.foreach_get("loop_total", ft)
    p = Part()
    p.mats.append(mat)
    p.chunks.append((v.reshape(-1, 3).astype(float), lv.astype(np.int64), ft.astype(np.int64), np.tile((0.0, 0.0, 1.0), (len(lv), 1)), np.zeros(len(ft), np.int64)))
    bpy.data.objects.remove(o)
    bpy.data.meshes.remove(me)
    bpy.data.curves.remove(f)
    return p


# ------------------------------------------------------------------------------------------ materials

def black(rough=0.44, shade=0.013, grain=0.05, name="card_black"):
    """The shroud: fine bead-blasted black, matte but alive under a long light."""
    def build(n, l, b, m):
        setp(b, base=(shade, shade, shade * 1.04), rough=rough, spec=0.5)
        v = wear(n, l, b, rough, 0.05, 1.7)
        kit._bump(n, l, b, kit._noise(n, l, v, 520, 2), grain, 0.002)
    return material(f"{name}_{rough}_{shade}", build)


def along(n, l, b, axis, amount=0.75):
    """Points the anisotropic highlight across a grain that runs along axis (a vector, or a socket) in object space."""
    t = n.new("ShaderNodeVectorTransform")
    t.vector_type, t.convert_from, t.convert_to = "VECTOR", "OBJECT", "WORLD"
    if hasattr(axis, "links"):
        l.new(axis, t.inputs[0])
    else:
        t.inputs[0].default_value = axis
    l.new(t.outputs[0], b.inputs["Tangent"])
    b.inputs["Anisotropic"].default_value = amount


def vmath(n, l, op, a, c=None, out=0):
    x = n.new("ShaderNodeVectorMath")
    x.operation = op
    for i, v in enumerate((a, c)):
        if v is not None:
            if hasattr(v, "links"):
                l.new(v, x.inputs[i])
            else:
                x.inputs[i].default_value = v
    return x.outputs[out]


def brushed(name, color, rough, axis=(1, 0, 0), streak=900, amount=0.7, depth=0.05, spread=0.1):
    """Brushed metal. axis is the grain's direction; None lets it run level along whatever wall it is on."""
    def build(n, l, b, m):
        setp(b, base=color, metal=1, rough=rough)
        c = n.new("ShaderNodeTexCoord")
        if axis is None:
            level = vmath(n, l, "NORMALIZE", vmath(n, l, "CROSS_PRODUCT", c.outputs["Normal"], (0, 0, 1)))
            comb = n.new("ShaderNodeCombineXYZ")
            for i, (v, k) in enumerate(((vmath(n, l, "DOT_PRODUCT", c.outputs["Object"], level, 1), 2.2), (vmath(n, l, "DOT_PRODUCT", c.outputs["Object"], (0, 0, 1), 1), streak))):
                mul = n.new("ShaderNodeMath")
                mul.operation = "MULTIPLY"
                l.new(v, mul.inputs[0])
                mul.inputs[1].default_value = k
                l.new(mul.outputs[0], comb.inputs[i])
            at = comb.outputs[0]
        else:
            level = axis
            at = kit._coords(n, l, tuple(2.2 if q else streak for q in axis))
        grain = kit._noise(n, l, at, 1, 3, 0.65)
        big = kit._noise(n, l, kit._coords(n, l), 2.2, 4)
        mix = n.new("ShaderNodeMath")
        mix.operation = "MULTIPLY_ADD"
        l.new(grain, mix.inputs[0])
        mix.inputs[1].default_value = 0.8
        l.new(big, mix.inputs[2])
        l.new(kit._range(n, l, mix.outputs[0], rough - spread, rough + spread, 0.6, 1.15), b.inputs["Roughness"])
        kit._bump(n, l, b, grain, depth, 0.0008)
        along(n, l, b, level, amount)
    return material(name, build)


def milled(name, center, color=(0.62, 0.60, 0.565), rough=0.2, lines=420, depth=0.10, amount=0.55):
    """Plated metal faced on a mill: fine arcs around a far centre (mm), which spread the light into a fan."""
    def build(n, l, b, m):
        setp(b, base=color, metal=1, rough=rough)
        c = n.new("ShaderNodeTexCoord")
        arm = vmath(n, l, "SUBTRACT", c.outputs["Object"], (center[0] * MM, center[1] * MM, 0))
        flat = vmath(n, l, "MULTIPLY", arm, (1, 1, 0))
        far = vmath(n, l, "LENGTH", flat, None, 1)
        ring = n.new("ShaderNodeCombineXYZ")
        l.new(far, ring.inputs[0])
        cut = kit._noise(n, l, ring.outputs[0], lines, 3, 0.6)
        smudge = kit._noise(n, l, kit._coords(n, l), 5, 5)
        mix = n.new("ShaderNodeMath")
        mix.operation = "MULTIPLY_ADD"
        l.new(cut, mix.inputs[0])
        mix.inputs[1].default_value = 0.6
        l.new(smudge, mix.inputs[2])
        l.new(kit._range(n, l, mix.outputs[0], rough - 0.06, rough + 0.12, 0.55, 1.05), b.inputs["Roughness"])
        kit._bump(n, l, b, cut, depth, 0.0008)
        along(n, l, b, vmath(n, l, "NORMALIZE", vmath(n, l, "CROSS_PRODUCT", (0, 0, 1), flat)), amount)
    return material(name, build)


def fin_metal():
    """Rolled aluminium, a little different from fin to fin."""
    def build(n, l, b, m):
        setp(b, base=(0.72, 0.73, 0.745), metal=1, rough=0.32)
        geo = n.new("ShaderNodeNewGeometry")
        v = wear(n, l, b, 0.32, 0.08, 3)
        ramp = n.new("ShaderNodeMix")
        ramp.data_type = "RGBA"
        l.new(geo.outputs["Random Per Island"], ramp.inputs["Factor"])
        ramp.inputs["A"].default_value = (0.63, 0.64, 0.655, 1)
        ramp.inputs["B"].default_value = (0.80, 0.81, 0.82, 1)
        l.new(ramp.outputs["Result"], b.inputs["Base Color"])
    return material("card_fin", build)


def pipe_metal():
    """Copper under a thin coat of nickel: warmer than the fins, warmest where the tube was bent."""
    def build(n, l, b, m):
        setp(b, base=(0.70, 0.55, 0.45), metal=1, rough=0.24)
        v = wear(n, l, b, 0.24, 0.08, 5)
        mix = n.new("ShaderNodeMix")
        mix.data_type = "RGBA"
        l.new(kit._range(n, l, kit._noise(n, l, v, 3, 3), 0.0, 1.0, 0.3, 0.7), mix.inputs["Factor"])
        mix.inputs["A"].default_value = (0.69, 0.615, 0.545, 1)
        mix.inputs["B"].default_value = (0.71, 0.565, 0.465, 1)
        l.new(mix.outputs["Result"], b.inputs["Base Color"])
    return material("card_pipe", build)


# --------------------------------------------------------------------------------- front: shroud and fans

EDGE = [(-147.5, 73.5), (141.0, 73.5), (150.0, 64.5), (150.0, -38.5), (141.0, -47.5), (-147.5, -47.5)]
PITCH = 6.0 / 52.5                      # slope of the roof: 6 mm from the ridge to the eaves


def roof(x, y):
    """Height of the front plate: two long planes meeting on the centre line, and a 45 degree hip at the far end."""
    return min(46.0 - PITCH * abs(y - MID), 182.0 - x)


def front_plate(mat):
    from mathutils.geometry import tessellate_polygon
    line = inset(EDGE, 8.35)
    line = [(-147.0, line[0][1]), *line[1:-1], (-147.0, line[-1][1])][::-1]
    loops = [line] + [circle(45.45, 160, x, MID) for x in FANS] + [circle(2.75, 32, x, y) for x, y in SCREWS]
    flat = [Vector((x, y, 0)) for lp in loops for x, y in lp]
    bm = bmesh.new()
    verts = [bm.verts.new(v) for v in flat]
    for a, b, c in tessellate_polygon([[Vector((x, y, 0)) for x, y in lp] for lp in loops]):
        ccw = (flat[b] - flat[a]).cross(flat[c] - flat[a]).z > 0
        bm.faces.new([verts[i] for i in ((a, b, c) if ccw else (a, c, b))])
    for co, no in (((0, MID, 0), (0, 1, 0)), ((136, MID, 0), (1, -PITCH, 0)), ((136, MID, 0), (1, PITCH, 0))):
        bmesh.ops.bisect_plane(bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:], plane_co=co, plane_no=no, dist=1e-4)
    top = bm.faces[:]
    low = {v: bm.verts.new((v.co.x, v.co.y, roof(v.co.x, v.co.y) - 2.2)) for v in bm.verts[:]}
    for v in low:
        v.co.z = roof(v.co.x, v.co.y)
    rim = [e for e in bm.edges if len(e.link_faces) == 1]
    for f in top:
        bm.faces.new([low[v] for v in reversed(f.verts)])
    for e in rim:
        a, b = e.verts
        bm.faces.new((a, b, low[b], low[a]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bmesh.ops.dissolve_limit(bm, angle_limit=math.radians(0.5), verts=bm.verts[:], edges=bm.edges[:])
    soften_edges(bm, 0.4, 2, 5)
    return solid(bm, mat, 40)


def folded(path, shape, thick, mat, bevel=0.3):
    """Sheet metal: a flat outline [(distance along path, z), ...] folded round the path's corners."""
    bm = bmesh.new()
    verts = [bm.verts.new((s, z, 0)) for s, z in shape]
    bm.faces.new(verts if signed_area(list(shape)) > 0 else verts[::-1])
    stops = [0.0]
    for a, b in zip(path, path[1:]):
        stops.append(stops[-1] + math.dist(a, b))
    for s in stops[1:-1]:
        bmesh.ops.bisect_plane(bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:], plane_co=(s, 0, 0), plane_no=(1, 0, 0), dist=1e-4)
    inner = inset(path, thick)

    def bend(s, line):
        k = max(0, min(len(path) - 2, sum(s > q + 1e-4 for q in stops) - 1))
        q = (s - stops[k]) / (stops[k + 1] - stops[k])
        a, b = path[k], path[k + 1]
        if line is inner:                               # square to the wall, mitred at its corners
            d = (Vector(b) - Vector(a)).normalized()
            p = Vector(a).lerp(Vector(b), q) + Vector((d.y, -d.x)) * thick
            if q < 1e-6 or q > 1 - 1e-6:
                p = Vector(inner[k if q < 1e-6 else k + 1])
            return p
        return Vector(a).lerp(Vector(b), q)
    outer = bm.faces[:]
    rim = [e for e in bm.edges if len(e.link_faces) == 1]
    twin = {}
    for v in bm.verts[:]:
        s, z = v.co.x, v.co.y
        twin[v] = bm.verts.new((*bend(s, inner), z))
        v.co = (*bend(s, path), z)
    for f in outer:
        bm.faces.new([twin[v] for v in reversed(f.verts)])
    for e in rim:
        a, b = e.verts
        bm.faces.new((a, b, twin[b], twin[a]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    soften_edges(bm, bevel, 2, 20)
    return solid(bm, mat)


def wall_shape():
    """The side wall laid flat: a band with legs between the openings, so it frames the fins like an arcade."""
    top, band, low, short = 28.6, 20.5, -3.7, 0.8
    x0, x1 = EDGE[0][0], EDGE[1][0]
    cut = math.dist(EDGE[1], EDGE[2])
    s_end, s_back = x1 - x0 + cut, x1 - x0 + 2 * cut + (EDGE[2][1] - EDGE[3][1])
    g0, g1, w, q = *GAPS, 7.0, 6.0
    opening = [(-141.0 - x0, g0 - w - x0, low, low), (g0 + w - x0, g1 - w - x0, low, low), (g1 + w - x0, 132.0 - x0, low, low),
               (s_end + 8.0, s_back - cut - 8.0, low, low),
               (s_back + x1 - 132.0, s_back + x1 - g1 - w, low, short), (s_back + x1 - g1 + w, s_back + x1 - g0 - w, short, short), (s_back + x1 - g0 + w, s_back + x1 + 141.0, short, short)]
    pts = [(0, top), (0, low)]
    for a, b, za, zb in opening:
        pts += [(a, za), (a, band - q), (a + q, band), (b - q, band), (b, band - q), (b, zb)]
    total = s_back + x1 - x0
    return pts + [(total, short), (total, top)]


def bolt(radius, height, mat):
    """Flat socket-head screw standing on z = 0."""
    hexagon = [(radius * 0.5 * math.cos(math.radians(60 * k + 12)), radius * 0.5 * math.sin(math.radians(60 * k + 12))) for k in range(6)]
    return slab(circle(radius, 40), 0, height, mat, pockets=[(hexagon, height * 0.72)], bevel=radius * 0.1, seg=2)


SCREWS = [(x, MID + s * 44.0) for x in GAPS for s in (-1, 1)] + [(x, MID + s * 41.0) for x in (-140.6, 134.2) for s in (-1, 1)]


def rotor_part(mat, cap):
    """Eleven swept blades in a ring. Turning counter-clockwise, seen from the front, blows into the fins."""
    p = Part()
    rows, half = 16, 10
    bm = bmesh.new()
    rings = []
    for i in range(rows + 1):
        u = i / rows
        r = 15.8 + (42.7 - 15.8) * u
        lead, chord, thick = math.radians(12 + 27 * u ** 1.35), math.radians(32 - 6.5 * u), 1.9 - 0.95 * u
        up, low = [], []
        for j in range(half + 1):
            v = (1 - math.cos(math.pi * j / half)) / 2
            a = lead - chord * v
            z = 4.1 - 8.2 * v + 1.5 * math.sin(math.pi * v) * (1 - 0.35 * u)
            t = thick * (1 - abs(2 * v - 1) ** 2.4) ** 0.62
            up.append(bm.verts.new((r * math.cos(a), r * math.sin(a), z + t / 2)))
            if 0 < j < half:
                low.append(bm.verts.new((r * math.cos(a), r * math.sin(a), z - t / 2)))
        rings.append(up + low[::-1])
    for a, b in zip(rings, rings[1:]):
        for k in range(len(a)):
            q = (k + 1) % len(a)
            bm.faces.new((a[k], a[q], b[q], b[k]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    blade = solid(bm, mat, 60)
    for k in range(11):
        p.add(blade, rot=360 * k / 11)
    ring = soft([(42.45, 4.6), (43.5, 4.6), (43.5, -4.6), (42.45, -4.6)], 0.35, 3, True)
    p.add(turn(ring, mat, 160, True))
    hub = soft([(0, 5.3), (12.2, 5.3), (12.9, 5.75), (15.2, 5.75), (16.6, 4.4), (16.6, -4.5), (0, -4.5)], 0.35, 3)
    p.add(turn(hub, mat, 96))
    return p


def fan_seat(mat):
    """What holds a fan: the drum that rises through the front plate, four struts and the motor plate behind the rotor."""
    p = Part()
    drum = soft([(44.2, 31.6), (44.2, 43.6), (44.75, FRONT), (45.1, FRONT), (45.1, 31.6)], 0.22, 2, True)
    p.add(turn(drum, mat, 160, True))
    for k in range(4):
        bow = [(14 + 30.6 * u, 5.5 * math.sin(math.pi * u * 0.9)) for u in np.linspace(0, 1, 9)]
        wide = [2.3 - 0.7 * math.sin(math.pi * u) for u in np.linspace(0, 1, 9)]
        strut = [(x, y - w) for (x, y), w in zip(bow, wide)] + [(x, y + w) for (x, y), w in zip(bow, wide)][::-1]
        p.add(slab(strut, 31.7, 33.5, mat, bevel=0.4), rot=45 + 90 * k)
    plate = soft([(0, 34.2), (15.6, 34.2), (17.2, 33.0), (17.2, 31.5), (0, 31.5)], 0.3, 2)
    p.add(turn(plate, mat, 72))
    return p


def build_front(col, front):
    shell, trim = black(), black(0.36, 0.011, 0.03, "card_trim")
    band = brushed("card_inlay", (0.17, 0.17, 0.175), 0.27, None)
    front_plate(shell).obj("front_plate", col, front)

    def face(s, deep=0.0):              # a point on the 45 degree eave, s along it, deep into it
        q = math.sqrt(0.5)
        return (s * q + deep * q, 32.0 + s * q - deep * q)
    profile = [(0, 29.0), face(0), face(1.3), face(1.3, 0.9), face(10.0, 0.9), face(10.0), (8, 40), (8, 37.4), (1.9, 31.3), (1.9, 29.0)]
    rail(EDGE, profile, shell, 0.28).obj("frame", col, front)
    folded(EDGE, wall_shape(), 1.8, shell, 0.28).obj("wall", col, front)
    strip = [face(1.6, 0.8), face(1.6, -0.12), face(9.7, -0.12), face(9.7, 0.8)]
    rail(EDGE, strip, band, 0.22).obj("inlay", col, front)
    end = [(-46.5, 20.5), (72.5, 20.5), (72.5, 31.0), (64.5, 37.2), (MID, 43.2), (-38.5, 37.2), (-46.5, 31.0)]
    Part().add(slab(end, -147.0, -145.4, shell, bevel=0.3), m=YZ).obj("end_wall", col, front)

    dark = anodized((0.05, 0.05, 0.052), 0.3, name="card_screw")
    head, fixings = bolt(2.35, 1.5, dark), Part()
    for x, y in SCREWS:                                         # sunk into the front plate, square to its slope
        lean = math.atan(PITCH) * (1 if y > MID else -1)
        c, q = math.cos(lean), math.sin(lean)
        fixings.add(head, (x, y - 1.0 * q, roof(x, y) - 2.0), m=((1, 0, 0), (0, c, q), (0, -q, c)))
    for x in (*GAPS, -144.2, 137.0):
        fixings.add(bolt(2.0, 1.0, dark), (x, 73.3, 24.6), m=TO_Y)
        if x != -144.2:
            fixings.add(bolt(2.0, 1.0, dark), (x, -47.3, 24.6), m=XZ)
    fixings.obj("shroud_screws", col, front)

    seat, spin = fan_seat(trim), rotor_part(plastic(0.013, 0.34, "card_blade"), None)
    rotors = []
    for i, x in enumerate(FANS):
        seat.obj("fan_seat", col, front, (x, MID, 0))
        turn_ = pivot(f"rotor_{i}", col, front, (x * MM, MID * MM, 39.6 * MM))
        spin.obj("rotor", col, turn_)
        rotors.append(turn_)
    return rotors


# ------------------------------------------------------------------------------------------ sink

FIN_T, FIN_PITCH = 0.35, 1.9


def fin(outline, mat, pierced=True, last=False):
    """One fin in (y, z), 0.35 mm thick, with drawn collars around the pipes and folded tabs that space the stack."""
    p = Part()
    holes = [circle(3.1, 24, y, PIPE_Z) for y in PIPE_Y] if pierced else []
    p.add(slab(outline, 0, FIN_T, mat, holes, bevel=0.07, seg=1), m=YZ)
    if pierced:
        collar = turn([(3.02, 0.2), (3.02, 1.35), (3.22, 1.35), (3.5, 0.3)], mat, 24, False, 60)
        for y in PIPE_Y:
            p.add(collar, (0, y, PIPE_Z), m=YZ)
    if not last:
        top = max(z for _, z in outline)
        tab = [(0.2, -1.7), (1.15, -1.7), (1.15, -1.05), (1.86, -1.05), (1.86, 1.05), (1.15, 1.05), (1.15, 1.7), (0.2, 1.7)]
        for y in TABS:
            p.add(slab(tab, top - 0.42, top - 0.10, mat, bevel=0), (0, y, 0))
    return p


TABS = (-31.0, -1.0, 28.0, 58.0)


def pipe_path(i):
    """Straight through the left stack, down and in to the cold plate, and out again to the right one."""
    lo, hi = Vector((PIPE_C[i], PIPE_LOW)), Vector((PIPE_Y[i], PIPE_Z))
    d = hi - lo
    gap, run, n = d.length, 28.0, 16
    r = (run * run + gap * gap) / (4 * gap)
    bend = math.asin(run / 2 / r)
    d.normalize()
    ess = [(r * math.sin(bend * k / n), r * (1 - math.cos(bend * k / n))) for k in range(n + 1)]
    ess += [(run - x, gap - y) for x, y in ess[-2::-1]]             # from the plate's level up to the stack's
    pts = [(x, *hi) for x in (-141.0, -100.0, -64.0)] + [(-34 - x, *(lo + d * o)) for x, o in reversed(ess)]
    pts += [(x, *lo) for x in range(-32, 29, 2)] + [(30 + x, *(lo + d * o)) for x, o in ess]
    return pts + [(x, *hi) for x in (60.0, 100.0, 143.0)]


def build_sink(col, sink):
    alu, tube_mat = fin_metal(), pipe_metal()
    lo, hi, a, b = 8.0, 31.0, -42.0, 69.0
    crown = [(b, hi - 3), (b - 3, hi), (a + 3, hi), (a, hi - 3)]
    shapes = dict(
        plain=[(a, lo), (b, lo), *crown],
        core=[(a, lo), (-35.5, lo), (-35.5, 10.35), (43.5, 10.35), (43.5, 8.3), (b, 8.3), *crown],
        flank=[(a, lo), (-35.5, lo), (-35.5, 14.6), (43.5, 14.6), (43.5, 8.3), (b, 8.3), *crown],
        pocket=[(a, lo), (40, lo), (40, 14.5), (b, 14.5), *crown],
        deep=[(a, -3.2), (21, -3.2), (24, lo), (40, lo), (40, 14.5), (b, 14.5), *crown],
        outer=[(a, -3.2), (b - 8, -3.2), (b, 5), *crown])
    made = {}
    rnd = random.Random(5)
    for name, x0, count in (("fins_left", -137.0, 42), ("fins_core", -41.0, 40), ("fins_right", 55.0, 45)):
        stack = Part()
        for k in range(count):
            x = x0 + k * FIN_PITCH
            if name == "fins_core":
                f = "core" if -33.0 < x < 29.0 else "flank"
            elif name == "fins_right" and x > 77.0:
                f = "pocket" if x < 86.0 else "deep" if x < 125.6 else "outer"
            else:
                f = "plain"
            key = (f, name != "fins_core", k == count - 1)
            if key not in made:
                made[key] = fin(shapes[f], alu, *key[1:])
            tilt = math.radians(rnd.gauss(0, 0.05))
            stack.add(made[key], (x + rnd.gauss(0, 0.025), rnd.gauss(0, 0.03), rnd.gauss(0, 0.03)), m=((1, 0, tilt), (0, 1, 0), (-tilt, 0, 1)))
        stack.obj(name, col, sink)

    pipes = Part()
    for i in range(6):
        pts = pipe_path(i)
        body = [((x, *pts[0][1:]), (d, d, 2)) for x, d in ((-146.0, 0.8), (-145.7, 1.7), (-144.4, 2.3), (-143.6, 3.4), (-142.6, 4.9), (-141.7, 5.8))]
        for x, y, z in pts:
            f = max(0.0, min(1.0, (31.5 - abs(x + 2)) / 6))         # flattened where it lies on the plate
            f = f * f * (3 - 2 * f)
            body.append(((x, y, z), (6 + 1.5 * f, 6 - 1.6 * f, 2 + 1.2 * f)))
        body += [((x, *pts[-1][1:]), (d, d, 2)) for x, d in ((143.7, 5.8), (144.6, 5.2), (145.4, 4.0), (145.9, 2.4), (146.1, 0.8))]
        pipes.add(tube([q for q, _ in body], lambda k: body[k][1], tube_mat, 32))
    pipes.obj("heat_pipes", col, sink)

    base = [(-41, -33), (51, -33), (51, 35), (46.6, 35), (46.6, 41.4), (37.6, 41.4), (37.6, 35), (-27.6, 35), (-27.6, 41.4), (-36.6, 41.4), (-36.6, 35), (-41, 35)]
    plate = Part()
    holes = [circle(2.1, 28, x, y) for x, y in MOUNT]
    plate.add(slab(soft(base, 1.2, 3, True), 3.4, 6.4, milled("card_plate", (-95, -30), rough=0.22), holes, bevel=0.35))
    plate.add(slab(rounded(46, 34, 1.5, 4, *GPU), 2.4, 3.8, milled("card_contact", (70, 60), rough=0.13, lines=900, depth=0.05), bevel=0.35, seg=3))
    nickel = metal("nickel")
    for x, y in MOUNT:                                          # threaded posts the spring screws pull on
        plate.add(turn(soft([(1.35, 0.1), (2.6, 0.1), (2.6, 3.0), (3.1, 3.0), (3.1, 3.9), (1.35, 3.9)], 0.2, 2, True), nickel, 36, True), (x, y, 0))
    plate.obj("cold_plate", col, sink)

    pads, silicone = Part(), material("card_pad", lambda n, l, b, m: (setp(b, base=(0.20, 0.215, 0.23), rough=0.72, spec=0.35), kit._bump(n, l, b, kit._noise(n, l, wear(n, l, b, 0.72, 0.08, 8), 160, 3), 0.25, 0.003)))
    flip = np.diag((1.0, -1.0, -1.0))
    for x, y, turned in MEMORY:                                 # soft pads that still carry the print of the memory chips
        c, q = math.cos(math.radians(turned + rnd.uniform(-0.8, 0.8))), math.sin(math.radians(turned + rnd.uniform(-0.8, 0.8)))
        pad = slab(soft(rect(14.6, 12.4), 0.5, 3, True), 0, 2.12, silicone, bevel=0.4, seg=3)
        pad.add(slab(rect(13.8, 11.8), 2.0, 2.15, silicone, bevel=0.1, seg=1))
        for k in range(8):
            pad.add(slab(rect(1.9, 1.9, (k % 4 - 1.5) * 2.62, -(1.75 + (0.5 - k // 4) * 2.62)), 2.1, 2.2, silicone, bevel=0.06, seg=1))
        pads.add(pad, (x + rnd.uniform(-0.2, 0.2), y + rnd.uniform(-0.2, 0.2), 3.42), m=np.array(((c, -q, 0), (q, c, 0), (0, 0, 1))) @ flip)
    pads.add(slab(rect(126, 5.4, 5, 49.6), 0.95, 2.45, silicone, bevel=0.3, seg=3))
    pads.add(slab(rect(6.0, 29, 64.9, 9.4), 0.95, 2.45, silicone, bevel=0.3, seg=3))
    pads.obj("thermal_pads", col, sink)

    bars, bar_mat = Part(), brushed("card_bar", (0.60, 0.60, 0.61), 0.3, (1, 0, 0), 700, 0.5)
    bars.add(slab(rect(128, 6.4, 5, 49.6), 2.4, 8.15, bar_mat, bevel=0.4))
    bars.add(slab(rect(7.0, 31, 64.9, 9.4), 2.4, 7.9, bar_mat, bevel=0.4))
    bars.obj("supply_coolers", col, sink)

    frame, coat = Part(), powder_steel(0.016)                   # two steel rails tie the three stacks together
    for y0, y1, s in ((69.15, 70.35, 1), (-43.35, -42.15, -1)):
        shape = [(-138.0, 22.4), (140.2, 22.4), (140.2, 27.6), (-138.0, 27.6)]
        frame.add(slab(shape, -y1, -y0, coat, [circle(1.3, 20, x, 24.6)[::-1] for x in GAPS], bevel=0.25), m=XZ)
        for x in GAPS:
            nut = turn(soft([(1.3, 0), (2.7, 0), (2.7, 1.1), (1.3, 1.1)], 0.2, 2, True), nickel, 28, True)
            frame.add(nut, (x, y1 if s > 0 else y0, 24.6), m=TO_Y if s > 0 else XZ)
    frame.obj("sink_rails", col, sink)


# ------------------------------------------------------------------------------------------ board: artwork

class Art:
    """The board's artwork, drawn in millimetres. Red: copper under the solder mask. Green: bare metal. Blue: ink."""

    def __init__(self, box, px):
        self.x0, self.y0, x1, y1 = box
        self.s = px / (x1 - self.x0)
        self.a = np.zeros((int(round((y1 - self.y0) * self.s)), px, 3), np.float32)

    def _window(self, x0, y0, x1, y1):
        h, w, _ = self.a.shape
        i0, i1 = max(0, int((x0 - self.x0) * self.s) - 2), min(w, int((x1 - self.x0) * self.s) + 3)
        j0, j1 = max(0, int((y0 - self.y0) * self.s) - 2), min(h, int((y1 - self.y0) * self.s) + 3)
        if i0 >= i1 or j0 >= j1:
            return None
        xs = (np.arange(i0, i1, dtype=np.float32) + 0.5) / self.s + self.x0
        ys = (np.arange(j0, j1, dtype=np.float32) + 0.5) / self.s + self.y0
        return (slice(j0, j1), slice(i0, i1)), xs[None, :], ys[:, None]

    def _blend(self, at, ch, cover, value):
        win = self.a[at[0], at[1], ch]
        win += (value - win) * np.clip(cover * self.s + 0.5, 0, 1)

    def rect(self, ch, x, y, w, h, value=1.0, r=0.0):
        got = self._window(x - w / 2, y - h / 2, x + w / 2, y + h / 2)
        if got:
            at, xs, ys = got
            dx, dy = np.abs(xs - x) - w / 2 + r, np.abs(ys - y) - h / 2 + r
            d = np.hypot(np.maximum(dx, 0), np.maximum(dy, 0)) + np.minimum(np.maximum(dx, dy), 0) - r
            self._blend(at, ch, -d, value)

    def disc(self, ch, x, y, r, value=1.0):
        got = self._window(x - r, y - r, x + r, y + r)
        if got:
            at, xs, ys = got
            self._blend(at, ch, r - np.hypot(xs - x, ys - y), value)

    def line(self, ch, pts, w, value=1.0):
        for (xa, ya), (xb, yb) in zip(pts, pts[1:]):
            straight = abs(xa - xb) < 1e-6 or abs(ya - yb) < 1e-6
            n = 1 if straight else max(1, int(math.hypot(xb - xa, yb - ya) / 2.5) + 1)
            for k in range(n):
                x0, y0 = xa + (xb - xa) * k / n, ya + (yb - ya) * k / n
                x1, y1 = xa + (xb - xa) * (k + 1) / n, ya + (yb - ya) * (k + 1) / n
                got = self._window(min(x0, x1) - w / 2, min(y0, y1) - w / 2, max(x0, x1) + w / 2, max(y0, y1) + w / 2)
                if not got:
                    continue
                at, xs, ys = got
                dx, dy = x1 - x0, y1 - y0
                q = np.clip(((xs - x0) * dx + (ys - y0) * dy) / (dx * dx + dy * dy + 1e-12), 0, 1)
                self._blend(at, ch, w / 2 - np.hypot(xs - x0 - q * dx, ys - y0 - q * dy), value)

    def polygon(self, ch, pts, value=1.0):
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        got = self._window(min(xs), min(ys), max(xs), max(ys))
        if got:
            at, gx, gy = got
            inside = np.zeros((gy.shape[0], gx.shape[1]), bool)
            for (xa, ya), (xb, yb) in zip(pts, pts[1:] + pts[:1]):
                if ya != yb:
                    hit = (gy > min(ya, yb)) & (gy <= max(ya, yb))
                    inside ^= hit & (gx < (xb - xa) * (gy - ya) / (yb - ya) + xa)
            win = self.a[at[0], at[1], ch]
            win[inside] = value

    def via(self, x, y, r=0.24):
        self.disc(0, x, y, r + 0.12, 0.0)
        self.disc(0, x, y, r, 1.0)
        self.disc(0, x, y, r * 0.42, 0.15)

    def bus(self, pts, n, pitch, w, clear=0.18):
        half = (n - 1) * pitch / 2
        self.line(0, pts, 2 * half + w + 2 * clear, 0.0)
        lanes = [inset(pts, k * pitch - half) for k in range(n)]
        for lane in lanes:
            self.line(0, lane, w)
        return lanes

    def save(self, path):
        """An 8-bit RGB PNG, written by hand so that no image library is needed."""
        h, w, _ = self.a.shape
        rows = (np.clip(self.a[::-1], 0, 1) * 255 + 0.5).astype(np.uint8).reshape(h, w * 3)
        raw = np.zeros((h, w * 3 + 1), np.uint8)
        raw[:, 1:] = rows
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path + ".part", "wb") as f:
            f.write(b"\x89PNG\r\n\x1a\n")
            for tag, data in ((b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)), (b"IDAT", zlib.compress(raw.tobytes(), 4)), (b"IEND", b"")):
                f.write(struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data)))
        os.replace(path + ".part", path)


def solder_mask(name, path, box):
    """Black solder mask over the artwork: copper shows as a faint relief, pads are bare gold-plated metal, ink is matte."""
    def build(n, l, b, m):
        x0, y0, x1, y1 = box
        setp(b, base=(0.008, 0.0085, 0.009), rough=0.34, spec=0.5, coat=0.25, coat_rough=0.12)
        c = n.new("ShaderNodeTexCoord")
        fit = n.new("ShaderNodeMapping")
        fit.inputs["Scale"].default_value = (1 / ((x1 - x0) * MM), 1 / ((y1 - y0) * MM), 0)
        fit.inputs["Location"].default_value = (-x0 / (x1 - x0), -y0 / (y1 - y0), 0)
        l.new(c.outputs["Object"], fit.inputs["Vector"])
        t = n.new("ShaderNodeTexImage")
        t.image = bpy.data.images.load(path, check_existing=True)
        t.image.colorspace_settings.name = "Non-Color"
        l.new(fit.outputs["Vector"], t.inputs["Vector"])
        rgb = n.new("ShaderNodeSeparateColor")
        l.new(t.outputs["Color"], rgb.inputs[0])
        copper, bare, ink_ = rgb.outputs[0], rgb.outputs[1], rgb.outputs[2]

        def blend(kind, factor, a, z):
            x = n.new("ShaderNodeMix")
            x.data_type = kind
            i, o = (6, 2) if kind == "RGBA" else (2, 0)
            l.new(factor, x.inputs[0])
            for k, v in ((i, a), (i + 1, z)):
                if hasattr(v, "links"):
                    l.new(v, x.inputs[k])
                else:
                    x.inputs[k].default_value = v
            return x.outputs[o]
        color = blend("RGBA", copper, (0.0050, 0.0054, 0.0056, 1), (0.0235, 0.0245, 0.0240, 1))
        color = blend("RGBA", ink_, color, (0.50, 0.51, 0.49, 1))
        l.new(blend("RGBA", bare, color, (0.90, 0.66, 0.33, 1)), b.inputs["Base Color"])
        v = kit._coords(n, l)
        smudge = kit._range(n, l, kit._noise(n, l, v, 3.0, 5), 0.27, 0.42, 0.3, 0.7)
        rough = blend("FLOAT", ink_, smudge, 0.7)
        l.new(blend("FLOAT", bare, rough, 0.27), b.inputs["Roughness"])
        l.new(bare, b.inputs["Metallic"])
        kit._bump(n, l, b, copper, 0.5, 0.0009)
    return material(name, build)


# ------------------------------------------------------------------------------------------ board: small parts

class Bench:
    """The board's parts, each modelled once, and the record of where they stand: solder pads, ink and courtyards."""

    def __init__(self):
        self.tin, self.gold, self.alu = metal("solder"), metal("gold"), metal("aluminium")
        self.tan = ceramic((0.34, 0.245, 0.155))
        self.brown = ceramic((0.17, 0.115, 0.080))
        self.glaze = plastic(0.012, 0.3, "card_glaze")
        self.mold = epoxy(0.013)
        self.nylon = plastic(0.014, 0.36, "card_nylon")
        self.laser = ink((0.27, 0.27, 0.265))
        self.white = ink((0.50, 0.51, 0.49))
        self.steel = metal("steel")
        self.powder = material("card_ferrite", self._ferrite)
        self.made, self.words = {}, {}
        self.parts, self.print, self.pads, self.yards = Part(), Part(), [], []

    @staticmethod
    def _ferrite(n, l, b, m):
        setp(b, base=(0.052, 0.052, 0.054), rough=0.52, spec=0.5, metal=0.25)
        v = wear(n, l, b, 0.5, 0.08, 6)
        kit._bump(n, l, b, kit._noise(n, l, v, 700, 3), 0.22, 0.002)

    def word(self, body, size, mat):
        key = (body, size, mat.name)
        if key not in self.words:
            self.words[key] = glyphs(body, size, mat)
        return self.words[key]

    def say(self, body, x, y, size=1.1, rot=0):
        """Silkscreen text on the board."""
        self.print.add(self.word(body, size, self.white), (x, y, 0.012), rot)

    def place(self, kind, x, y, rot=0):
        if kind not in self.made:
            name, *args = kind.split(":")
            self.made[kind] = getattr(self, name)(*args)
        part, pads, (w, h) = self.made[kind]
        self.parts.add(part, (x, y, 0), rot)
        c, s = round(math.cos(math.radians(rot)), 6), round(math.sin(math.radians(rot)), 6)
        for px, py, pw, ph in pads:
            self.pads.append((x + px * c - py * s, y + px * s + py * c, *((ph, pw) if abs(s) > 0.5 else (pw, ph))))
        w, h = (h, w) if abs(s) > 0.5 else (w, h)
        self.yards.append((kind, x - w / 2, y - h / 2, x + w / 2, y + h / 2))

    def row(self, kind, x, y, count, dx=0.0, dy=0.0, rot=0):
        for k in range(count):
            self.place(kind, x + dx * k, y + dy * k, rot)

    def overlaps(self):
        out = []
        for i, a in enumerate(self.yards):
            for b in self.yards[:i]:
                if a[1] < b[3] - 0.02 and b[1] < a[3] - 0.02 and a[2] < b[4] - 0.02 and b[2] < a[4] - 0.02:
                    out.append(f"{a[0]} at {(a[1] + a[3]) / 2:.1f},{(a[2] + a[4]) / 2:.1f} on {b[0]} at {(b[1] + b[3]) / 2:.1f},{(b[2] + b[4]) / 2:.1f}")
        return out

    # each maker returns (part, solder pads [(x, y, w, h)], courtyard (w, h)); long side along x

    def _chip2(self, l, w, h, body, end=0.23):
        p, e = Part(), l * end
        p.add(slab(rect(l - 1.6 * e, w * 0.97), 0.05, h * 0.98 + 0.02, body, bevel=min(0.07, h * 0.12), seg=1))
        k = min(0.34, h * 0.55)
        for s in (-1, 1):
            p.add(block(e, w, h, self.tin, (s * (l - e) / 2, 0, 0.02), min(0.08, h * 0.16), 1))
            toe = [(l / 2 - 0.03, 0.0), (l / 2 + k, 0.0), (l / 2 + k * 0.45, h * 0.14), (l / 2 + k * 0.12, h * 0.38), (l / 2 - 0.03, h * 0.72)]
            toe = [(s * x, z) for x, z in toe]
            p.add(slab(toe if s > 0 else toe[::-1], -w * 0.46, w * 0.46, self.tin, bevel=0), m=XZ)
        return p, [(s * (l / 2 + k * 0.3), 0, e + k * 1.5, w * 1.12) for s in (-1, 1)], (l + 2 * k + 0.1, w + 0.16)

    def c0402(self):
        return self._chip2(1.0, 0.5, 0.5, self.tan)

    def r0402(self):
        return self._chip2(1.0, 0.5, 0.33, self.glaze, 0.2)

    def c0603(self):
        return self._chip2(1.6, 0.8, 0.8, self.tan)

    def r0603(self):
        return self._chip2(1.6, 0.8, 0.45, self.glaze, 0.2)

    def c0805(self):
        return self._chip2(2.0, 1.25, 1.1, self.brown)

    def b0805(self):
        return self._chip2(2.0, 1.25, 0.95, self.powder, 0.2)

    def c1206(self):
        return self._chip2(3.2, 1.6, 1.6, self.brown, 0.17)

    def shunt(self):
        p, pads, yard = self._chip2(6.4, 3.2, 0.7, self.glaze, 0.16)
        return p.add(self.word("R002", 1.5, self.laser), (0, 0, 0.73)), pads, yard

    def fuse(self):
        p, pads, yard = self._chip2(3.2, 1.6, 0.7, ceramic((0.46, 0.45, 0.42)), 0.17)
        return p.add(self.word("20", 0.9, self.glaze), (0, 0, 0.72)), pads, yard

    def qfn(self, w, h, nx, ny, line1="", line2="", t="0.85"):
        """A leadless package with nx leads along each long edge and ny along the others."""
        w, h, nx, ny, t = float(w), float(h), int(nx), int(ny), float(t)
        p, pads = Part(), []
        p.add(slab(rect(w, h), 0.03, t, self.mold, bevel=0.07, seg=1))
        lead = block(0.24, 0.3, 0.2, self.tin, (0, 0, 0), 0.03, 1)
        for n, span, off, turned in ((nx, w, h, 0), (ny, h, w, 90)):
            pitch = (span - 0.7) / max(1, n)
            for k in range(n):
                u = (k - (n - 1) / 2) * pitch
                for s in (-1, 1):
                    q = s * (off / 2 - 0.12)
                    p.add(lead, (u, q, 0) if not turned else (q, u, 0), turned)
                    q = s * (off / 2 + 0.05)
                    pads.append((u, q, pitch * 0.55, 0.75) if not turned else (q, u, 0.75, pitch * 0.55))
        p.add(slab(circle(0.24, 14, -w / 2 + 0.65, h / 2 - 0.65), t - 0.01, t + 0.006, self.laser, bevel=0))
        size = min(h * 0.17, w * 1.35 / max(4, len(line1), len(line2)))
        for k, text_ in enumerate((line1, line2)):
            if text_:
                p.add(self.word(text_, size, self.laser), (0, h * (0.1 - 0.24 * k), t + 0.006))
        return p, pads, (w + 0.9, h + 0.9)

    def _winged(self, w, h, t, legs, pitch, line1="", line2=""):
        """A moulded body with bent legs along its two long edges; legs is (count below, count above)."""
        p, pads = Part(), []
        p.add(slab(rect(w, h), 0.14, t, self.mold, bevel=0.12, seg=2))
        z = t * 0.52
        for s, n in zip((-1, 1), legs):
            shape = [(h / 2 - 0.1, z), (h / 2 + 0.28, z), (h / 2 + 0.5, 0.18), (h / 2 + 1.05, 0.18), (h / 2 + 1.05, 0.02), (h / 2 + 0.38, 0.02), (h / 2 + 0.16, z - 0.17), (h / 2 - 0.1, z - 0.17)]
            leg = Part().add(slab([(s * y, q) for y, q in shape][::s], -0.2, 0.2, self.tin, bevel=0.03, seg=1), m=YZ)
            for k in range(n):
                x = (k - (n - 1) / 2) * pitch * ((max(legs) - 1) / (n - 1) if n > 1 else 1)
                p.add(leg, (x, 0, 0))
                pads.append((x, s * (h / 2 + 0.85), 0.62, 1.3))
        p.add(slab(circle(0.2, 14, -w / 2 + 0.55, -h / 2 + 0.55), t - 0.01, t + 0.006, self.laser, bevel=0))
        for k, text_ in enumerate((line1, line2)):
            if text_:
                p.add(self.word(text_, min(h * 0.2, w * 1.4 / max(4, len(text_))), self.laser), (0, h * (0.13 - 0.3 * k), t + 0.006))
        return p, pads, (w + 0.4, h + 3.1)

    def soic8(self, line1="W25-16", line2="2447"):
        return self._winged(4.9, 3.9, 1.5, (4, 4), 1.27, line1, line2)

    def sot23(self):
        return self._winged(2.9, 1.5, 1.0, (2, 1), 1.9, "A7K")

    def sot236(self):
        return self._winged(2.9, 1.6, 1.0, (3, 3), 0.95, "S24")

    def choke(self, mark="R15"):
        p = Part()
        p.add(slab(rect(8.6, 8.0, cut=1.0), 0.3, 5.0, self.powder, bevel=0.5, seg=3))
        for s in (-1, 1):
            p.add(block(4.6, 0.3, 2.1, self.tin, (0, s * 4.03, 0.02), 0.08, 1))
            p.add(block(4.6, 0.85, 0.22, self.tin, (0, s * 4.3, 0.0), 0.06, 1))
        p.add(self.word(mark, 1.9, self.laser), (0, 0, 5.006))
        return p, [(0, s * 4.15, 5.2, 1.7) for s in (-1, 1)], (9.0, 9.7)

    def coil(self, mark="2R2"):
        p = Part()
        p.add(slab(rect(4.1, 4.1, cut=0.6), 0.15, 2.0, self.powder, bevel=0.25, seg=2))
        for s in (-1, 1):
            p.add(block(0.3, 2.4, 0.9, self.tin, (s * 2.05, 0, 0.0), 0.05, 1))
        p.add(self.word(mark, 1.05, self.laser), (0, 0, 2.006))
        return p, [(s * 1.95, 0, 1.1, 2.9) for s in (-1, 1)], (5.1, 4.5)

    def can(self):
        """Polymer capacitor: aluminium can crimped onto a square foot."""
        p = Part()
        foot = [(-3.3, -3.3), (3.3, -3.3), (3.3, 2.3), (2.3, 3.3), (-2.3, 3.3), (-3.3, 2.3)]
        p.add(slab(foot, 0.08, 0.95, self.nylon, bevel=0.14, seg=2))
        shell = [(0, 5.9), (2.72, 5.9), (3.15, 5.5), (3.15, 1.75), (2.98, 1.5), (3.15, 1.25), (3.15, 0.9)]
        p.add(turn(soft(shell, 0.28, 4), self.alu, 56, sharp=60))
        arc = [(2.68 * math.cos(math.radians(a)), 2.68 * math.sin(math.radians(a))) for a in range(28, 153, 5)]
        p.add(slab(arc, 5.89, 5.908, self.glaze, bevel=0))
        p.add(self.word("330", 1.25, self.glaze), (0, 0.15, 5.908)).add(self.word("6V3", 1.25, self.glaze), (0, -1.35, 5.908))
        for s in (-1, 1):
            p.add(block(0.75, 1.5, 0.16, self.tin, (0, s * 3.25, 0.0), 0.04, 1))
        return p, [(0, s * 2.9, 1.7, 2.6) for s in (-1, 1)], (6.9, 7.6)

    def poscap(self):
        p = Part()
        p.add(slab(rect(7.0, 4.3), 0.12, 1.9, epoxy(0.03), bevel=0.16, seg=2))
        for s in (-1, 1):
            p.add(block(0.22, 2.4, 1.0, self.tin, (s * 3.55, 0, 0.0), 0.05, 1))
        p.add(slab(rect(0.75, 3.9, 2.75, 0), 1.89, 1.908, self.laser, bevel=0))
        p.add(self.word("330", 1.2, self.laser), (-0.5, 0.65, 1.908)).add(self.word("2V5", 1.2, self.laser), (-0.5, -0.95, 1.908))
        return p, [(s * 3.35, 0, 1.5, 2.8) for s in (-1, 1)], (8.2, 4.6)

    def crystal(self):
        p = Part()
        p.add(block(3.2, 2.5, 0.35, ceramic((0.05, 0.045, 0.04)), (0, 0, 0.03), 0.05, 1))
        p.add(slab(rounded(2.9, 2.2, 0.35, 3), 0.36, 0.72, self.steel, bevel=0.09, seg=2))
        p.add(self.word("27.000", 0.62, self.glaze), (0, 0, 0.726))
        return p, [(sx * 1.1, sy * 0.85, 1.2, 1.0) for sx in (-1, 1) for sy in (-1, 1)], (3.8, 3.0)

    def header(self):
        """Four-way fan connector, facing +Y."""
        p = Part()
        body = slab(rect(7.6, 3.5, 0, 1.95), 0, 4.2, self.nylon, pockets=[(rect(6.5, 2.4, 0, 2.0), 3.4)], bevel=0.12, seg=1)
        p.add(body, (0, -2.1, 0), m=TO_Y)
        for k in range(4):
            x = (k - 1.5) * 1.25
            p.add(block(0.32, 3.0, 0.32, self.tin, (x, -0.2, 1.85), 0.05, 1))
            p.add(block(0.35, 1.2, 0.2, self.tin, (x, -2.55, 0.0), 0.03, 1))
        return p, [((k - 1.5) * 1.25, -2.6, 0.65, 1.5) for k in range(4)] + [(s * 3.5, 0.6, 1.2, 2.0) for s in (-1, 1)], (8.6, 6.4)

    def power8(self):
        """Eight-way power connector, its mouth towards +Y at y = 0."""
        p, mid = Part(), 5.15
        cells = []
        for k in range(4):
            for j in (0, 1):
                x, z = (k - 1.5) * 4.2, mid + (j - 0.5) * 4.2
                q = 1.0 if (k + j) % 2 else 0.12
                w = 1.72
                cells.append(([(x - w, z - w), (x + w, z - w), (x + w, z + w - q), (x + w - q, z + w), (x - w + q, z + w), (x - w, z + w - q)], 11.5))
        p.add(slab(rect(18.4, 9.5, 0, mid, 0.5), -14.2, 0, self.nylon, pockets=cells, bevel=0.16, seg=2), m=TO_Y)
        for k in range(4):
            for j in (0, 1):
                p.add(block(1.05, 8.6, 1.05, self.tin, ((k - 1.5) * 4.2, -7.4, mid + (j - 0.5) * 4.2 - 0.52), 0.2, 2))
        ramp = [(-5.2, 9.7), (-1.4, 9.7), (-1.6, 11.0), (-2.3, 11.15), (-5.2, 10.0)]
        p.add(slab(ramp, -2.4, 2.4, self.nylon, bevel=0.15, seg=2), m=YZ)
        for s in (-1, 1):
            p.add(slab([(-12.5, 0.0), (-6.0, 0.0), (-6.0, 2.6), (-12.5, 2.6)], -0.6, 0.6, self.nylon, bevel=0.12, seg=1), (s * 9.6, 0, 0), m=YZ)
        return p, [((k - 1.5) * 4.2, y, 2.3, 2.3) for k in range(4) for y in (-9.0, -12.6)], (20.4, 14.4)

    def port(self, kind="dp"):
        """Steel video connector on the board's edge, opening towards -X at x = 0."""
        p = Part()
        if kind == "dp":
            out = [(-8.05, 1.5), (-6.75, 0.2), (8.05, 0.2), (8.05, 5.5), (-8.05, 5.5)]
            inner = [(-7.7, 1.65), (-6.6, 0.55), (7.7, 0.55), (7.7, 5.15), (-7.7, 5.15)]
        else:
            out = [(-5.6, 0.2), (5.6, 0.2), (7.4, 2.0), (7.4, 5.6), (-7.4, 5.6), (-7.4, 2.0)]
            inner = [(-5.45, 0.55), (5.45, 0.55), (7.05, 2.15), (7.05, 5.25), (-7.05, 5.25), (-7.05, 2.15)]
        p.add(slab(out, 0, 17.2, self.steel, [inner[::-1]], bevel=0.12, seg=2), m=YZ)
        p.add(slab(inner, 11, 17.4, self.nylon, bevel=0.1, seg=1), m=YZ)
        p.add(slab(rect(11.6, 1.1, 0, 3.0), 2.0, 11.5, self.nylon, bevel=0.12, seg=1), m=YZ)
        for k in range(10):
            p.add(block(6.4, 0.42, 0.06, self.gold, (5.4, (k - 4.5) * 1.05, 3.55), 0, 1))
        top = 5.5 if kind == "dp" else 5.6
        for y in (-4.4, 4.4):
            p.add(slab(rounded(5.6, 1.9, 0.5, 3, 6.0, y), top - 0.05, top + 0.11, self.steel, bevel=0.06, seg=1))
        p.add(slab(rect(0.10, 14.4, 12.6, 0), top - 0.02, top + 0.012, self.glaze, bevel=0))
        for sx in (3.4, 13.4):
            for s in (-1, 1):
                p.add(block(1.5, 0.35, 3.2, self.steel, (sx, s * (8.2 if kind == "dp" else 7.55), -0.05), 0.1, 1))
        return p, [(sx, s * 8.2, 2.6, 1.5) for sx in (3.4, 13.4) for s in (-1, 1)], (0.1, 0.1)


TO_Y = ((-1, 0, 0), (0, 0, 1), (0, 1, 0))   # drawn in (-x, z), its thickness towards +y


# ------------------------------------------------------------------------------------------ board: layout

PHASES = [GPU[0] + (k - 5.5) * 10.6 for k in range(12) if k not in (2, 9)]      # the other two places hold the cooler's screws
MEMORY = [(-31, 22.5, -90), (-31, 6, -90), (-31, -10.5, -90), (-3.25, -25.5, 0), (13.25, -25.5, 0), (41, -10.5, 90), (41, 6, 90), (41, 22.5, 90)]
LANES = [-87.2, -82.2, -78.2, -74.2, -68.2, -64.2, -60.2, -56.2, -51.2, -47.2, -43.2, -39.2, -35.2, -31.2, -27.2, -23.2]


def board_outline():
    return [(-146, -47.5), (-103, -47.5), (-103, -55.4), (-102.4, -56), (-92.2, -56), (-91.65, -55.4), (-91.65, -47), (-89.75, -47), (-89.75, -55.4),
            (-89.2, -56), (-19.1, -56), (-18.5, -55.4), (-18.5, -45.5), (-15.8, -45.5), (-15.8, -52), (-10.5, -52), (-10.5, -47.5), (78, -47.5), (78, 17),
            (88, 27), (124, 27), (124, 56), (-146, 56)]


def populate(t):
    """Stands every part on the board. Order is the point: rows, columns and repeated groups."""
    for i, x in enumerate(PHASES):                              # the main supply: one column per phase
        t.place("choke", x, 41.2)
        t.place("qfn:5:6:8:9:P87:2446A", x, 49.6)
        t.row("c0805", x - 1.45, 54.1, 2, 2.9)
        t.row("c0402", x + 4.4, 47.4, 3, 0, 1.75, 90)
        t.row("r0402", x + 5.9, 47.4, 3, 0, 1.75, 90)
        t.say(f"L{301 + i}", x - 2.3, 36.2, 0.9)
        t.say(f"Q{301 + i}", x + 5.2, 52.9, 0.8)
    t.row("poscap", GPU[0] - 26.5, 33.4, 6, 10.6)
    t.row("c0402", -16.0, 29.1, 31, 1.4, 0, 90)
    for x, out in ((-46.5, -1), (56.5, 1)):                     # bulk capacitors in a column on either side
        t.row("can", x, -22.0, 8, 0, 7.68)
        t.row("c0603", x + out * 5.2, -23.9, 15 if out < 0 else 5, 0, 3.84, 90)
    for i, (x, y, turned) in enumerate(MEMORY):                 # eight small capacitors behind every memory chip
        if turned:
            s = 1 if x > 0 else -1
            t.row("c0402", x + s * 7.6, y - 5.6, 8, 0, 1.6, 0)
        else:
            t.row("c0402", x - 5.6, y - 7.6, 8, 1.6, 0, 90)
    for x in LANES:                                             # coupling capacitors, one pair per lane
        t.row("c0402", x, -43.6, 2, 1.0, 0, 90)
    t.say("PCIE_1", -11.5, -44.6, 1.2)

    for i, y in enumerate((20.0, 9.4, -1.2)):                   # memory supply, down the right side
        t.place("choke:R22", 72.9, y)
        t.place("qfn:5:6:8:9:P87:2446A", 64.85, y, 90)
        t.row("c0402", 62.6, y + 4.0, 3, 1.75, 0, 0)
    t.place("qfn:6:6:12:12:MP2:2445", 69.0, -15.5)
    t.row("r0402", 63.4, -18.2, 5, 0, 1.3, 0)
    t.row("c0402", 74.6, -18.2, 5, 0, 1.3, 0)
    t.row("c0402", 66.4, -21.0, 5, 1.3, 0, 90)
    t.row("coil", 65.5, -27.2, 2, 6.6)
    t.row("sot236", 65.5, -33.6, 2, 6.6)
    t.row("c0603", 63.8, -38.2, 5, 2.4, 0, 90)
    t.place("power8", 90.0, 57.6)
    t.place("power8", 110.8, 57.6)
    t.say("12V_1", 90.0, 41.8, 1.2)
    t.say("12V_2", 110.8, 41.8, 1.2)
    t.row("shunt", 87.6, 34.6, 2, 0, -4.4)
    t.row("choke:1R0", 97.6, 35.0, 2, 10.4)
    t.place("can", 118.6, 35.2)
    t.row("c0805", 82.0, 40.6, 2, 0, -2.0, 0)

    for y in (32, 12, -8, -28):                                 # the same small group behind every video connector
        t.place("port:hdmi" if y == -28 else "port", -150.6, y)
        t.row("qfn:2.5:1:4:0", -129.4, y - 4.2, 2, 0, 8.4, 90)
        t.row("b0805", -125.6, y - 5.4, 4, 0, 3.6, 0)
        t.row("c0402", -122.4, y - 6.3, 8, 0, 1.8, 0)
        t.row("r0402", -120.2, y - 6.3, 8, 0, 1.8, 0)
    t.place("qfn:7:7:14:14:PX42:2447A", -70.0, 34.0)            # supply controller with its ring of small parts
    t.row("r0402", -75.6, 39.6, 9, 1.4, 0, 90)
    t.row("c0402", -75.6, 28.2, 9, 1.4, 0, 90)
    t.row("c0402", -76.0, 30.4, 6, 0, 1.4, 0)
    t.row("r0402", -64.2, 30.4, 6, 0, 1.4, 0)
    t.place("qfn:5:5:10:10:GL85:2443", -92.0, 34.0)
    t.row("c0402", -96.2, 38.4, 7, 1.4, 0, 90)
    t.row("r0402", -96.2, 29.6, 7, 1.4, 0, 90)
    t.row("qfn:5:6:8:9:N41:2440", -106.4, 33.8, 2, -7.6)
    t.row("soic8", -66.6, 14.6, 2, 0, -10.6, 90)                # two firmware chips
    t.say("U7", -66.6, 19.6, 1.1)
    t.say("U8", -66.6, 9.0, 1.1)
    t.row("r0402", -61.2, 12.7, 4, 0, 1.3, 0)
    t.row("r0402", -61.2, 2.1, 4, 0, 1.3, 0)
    t.place("crystal", -67.0, -8.8)
    t.row("c0402", -68.0, -11.8, 2, 2.0, 0, 90)
    t.say("Y1", -63.4, -8.8, 1.1)
    for y in (14.0, 2.6):                                       # two small supplies
        t.place("coil:4R7", -84.0, y)
        t.place("qfn:3:3:4:4:B62:46", -90.2, y)
        t.row("c0603", -94.6, y - 1.7, 3, 0, 1.7, 0)
        t.row("c0402", -79.8, y - 1.6, 3, 0, 1.6, 0)
    t.place("qfn:5:5:10:10:PS76:2444", -108.0, 12.0)
    t.place("qfn:5:5:10:10:PS76:2444", -108.0, -8.0)
    for y in (12.0, -8.0):
        t.row("c0402", -112.0, y - 2.8, 5, 0, 1.4, 0)
        t.row("c0402", -103.8, y - 2.8, 5, 0, 1.4, 0)
        t.row("r0402", -110.8, y + 4.4, 5, 1.4, 0, 90)
    t.row("sot23", -88.0, -10.4, 3, -5.0)
    t.row("r0603", -89.6, -15.8, 6, -2.2, 0, 90)
    t.place("choke:1R0", -97.4, -30.0)                          # the slot's own 12 V feed
    t.row("can", -107.0, -30.4, 2, -7.6)
    t.place("fuse", -97.4, -38.0)
    t.row("c0805", -104.6, -38.0, 3, -3.4)
    t.row("header", -72.0, 52.2, 3, -13.0)
    for i in range(3):
        t.say(f"FAN{i + 1}", -72.0 - 13 * i, 46.2, 1.1)


def artwork(t, path):
    """Draws copper, pads and ink so that every line leads to a part that is really there."""
    art = Art(PCB, 8192)
    rnd = random.Random(11)
    busy = np.zeros((int(112 * 6), int(270 * 6)), bool)

    def cells_of(x0, y0, x1, y1):
        return slice(max(0, int((y0 + 56) * 6)), max(0, int((y1 + 56) * 6) + 1)), slice(max(0, int((x0 + 146) * 6)), max(0, int((x1 + 146) * 6) + 1))
    busy[cells_of(-146, -56, 124, -47)] = True
    busy[cells_of(77, -56, 124, 28)] = True
    busy[cells_of(GPU[0] - 26, GPU[1] - 22, GPU[0] + 26, GPU[1] + 22)] = True
    busy[cells_of(-91, -47, -9, -15)] = True
    for kind, x0, y0, x1, y1 in t.yards:
        busy[cells_of(x0 - 0.2, y0 - 0.2, x1 + 0.2, y1 + 0.2)] = True
    for x, y, *_ in MEMORY:
        busy[cells_of(x - 7.4, y - 7.4, x + 7.4, y + 7.4)] = True

    def pour(pts):                                              # a filled copper area with a clean border
        art.polygon(0, pts, 0.8)
        for a, b in zip(pts, pts[1:] + pts[:1]):
            art.line(0, [a, b], 0.3, 0.8)
    pour([(-59, 30.8), (-59, 55), (69, 55), (69, 36), (64, 30.8)])
    pour([(61, 27), (61, -7), (77, -7), (77, 16), (88, 27.8), (123, 27.8), (123, 55), (71, 55), (71, 33), (65, 27)])
    pour([(-118, -24), (-92, -24), (-92, -46.5), (-118, -46.5)])
    pour([(-145, 55), (-145, -46.5), (-131, -46.5), (-131, 55)])
    for x in np.arange(-57.5, 68, 2.1):                         # stitching along the supply
        for y in (31.9, 45.6):
            art.via(x, y)
    for x in np.arange(-144, 123, 2.6):
        art.via(x, 55.1, 0.2)
        if x < -104 or x > -9 and x < 77:
            art.via(x, -46.6, 0.2)

    for j, x in enumerate(LANES):                               # sixteen lanes sweep from the fingers into the processor
        level, up = -29.4 - 0.62 * j, -26.2 + 0.94 * j
        path_ = [(x + 0.5, -51.0), (x + 0.5, level - 1.2), (x + 1.7, level), (up - 1.5, level), (up, level + 1.5), (up, -18.2), (up + 4.4, -13.8)]
        art.bus(path_, 2, 0.3, 0.14, 0.12)
        art.rect(0, x + 0.5, -43.6, 2.0, 2.4, 0)
        for dx in (0, 1):
            art.line(0, [(x + dx, -42.6), (x + dx, -41.9), (x + 0.5 + (dx - 0.5) * 0.3, -41.4)], 0.14)
            art.line(0, [(x + dx, -44.6), (x + dx, -51)], 0.16)
    for k in range(82):
        x = -102.2 + k if k < 11 else -89.2 + (k - 11)
        if k < 11 or not any(abs(x - q) < 0.3 or abs(x - q - 1) < 0.3 for q in LANES):
            art.line(0, [(x, -51), (x, -48.6)], 0.3)
            art.via(x, -48.2, 0.26)

    for x, y, turned in MEMORY:                                 # dense combs between processor and memory
        for k in range(30):
            u = (k - 14.5) * 0.44
            if turned:
                s = 1 if x > 0 else -1
                a, z = GPU[0] + s * 24.5, x - s * 5.5
                start = GPU[1] + (y - GPU[1]) * 0.86 + u * 0.9
                m = (a + z) / 2 - s * 0.6
                art.line(0, [(a, start), (m, start), (m + s * abs(y + u - start), y + u), (z, y + u)], 0.13)
            else:
                a, z = GPU[1] - 20.5, y + 5.5
                start = GPU[0] + (x - GPU[0]) * 0.94 + u
                m = (a + z) / 2 + 0.4
                art.line(0, [(start, a), (start, m), (x + u, m - abs(x + u - start)), (x + u, z)], 0.13)
    for bx, by, n in ((25.5, -31.6, 6), (25.5, -21.0, 5)):      # length matching, folded into the free corner
        for k in range(n):
            y0 = by + k * 1.5
            pts = [(22.2, y0)]
            for q in range(9):
                x = bx + q * 0.9
                pts += [(x, y0), (x, y0 + 1.05), (x + 0.45, y0 + 1.05), (x + 0.45, y0)]
            art.line(0, pts + [(36.0, y0)], 0.13)

    def free(pts, half):
        for (xa, ya), (xb, yb) in zip(pts, pts[1:]):
            n = int(math.hypot(xb - xa, yb - ya) * 5) + 2
            q = np.linspace(0, 1, n)
            d = Vector((yb - ya, xa - xb)).normalized()
            for off in np.arange(-half, half + 0.1, 0.18):
                i = ((xa + (xb - xa) * q + d.x * off + 146) * 6).astype(int)
                j = ((ya + (yb - ya) * q + d.y * off + 56) * 6).astype(int)
                if (i < 6).any() or (j < 6).any() or (i >= busy.shape[1] - 6).any() or (j >= busy.shape[0] - 6).any() or busy[j, i].any():
                    return False
        return True

    def occupy(pts, half):
        for (xa, ya), (xb, yb) in zip(pts, pts[1:]):
            q = np.linspace(0, 1, int(math.hypot(xb - xa, yb - ya) * 8) + 2)
            d = Vector((yb - ya, xa - xb)).normalized()
            for off in np.arange(-half, half + 0.1, 0.12):
                busy[((ya + (yb - ya) * q + d.y * off + 56) * 6).astype(int), ((xa + (xb - xa) * q + d.x * off + 146) * 6).astype(int)] = True

    turns = [(1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1), (0, -1), (1, -1)]
    for _ in range(9000):                                       # quiet buses in whatever room is left
        n, pitch = rnd.choice([1, 1, 2, 3, 4, 6, 8, 10]), rnd.choice([0.36, 0.42])
        x, y, d = rnd.uniform(-130, 122), rnd.uniform(-46, 55), rnd.randrange(0, 8, 2)
        pts = [(x, y)]
        for leg in range(rnd.randrange(2, 5)):
            r = rnd.uniform(1.5, 12) if leg % 2 == 0 else rnd.uniform(1, 4)
            x, y = x + turns[d][0] * r, y + turns[d][1] * r
            pts.append((x, y))
            d = (d + rnd.choice((-1, 1))) % 8
        half = (n - 1) * pitch / 2 + 0.35
        if free(pts, half):
            lanes = art.bus(pts, n, pitch, 0.14, 0.14)
            occupy(pts, half)
            for k, lane in enumerate(lanes):
                for end, nxt in ((lane[0], lane[1]), (lane[-1], lane[-2])):
                    q = (Vector(end) - Vector(nxt)).normalized() * (0.25 + 0.5 * (k % 2))
                    art.line(0, [end, (end[0] + q.x, end[1] + q.y)], 0.14)
                    art.via(end[0] + q.x, end[1] + q.y, 0.17)
    for _ in range(900):                                        # ground stitching in small regular groups
        x, y, nx, ny = rnd.uniform(-130, 120), rnd.uniform(-45, 54), rnd.randrange(2, 7), rnd.randrange(1, 4)
        x, y = round(x / 0.9) * 0.9, round(y / 0.9) * 0.9
        at = cells_of(x - 0.5, y - 0.5, x + nx * 0.9, y + ny * 0.9)
        if not busy[at].any():
            busy[at] = True
            for i in range(nx):
                for j in range(ny):
                    art.via(x + i * 0.9, y + j * 0.9, 0.18)

    for x, y, w, h in t.pads:                                   # pads, each in its small window in the mask
        art.rect(0, x, y, w + 0.22, h + 0.22, 0.0, 0.1)
    for x, y, w, h in t.pads:
        art.rect(0, x, y, w, h, 0.7, 0.06)
        art.rect(1, x, y, w, h, 1.0, 0.06)
    for k in range(82):
        x = -102.2 + k if k < 11 else -89.2 + (k - 11)
        art.rect(1, x, -53.2, 0.7, 4.2)
    for x, y in [*MOUNT, *HOLES]:
        art.disc(0, x, y, 3.7, 0.0)
        art.disc(1, x, y, 3.2)
        art.disc(0, x, y, 3.2, 0.8)

    def frame_(x, y, w, h, arm=1.6, line=0.16):                 # ink corners around a package
        for sx in (-1, 1):
            for sy in (-1, 1):
                cx, cy = x + sx * w / 2, y + sy * h / 2
                art.line(2, [(cx - sx * arm, cy), (cx, cy), (cx, cy - sy * arm)], line)
    frame_(*GPU, 52, 44, 4.0, 0.2)
    for x, y, turned in MEMORY:
        frame_(x, y, *((13.2, 15.2) if turned else (15.2, 13.2)), 1.4)
    for kind, x0, y0, x1, y1 in t.yards:
        if kind.startswith(("qfn", "soic", "sot236", "crystal")) and x1 - x0 > 3.5:
            frame_((x0 + x1) / 2, (y0 + y1) / 2, x1 - x0 + 0.2, y1 - y0 + 0.2, 0.8, 0.13)
        elif kind == "can":
            x, y = (x0 + x1) / 2, (y0 + y1) / 2
            art.line(2, [(x + 4.0 * math.cos(math.radians(a)), y + 4.0 * math.sin(math.radians(a))) for a in range(-50, 231, 10)], 0.13)
    art.a[:, :, 2] *= 1 - art.a[:, :, 1]
    art.save(path)


HOLES = [(-139.0, 50.0), (-139.0, -41.5), (72.5, -42.4), (119.5, 49.5)]       # where the backplate is screwed on
GLOW = (1.0, 0.145, 0.0098)             # the site's signal orange, as in kit.glow()


def memory_chip(col, board, bench, cells, index, x, y, turned):
    """A 14 x 12 mm memory package with eight windows in its top, one expert under each."""
    if "memory" not in bench.made:
        p, windows = Part(), []
        at = [((c - 1.5) * 2.62, 1.75 + (0.5 - r) * 2.62) for r in range(2) for c in range(4)]
        for cx, cy in at:
            windows.append((rounded(2.02, 2.02, 0.12, 2, cx, cy), 0.30))
        p.add(slab(rect(13.7, 11.7), 0.2, 0.42, ceramic((0.020, 0.024, 0.022)), bevel=0.03, seg=1))
        p.add(slab(rect(14, 12), 0.42, 1.25, bench.mold, pockets=windows, bevel=0.07, seg=2))
        ball = turn([(0, 0.2), (0.17, 0.16), (0.22, 0.09), (0.16, 0.0)], bench.tin, 8)
        for k in range(18):
            for s in (-1, 1):
                p.add(ball, ((k - 8.5) * 0.75, s * 5.5, 0))
        for k in range(14):
            for s in (-1, 1):
                p.add(ball, (s * 6.5, (k - 6.5) * 0.78, 0))
        p.add(bench.word("8GB 2447", 1.05, bench.laser), (-1.4, -2.5, 1.256)).add(bench.word("D9-1407-C2", 1.05, bench.laser), (-0.7, -4.2, 1.256))
        p.add(slab(circle(0.32, 20, 6.1, -5.1), 1.24, 1.256, bench.laser, bevel=0))
        window = slab(rounded(1.90, 1.90, 0.10, 2), 0, 0.2, kit.cell_material("cell_memory", (0.013, 0.0135, 0.0145), 0.34), bevel=0.06, seg=2)
        bench.made["memory"] = p, window, at
    p, window, at = bench.made["memory"]
    root = pivot(f"memory_{index}", col, board, (x * MM, y * MM, 0), (0, 0, turned))
    p.obj("memory_chip", col, root)
    for k, (cx, cy) in enumerate(at):
        o = window.obj(f"expert_{index * 8 + k}", col, root, (cx, cy, 0.97))
        o.color = (*GLOW, 0.0)
        cells[index * 8 + k] = o


def build_board(col, board):
    t = Bench()
    populate(t)
    for line in t.overlaps():
        print("CARD overlap:", line, flush=True)
    key = zlib.crc32(repr((t.pads, t.yards, artwork.__code__.co_code, artwork.__code__.co_consts)).encode())
    path = os.path.join(ART, f"board_{key:08x}.png")
    if not os.path.exists(path):
        artwork(t, path)
    core = material("card_laminate", lambda n, l, b, m: setp(b, base=(0.035, 0.030, 0.020), rough=0.6))
    holes = [circle(1.6, 24, x, y) for x, y in [*MOUNT, *HOLES]]
    pcb = slab(board_outline(), -PCB_T, 0, solder_mask(f"card_mask_{key:08x}", path, PCB), holes, bevel=0.1, seg=1)
    pcb.repaint(core, lambda n: np.abs(n[:, 2]) < 0.9)
    pcb.repaint(plastic(0.010, 0.35, "card_mask_plain"), lambda n: n[:, 2] < -0.9)
    pcb.obj("pcb", col, board)
    t.parts.obj("board_parts", col, board)
    t.print.obj("board_ink", col, board)

    fingers = Part()
    contact = slab(rounded(0.7, 4.2, 0.12, 2), 0, 0.04, t.gold, bevel=0.015, seg=1)
    for k in range(82):
        x = -102.2 + k if k < 11 else -89.2 + (k - 11)
        fingers.add(contact, (x, -53.2, 0))
        fingers.add(contact, (x, -53.2, -PCB_T - 0.04))
    fingers.obj("gold_fingers", col, board)
    cells = {}
    for i, (x, y, turned) in enumerate(MEMORY):
        memory_chip(col, board, t, cells, i, x, y, turned)
    return cells


# ------------------------------------------------------------------------------------------ back and bracket

def build_back(col, back):
    plate = brushed("card_back", (0.035, 0.036, 0.038), 0.36, depth=0.03)
    outline = [(-146.5, -46.5), (141.4, -46.5), (149.4, -38.5), (149.4, 64.5), (141.0, 72.9), (-146.5, 72.9)]
    windows = [rect(57, 60, 112.5, -8, 6)[::-1], rect(84, 74, *GPU, 6)[::-1]]
    slab(outline, BACK, -3.9, plate, windows, bevel=0.5).obj("backplate", col, back)


def build_bracket(col, bracket):
    steel = brushed("card_bracket", (0.50, 0.50, 0.505), 0.30, (0, 1, 0), 180, 0.5)
    ports = [rect(17.0, 5.6, y, 3.4, 0.6) for y in (-28, -8, 12, 32)]
    vents = [soft(rect(2.2, 18, -38 + 4.2 * k, 22), 1.0, 3, True) for k in range(21)]
    outline = [(-62, 2), (-58, -3.5), (58, -3.5), (58, 35.5), (-50, 35.5), (-54, 32), (-62, 32)]
    Part().add(slab(soft(outline, 1.0, 3, True), -150.0, -149.1, steel, ports + vents, bevel=0.15), m=YZ).obj("bracket_plate", col, bracket)


# ------------------------------------------------------------------------------------------- assembly

def build(col, parent=None):
    """Makes the card in col. Returns its pivots; all of them rest at (0, 0, 0) of the card's root."""
    root = pivot("card", col, parent)
    board = pivot("card_board", col, root)
    sink = pivot("card_sink", col, root)
    front = pivot("card_front", col, root)
    back = pivot("card_back", col, root)
    bracket = pivot("card_bracket", col, board)
    die_anchor = pivot("die_anchor", col, board, (GPU[0] * MM, GPU[1] * MM, 0))
    cells = build_board(col, board)
    build_sink(col, sink)
    rotors = build_front(col, front)
    build_back(col, back)
    build_bracket(col, bracket)
    return dict(root=root, front=front, rotors=rotors, sink=sink, board=board, back=back, bracket=bracket, die_anchor=die_anchor, cells=cells)


# ------------------------------------------------------------------------------------------- look-dev

SPREAD = dict(back=-0.5, board=0.0, sink=0.9, front=2.1)
# name: (parts separated, camera position, target, lens, f-stop, parts left out)
VIEWS = dict(
    closed=(0, (-2.2, -5.6, 1.7), (0.02, -0.2, 0.08), 60, None, ()),
    open=(1, (-4.6, -7.2, 2.2), (0.0, -0.9, 0.05), 55, None, ()),
    open_back=(1, (4.4, 6.0, 1.8), (0.0, -0.8, 0.05), 50, None, ()),
    edge=(0, (0.5, -2.4, 4.9), (0.02, -0.2, 0.2), 60, None, ()),
    fan=(0, (0.35, -1.9, 0.75), (0.0, -0.4, 0.2), 60, 8, ()),
    corner=(0, (2.3, -1.6, 1.5), (1.25, -0.35, 0.45), 70, 8, ()),
    sink=(0, (-1.9, -4.6, 1.9), (0.0, -0.2, 0.1), 55, None, ("front",)),
    fins=(0, (-0.95, -1.3, 0.95), (-0.42, -0.2, 0.2), 70, 8, ("front",)),
    under=(0, (1.6, 4.2, 1.7), (0.05, 0, 0.1), 60, None, ("front", "board", "back")),
    plate=(0, (0.5, 1.5, 0.55), (0.05, 0, 0.06), 60, 8, ("front", "board", "back")),
    board=(0, (-1.2, -4.6, 1.9), (-0.05, 0, 0.0), 50, None, ("front", "sink")),
    chip=(0, (-0.55, -1.35, 0.75), (0.05, 0, 0.09), 60, 8, ("front", "sink")),
    vrm=(0, (0.75, -0.75, 1.15), (0.2, -0.03, 0.42), 70, 8, ("front", "sink")),
    memory=(0, (-0.55, -0.50, 0.30), (-0.30, -0.01, 0.05), 80, 8, ("front", "sink")),
    fingers=(0, (-1.05, -0.75, -0.75), (-0.62, 0, -0.47), 70, 8, ("front", "sink")),
    power=(0, (1.35, -0.8, 1.25), (0.95, -0.05, 0.42), 70, 8, ("front", "sink")),
    ports=(0, (-2.5, -1.1, 0.7), (-1.42, -0.05, 0.02), 60, 8, ("front", "sink")),
    left=(0, (-1.15, -1.25, 0.75), (-0.85, 0, 0.02), 60, 8, ("front", "sink")),
    rear=(0, (-1.6, 5.2, 1.6), (0.02, 0, 0.05), 55, None, ()),
    bracket=(0, (-3.4, -1.2, 0.6), (-1.5, -0.2, 0.0), 60, None, ()),
    shell_back=(0, (1.5, 4.0, 1.6), (0.0, -0.3, 0.1), 55, None, ("sink", "board", "back")),
)


def rig(level=1.0):
    """Dark room, one long soft box above left, a strip along the top edge, a cool rim, a weak fill."""
    world((0.010, 0.0108, 0.0115))
    area("key", (-3.6, -4.6, 4.4), (0, -0.3, 0), 3.4, 330 * level, (1, 0.96, 0.90), size_y=2.2)
    area("strip", (0.6, -1.0, 4.2), (0.1, -0.3, 0), 5.0, 120 * level, (1, 0.98, 0.95), size_y=0.5)
    area("rim", (4.6, 2.6, 2.2), (0, 0, 0), 1.2, 210 * level, (0.82, 0.90, 1), size_y=3.6)
    area("fill", (3.6, -5.6, -0.6), (0, 0, 0), 4.5, 60 * level, (0.86, 0.93, 1))
    area("behind", (-1.5, 5.5, 3.4), (0, 0, 0), 3.0, 160 * level, (0.95, 0.97, 1))


def family(o):
    return [o, *[c for k in o.children for c in family(k)]]


if __name__ == "__main__":
    OUT = os.path.join(WORK, "card")
    t0 = time.time()
    reset()
    card = build(collection("card"))
    print(f"STATS built in {time.time() - t0:.1f}s", flush=True)
    die = block(50, 42, 1.5, epoxy(), (*GPU, 0), 0.2)
    die.add(block(36, 18, 0.8, metal("steel"), (*GPU, 1.5), 0.08))
    die.obj("placeholder_die", bpy.data.collections["card"], card["board"])
    card["root"].rotation_euler = (math.radians(90), 0, 0)
    stats()
    size = tuple(int(v) for v in os.environ.get("SIZE", "1280x720").split("x"))
    rig(float(os.environ.get("LIGHT", "1")))
    for shot in filter(None, os.environ.get("SHOTS", "closed").split(",")):
        apart, eye, target, lens, fstop, without = VIEWS[shot]
        for key, z in SPREAD.items():
            card[key].location.z = z * apart
            for o in family(card[key]):
                o.hide_render = key in without
        camera(eye, target, lens, fstop)
        shoot(f"{OUT}/{os.environ.get('TAG', 'r0')}_{shot}.png", size, int(os.environ.get("SPP", "48")))
