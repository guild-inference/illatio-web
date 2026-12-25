"""The PC case: a folded steel body with a walnut front and a glass side, its fans, cables and light.

Origin on the floor under its centre, Z up, front towards +X, glass towards -Y. All sizes in this file are millimetres;
the mesh helpers turn them into scene units. Sheet parts are drawn flat, with their holes, and then folded, so bends,
thickness and cut edges are where they would be in a real one.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kit
from kit import *
from mathutils.geometry import delaunay_2d_cdt

OUT = os.path.join(WORK, "case")

# ------------------------------------------------------------------------------------------- layout
XR, XF = -225.0, 208.5          # the steel body, rear and front; the walnut stands in front of it, up to 225
ZB, ZT = 20.0, 470.0            # its bottom and top; the feet carry it
HW = 110.0                      # half its width
R_REAR, R_FRONT = 18.0, 4.0     # corners of the body seen from the side
SHEET, LIP, GAP = 1.5, 6.0, 1.2  # steel thickness, visible width of the frame round the glass, gap to the glass

OPEN = (-205.0, 41.0, 187.0, 451.0)       # the way in behind the glass: x0, z0, x1, z1
WALL = -205.2                   # inner face of the rear wall: the bracket of the card lies against it
TRAY = 80.0                     # front of the motherboard tray
SHROUD = 105.0                  # top of the power supply shroud
BOARD = (-82.0, 72.0, 275.0)    # centre of the motherboard, components towards -Y
FANS_X, FAN_Y = 180.5, -15.5    # middle plane of the two front fans
FAN_Z = (207.0, 350.0)
REAR_FAN = (-192.6, -36.0, 380.0)

SLATS, SLAT_W, SLAT_D = 13, 12.0, 14.5
PITCH = (2 * HW - SLAT_W) / (SLATS - 1)
BROW = 446.0                    # underside of the steel brow over the walnut
SLAT_Z = (31.0, BROW - 2.0)


# ------------------------------------------------------------------------------------ flat outlines
# Everything is a closed loop of (u, v) points, counter-clockwise.

def rect(u0, v0, u1, v1, r=0.0, n=6):
    """A rectangle with rounded corners. r is one radius or four: (u1, v0), (u1, v1), (u0, v1), (u0, v0)."""
    r = (r,) * 4 if isinstance(r, (int, float)) else r
    out = []
    for q, (cu, cv, su, sv, a0) in zip(r, ((u1, v0, -1, 1, -90), (u1, v1, -1, -1, 0), (u0, v1, 1, -1, 90), (u0, v0, 1, 1, 180))):
        if q <= 0:
            out.append((cu, cv))
            continue
        for i in range(n + 1):
            a = math.radians(a0 + 90 * i / n)
            out.append((cu + su * q + q * math.cos(a), cv + sv * q + q * math.sin(a)))
    return out


def disc(u, v, r, n=24, a0=0.0):
    return [(u + r * math.cos(a0 + 2 * math.pi * i / n), v + r * math.sin(a0 + 2 * math.pi * i / n)) for i in range(n)]


def slot(u, v, du, dv, n=5):
    """A hole with round ends, du by dv."""
    return rect(u - du / 2, v - dv / 2, u + du / 2, v + dv / 2, min(du, dv) / 2 * 0.999, n)


def hexes(u0, v0, u1, v1, pitch, r, inside=lambda u, v: True, sides=6, a0=math.pi / 6):
    """Holes in staggered rows, centred in the field."""
    rows = int((v1 - v0) / (pitch * 0.8660254)) + 1
    dv = (v1 - v0 - (rows - 1) * pitch * 0.8660254) / 2
    out = []
    for j in range(rows):
        shift = pitch / 2 * (j % 2)
        n = int((u1 - u0 - shift) / pitch) + 1
        du = (u1 - u0 - (int((u1 - u0) / pitch)) * pitch) / 2
        for i in range(n):
            u, v = u0 + du + shift + i * pitch, v0 + dv + j * pitch * 0.8660254
            if u <= u1 + 1e-6 and inside(u, v):
                out.append(disc(u, v, r, sides, a0))
    return out


def _signed(loop):
    p = np.asarray(loop)
    q = np.roll(p, -1, 0)
    return float((p[:, 0] * q[:, 1] - q[:, 0] * p[:, 1]).sum() / 2)


def grow(loop, d):
    """The loop moved outwards by d, corners mitred."""
    p = np.asarray(loop, float)
    e = np.roll(p, -1, 0) - p
    e /= np.linalg.norm(e, axis=1)[:, None]
    n2 = np.stack([e[:, 1], -e[:, 0]], 1)
    n1 = np.roll(n2, 1, 0)
    return p + (n1 + n2) / (1 + (n1 * n2).sum(1))[:, None] * d


def _inside(p, loop):
    """Which points lie inside a loop."""
    a = np.asarray(loop, float)
    b = np.roll(a, -1, 0)
    x, y = p[:, 0][:, None], p[:, 1][:, None]
    cross = ((a[:, 1] > y) != (b[:, 1] > y)) & (x < (b[:, 0] - a[:, 0]) * (y - a[:, 1]) / (b[:, 1] - a[:, 1] + 1e-30) + a[:, 0])
    return cross.sum(1) % 2 == 1


# --------------------------------------------------------------------------------------------- mesh

def finish(bm, name, sharp=50, smooth=True):
    """To a mesh whose broad faces stay truly flat: corner normals are weighted by face area, so only the bends are round."""
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bm.normal_update()
    split = [e for e in bm.edges if len(e.link_faces) == 2 and e.calc_face_angle(0) > math.radians(sharp)]
    if split:
        bmesh.ops.split_edges(bm, edges=split)
    bmesh.ops.scale(bm, vec=(MM,) * 3, verts=bm.verts[:])
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    if smooth:
        n = len(me.polygons)
        area, normal, count, corner = np.empty(n, np.float32), np.empty(n * 3, np.float32), np.empty(n, np.int32), np.empty(len(me.loops), np.int32)
        me.polygons.foreach_get("area", area)
        me.polygons.foreach_get("normal", normal)
        me.polygons.foreach_get("loop_total", count)
        me.loops.foreach_get("vertex_index", corner)
        total = np.zeros((len(me.vertices), 3))
        np.add.at(total, corner, np.repeat(normal.reshape(-1, 3) * area[:, None], count, axis=0))
        total /= np.maximum(np.linalg.norm(total, axis=1), 1e-20)[:, None]
        me.shade_smooth()
        me.normals_split_custom_set_from_vertices(total)
    return me


def once(key, make):
    """A mesh made once per scene and shared by every object that asks for it."""
    key = ("case",) + key
    if key not in kit._meshes:
        kit._meshes[key] = make()
    return kit._meshes[key]


def stand(name, mesh, mat, col=None, parent=None, loc=(0, 0, 0), rot=(0, 0, 0)):
    """An object from a mesh. loc in millimetres."""
    if mat is not None and not mesh.materials:
        for m in mat if isinstance(mat, (list, tuple)) else (mat,):
            mesh.materials.append(m)
    return put(bpy.data.objects.new(name, mesh), col, parent, [v * MM for v in loc], rot)


def flat(outline, holes=(), t=1.2, bevel=0.2, seg=2):
    """A plate lying in (u, v), its face at w = 0 and its back at w = -t, every rim rounded. Returns a bmesh in mm.

    bevel is one radius for all rims or a list: outline first, then the holes."""
    loops = [list(outline)] + [list(h) for h in holes]
    loops = [lp if _signed(lp) > 0 else lp[::-1] for lp in loops]
    bevels = list(bevel) if isinstance(bevel, (list, tuple)) else [bevel] * len(loops)
    verts, faces, caps = [], [], []
    for k, (lp, b) in enumerate(zip(loops, bevels)):
        b = min(b, t * 0.49)
        way = -1 if k == 0 else 1                     # from the rim into the material
        half = [(b * (1 - math.sin(a)), -b * (1 - math.cos(a))) for a in (math.pi / 2 * i / seg for i in range(seg + 1))] if b > 0 else [(0, 0)]
        rings = half + [(d, -t - w) for d, w in reversed(half)]
        start, n = len(verts), len(lp)
        for d, w in rings:
            verts += [(u, v, w) for u, v in (grow(lp, way * d) if d else lp)]
        for r in range(len(rings) - 1):
            for i in range(n):
                j = (i + 1) % n
                a, c = start + r * n, start + (r + 1) * n
                quad = (a + i, c + i, c + j, a + j)
                faces.append(quad if k == 0 else quad[::-1])
        caps.append((start, start + (len(rings) - 1) * n, n))
    # the two broad faces: one triangulation, used twice
    points = [Vector(verts[s + i][:2]) for s, _, n in caps for i in range(n)]
    top = [s + i for s, _, n in caps for i in range(n)]
    low = [s + i for _, s, n in caps for i in range(n)]
    owner = np.concatenate([[k] * n for k, (_, _, n) in enumerate(caps)])
    edges, o = [], 0
    for _, _, n in caps:
        edges += [(o + i, o + (i + 1) % n) for i in range(n)]
        o += n
    _, _, tris, orig, _, _ = delaunay_2d_cdt(points, edges, [], 1, 1e-7)
    if any(not o for o in orig):
        raise ValueError("outlines cross: a rim is rounded more than its corner radius, or two holes touch")
    tris = np.array([[orig[i][0] for i in f] for f in tris])
    flat_pts = np.array([(p.x, p.y) for p in points])
    mid = flat_pts[tris].mean(1)
    keep = _inside(mid, flat_pts[owner == 0])
    same = (owner[tris] == owner[tris][:, :1]).all(1) & (owner[tris][:, 0] > 0)
    for k in np.unique(owner[tris][same][:, 0]) if same.any() else ():
        pick = np.where(same & (owner[tris][:, 0] == k))[0]
        keep[pick[_inside(mid[pick], flat_pts[owner == k])]] = False
    for a, b, c in tris[keep]:
        p, q, r = flat_pts[a], flat_pts[b], flat_pts[c]
        if (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0]) < 0:
            b, c = c, b
        faces.append((top[a], top[b], top[c]))
        faces.append((low[a], low[c], low[b]))
    bm = bmesh.new()
    vs = [bm.verts.new(v) for v in verts]
    for f in faces:
        bm.faces.new([vs[i] for i in f])
    return bm


PLANES = {                                                  # where (u, v) and the outward side of a plate point
    "front": lambda p, at: (p.x, at - p.z, p.y),            # u = x, v = z, facing -Y
    "back": lambda p, at: (p.x, at + p.z, p.y),             # u = x, v = z, facing +Y
    "right": lambda p, at: (at + p.z, p.x, p.y),            # u = y, v = z, facing +X
    "left": lambda p, at: (at - p.z, p.x, p.y),             # u = y, v = z, facing -X
    "up": lambda p, at: (p.x, p.y, at + p.z),               # u = x, v = y, facing +Z
}


def plate(name, plane, at, outline, mat, holes=(), t=1.2, bevel=0.2, seg=2, col=None, parent=None, loc=(0, 0, 0), rot=(0, 0, 0)):
    """A flat plate whose face lies in a plane at coordinate `at`, its thickness behind it."""
    bm = flat(outline, holes, t, bevel, seg)
    for v in bm.verts:
        v.co = PLANES[plane](v.co, at)
    return stand(name, finish(bm, name), mat, col, parent, loc, rot)


class Path:
    """A line in a plane with rounded corners, measured along itself. Outwards is to the right of travel."""

    def __init__(self, points, radii=()):
        p = [np.array(q, float) for q in points]
        self.parts, u, cur = [], 0.0, p[0]
        for i in range(1, len(p)):
            d = (p[i] - p[i - 1]) / np.linalg.norm(p[i] - p[i - 1])
            r = radii[i - 1] if i - 1 < len(radii) and i < len(p) - 1 else 0
            if r:
                d2 = (p[i + 1] - p[i]) / np.linalg.norm(p[i + 1] - p[i])
                turn = math.atan2(d[0] * d2[1] - d[1] * d2[0], d @ d2)
                cut = r * math.tan(abs(turn) / 2)
            end = p[i] - d * cut if r else p[i]
            n = np.array((d[1], -d[0]))
            self.parts.append(("line", u, u + np.linalg.norm(end - cur), cur, d, n))
            u = self.parts[-1][2]
            cur = end
            if r:
                s = math.copysign(1, turn)
                n2 = np.array((d2[1], -d2[0]))
                self.parts.append(("arc", u, u + r * abs(turn), end - n * r * s, r, s, n, n2, turn))
                u = self.parts[-1][2]
                cur = p[i] + d2 * cut
        self.length = u

    def at(self, u, h=0.0):
        """The point at u, moved outwards by h."""
        for part in self.parts:
            if u <= part[2] + 1e-9:
                break
        if part[0] == "line":
            return part[3] + part[4] * (u - part[1]) + part[5] * h
        _, u0, _, c, r, s, n, n2, turn = part
        reach = r + s * h
        if reach < 0:                                       # tighter than the bend: the two legs simply meet
            return c + s * (n + n2) * reach / (1 + n @ n2)
        a = (u - u0) / r * s
        m = np.array((n[0] * math.cos(a) - n[1] * math.sin(a), n[0] * math.sin(a) + n[1] * math.cos(a)))
        return c + m * s * reach

    def cuts(self, step):
        """Where a sheet needs an edge to follow the bends."""
        out = []
        for part in self.parts:
            if part[0] == "arc":
                n = max(2, int(math.ceil(abs(math.degrees(part[8])) / step)))
                out += [part[1] + (part[2] - part[1]) * i / n for i in range(n + 1)]
        return [c for c in out if 1e-4 < c < self.length - 1e-4]

    def find(self, x, y):
        """How far along the line this point lies (on its straight parts)."""
        best = None
        for part in self.parts:
            if part[0] == "line":
                k = float(np.clip((np.array((x, y)) - part[3]) @ part[4], 0, part[2] - part[1]))
                d = np.linalg.norm(part[3] + part[4] * k - (x, y))
                if best is None or d < best[0]:
                    best = (d, part[1] + k)
        return best[1]


def sheet(name, pu, pv, to, mat, holes=(), outline=None, t=1.2, bevel=0.2, seg=2, step=10, col=None, parent=None):
    """A flat steel sheet folded along two directions: u follows the path pu, v follows pv, whose second coordinate is the
    distance outwards from pu. to(a, b, c) places it: a, b in pu's plane, c along the fold."""
    bm = flat(outline or rect(0, 0, pu.length, pv.length), holes, t, bevel, seg)
    for path, axis in ((pu, (1, 0, 0)), (pv, (0, 1, 0))):
        for c in path.cuts(step if path is pu else 22.5):
            bmesh.ops.bisect_plane(bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:], dist=1e-5, plane_co=[k * c for k in axis], plane_no=axis)
    for v in bm.verts:
        c, h = pv.at(v.co.y, v.co.z)
        a, b = pu.at(v.co.x, h)
        v.co = to(a, b, c)
    bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=1e-4)
    bmesh.ops.dissolve_degenerate(bm, edges=bm.edges[:], dist=1e-5)
    return stand(name, finish(bm, name), mat, col, parent)


def loft(name, rings, mat, around=True, along=False, caps=False, sharp=50, uv=None, col=None, parent=None, loc=(0, 0, 0), rot=(0, 0, 0), mesh_only=False):
    """A skin over rings of points. around closes each ring, along joins the last ring to the first."""
    p = np.asarray(rings, float)
    m, n = p.shape[:2]
    bm = bmesh.new()
    vs = [[bm.verts.new(q) for q in r] for r in p]
    layer = bm.loops.layers.uv.new("UVMap") if uv is not None else None
    for i in range(m if along else m - 1):
        for j in range(n if around else n - 1):
            i2, j2 = (i + 1) % m, (j + 1) % n
            f = bm.faces.new((vs[i][j], vs[i][j2], vs[i2][j2], vs[i2][j]))
            if layer:
                for loop, (a, b) in zip(f.loops, ((i, j), (i, j + 1), (i + 1, j + 1), (i + 1, j))):
                    loop[layer].uv = (b / n, uv[a])
    if caps:
        bm.faces.new(vs[0])
        bm.faces.new(vs[-1])
    me = finish(bm, name, sharp)
    return me if mesh_only else stand(name, me, mat, col, parent, loc, rot)


def turn(name, profile, mat, steps=48, sharp=50, col=None, parent=None, loc=(0, 0, 0), rot=(0, 0, 0)):
    """Spins a profile [(radius, z), ...] about Z. A radius of 0 closes the end."""
    def make():
        rings = [[(max(r, 1e-3) * math.cos(2 * math.pi * i / steps), max(r, 1e-3) * math.sin(2 * math.pi * i / steps), z) for i in range(steps)] for r, z in profile]
        return loft(name, rings, None, sharp=sharp, mesh_only=True)
    return stand(name, once(("turn", tuple(profile), steps, mat.name), make), mat, col, parent, loc, rot)


def bar(name, size, mat, bevel=0.4, seg=2, col=None, parent=None, loc=(0, 0, 0), rot=(0, 0, 0)):
    """A box centred on loc with rounded edges and flat faces."""
    def make():
        bm = bmesh.new()
        bmesh.ops.create_cube(bm, size=1)
        bmesh.ops.scale(bm, vec=size, verts=bm.verts)
        if bevel:
            bmesh.ops.bevel(bm, geom=bm.edges[:], offset=min(bevel, min(size) * 0.49), segments=seg, profile=0.5, affect="EDGES")
        return finish(bm, name)
    return stand(name, once(("bar", tuple(size), bevel, seg, mat.name), make), mat, col, parent, loc, rot)


def pose(x, z):
    """Rotation, in degrees, that sends local X to x and local Z to z."""
    x, z = Vector(x).normalized(), Vector(z).normalized()
    y = z.cross(x)
    return [math.degrees(a) for a in Matrix((x, y, z)).transposed().to_euler()]


# ----------------------------------------------------------------------------------------- materials

class Net:
    """Shorthand for shader arithmetic. Every value may be a number or the output of another node."""

    def __init__(self, n, l):
        self.n, self.l = n, l

    def feed(self, socket, v):
        if isinstance(v, bpy.types.NodeSocket):
            self.l.new(v, socket)
        elif isinstance(v, (tuple, list)) and socket.type == "RGBA" and len(v) == 3:
            socket.default_value = (*v, 1)
        else:
            socket.default_value = v

    def op(self, kind, a, b=0.0, c=0.0, clamp=False):
        m = self.n.new("ShaderNodeMath")
        m.operation, m.use_clamp = kind, clamp
        for s, v in zip(m.inputs, (a, b, c)):
            self.feed(s, v)
        return m.outputs[0]

    def vec(self, kind, a, b):
        m = self.n.new("ShaderNodeVectorMath")
        m.operation = kind
        self.feed(m.inputs[0], a)
        self.feed(m.inputs[1], b)
        return m.outputs["Value" if kind in ("LENGTH", "DOT_PRODUCT", "DISTANCE") else "Vector"]

    def xyz(self, x, y, z):
        m = self.n.new("ShaderNodeCombineXYZ")
        for s, v in zip(m.inputs, (x, y, z)):
            self.feed(s, v)
        return m.outputs[0]

    def split(self, v, colour=False):
        m = self.n.new("ShaderNodeSeparateColor" if colour else "ShaderNodeSeparateXYZ")
        self.l.new(v, m.inputs[0])
        return m.outputs

    def noise(self, v, detail=3, rough=0.5, dims="3D"):
        m = self.n.new("ShaderNodeTexNoise")
        m.noise_dimensions = dims
        m.inputs["Scale"].default_value, m.inputs["Detail"].default_value, m.inputs["Roughness"].default_value = 1, detail, rough
        self.feed(m.inputs["W" if dims == "1D" else "Vector"], v)
        return m.outputs[0]

    def step(self, x, a, b, lo=0.0, hi=1.0, smooth=True):
        m = self.n.new("ShaderNodeMapRange")
        m.interpolation_type = "SMOOTHSTEP" if smooth else "LINEAR"
        for k, v in (("Value", x), ("From Min", a), ("From Max", b), ("To Min", lo), ("To Max", hi)):
            self.feed(m.inputs[k], v)
        return m.outputs["Result"]

    def blend(self, f, a, b, kind="MIX"):
        m = self.n.new("ShaderNodeMix")
        m.data_type, m.blend_type = "RGBA", kind
        for k, v in (("Factor", f), ("A", a), ("B", b)):
            self.feed(next(i for i in m.inputs if i.name == k and i.enabled), v)
        return next(o for o in m.outputs if o.enabled)

    def coords(self, kind="Object"):
        return self.n.new("ShaderNodeTexCoord").outputs[kind]

    def bump(self, b, height, strength, distance):
        m = self.n.new("ShaderNodeBump")
        m.inputs["Strength"].default_value, m.inputs["Distance"].default_value = strength, distance
        self.l.new(height, m.inputs["Height"])
        self.l.new(m.outputs["Normal"], b.inputs["Normal"])


def coat(shade=0.02, rough=0.5, name=None):
    """Black powder coat: a fine, even orange peel with a soft sheen, a little uneven where hands have been."""
    def build(n, l, b, m):
        k = Net(n, l)
        setp(b, base=(shade, shade * 1.01, shade * 1.03), spec=0.5)
        p = k.coords()
        hand = k.noise(k.vec("MULTIPLY", p, (1.1, 1.1, 1.1)), 4, 0.55)
        peel = k.noise(k.vec("MULTIPLY", p, (420, 420, 420)), 2, 0.6)
        k.feed(b.inputs["Roughness"], k.op("ADD", k.step(hand, 0.3, 0.72, rough - 0.045, rough + 0.055), k.op("MULTIPLY", k.op("SUBTRACT", peel, 0.5), 0.10)))
        k.bump(b, peel, 0.13, 0.0016)
    return material(name or f"case_coat_{shade}_{rough}", build)


def walnut():
    """Oiled walnut, cut from a trunk that stands along local Z: growth rings, brown streaks, fibres and pores run through
    the volume, so faces and end grain agree. Each slat picks its own piece of the tree through obj.color (three random
    numbers, and its tone in alpha)."""
    def build(n, l, b, m):
        k = Net(n, l)
        info = n.new("ShaderNodeObjectInfo")
        r, g, s = k.split(info.outputs["Color"], True)
        cm = k.vec("MULTIPLY", k.coords(), (10, 10, 10))
        q = k.vec("ADD", cm, k.xyz(k.op("MULTIPLY", r, 90), k.op("MULTIPLY", g, 90), k.op("MULTIPLY", s, 700)))
        x, y, z = k.split(cm)
        # how the tree grew: slow bends, and small ones where it healed round a twig
        sway = k.op("SUBTRACT", k.noise(k.vec("MULTIPLY", q, (0.16, 0.16, 0.045)), 2), 0.5)
        shake = k.op("SUBTRACT", k.noise(k.vec("MULTIPLY", q, (0.9, 0.9, 0.16)), 3), 0.5)
        angle = k.op("MULTIPLY_ADD", r, 2.4, -1.2)
        reach = k.op("MULTIPLY_ADD", g, 5.0, 4.0)
        dx = k.op("ADD", x, k.op("MULTIPLY", reach, k.op("COSINE", angle)))
        dy = k.op("ADD", y, k.op("MULTIPLY", reach, k.op("SINE", angle)))
        dist = k.op("SQRT", k.op("ADD", k.op("MULTIPLY", dx, dx), k.op("MULTIPLY", dy, dy)))
        dist = k.op("ADD", dist, k.op("MULTIPLY", z, k.op("MULTIPLY_ADD", s, 0.03, -0.015)))
        dist = k.op("ADD", dist, k.op("ADD", k.op("MULTIPLY", sway, 1.5), k.op("MULTIPLY", shake, 0.22)))
        ring = k.op("ADD", k.op("MULTIPLY", dist, 3.1), k.op("MULTIPLY", k.noise(k.op("MULTIPLY", dist, 0.9), 1, dims="1D"), 2.2))
        phase, year = k.op("FRACT", ring), k.op("FLOOR", ring)
        weight = k.noise(k.op("MULTIPLY", year, 3.71), 0, dims="1D")
        late = k.op("MULTIPLY", k.op("MULTIPLY", k.step(phase, 0.35, 0.93), k.step(phase, 1.0, 0.95)), k.step(weight, 0.3, 0.7, 0.35, 1.0))
        # pigment lies in long uneven streaks, fibres and pores follow the trunk
        streak = k.noise(k.vec("MULTIPLY", q, (2.6, 2.6, 0.055)), 4, 0.62)
        fibre = k.noise(k.vec("MULTIPLY", q, (24, 24, 0.55)), 3, 0.62)
        pore = k.noise(k.vec("MULTIPLY", q, (58, 58, 1.7)), 1, 0.5)
        pore = k.op("MULTIPLY", k.step(pore, 0.60, 0.70), k.step(phase, 0.75, 0.1, 0.35, 1.0))
        dark = k.op("ADD", k.op("MULTIPLY", late, 0.50), k.op("MULTIPLY", k.step(streak, 0.40, 0.70), 0.50), clamp=True)
        wood = k.blend(dark, (0.180, 0.102, 0.058), (0.050, 0.0255, 0.0150))
        wood = k.blend(k.step(fibre, 0.32, 0.68, 0.0, 0.42), wood, (0.078, 0.041, 0.0230))
        wood = k.blend(k.op("MULTIPLY", pore, 0.72), wood, (0.024, 0.0105, 0.0055))
        wood = k.blend(1.0, wood, k.xyz(info.outputs["Alpha"], info.outputs["Alpha"], info.outputs["Alpha"]), "MULTIPLY")
        l.new(wood, b.inputs["Base Color"])
        setp(b, spec=0.36)
        k.feed(b.inputs["Roughness"], k.op("ADD", k.step(fibre, 0.3, 0.7, 0.50, 0.62), k.op("MULTIPLY", pore, 0.22)))
        k.bump(b, k.op("SUBTRACT", k.op("MULTIPLY", fibre, 0.35), pore), 0.30, 0.0011)
    return material("case_walnut", build)


def sleeving():
    """Braided cable sleeve. The mesh carries u = round the cable, v = centimetres along it."""
    def build(n, l, b, m):
        k = Net(n, l)
        u, v, _ = k.split(k.coords("UV"))
        a, c = k.op("MULTIPLY", u, 2 * math.pi * 8), k.op("MULTIPLY", v, 2 * math.pi * 7.5)
        weave = k.op("MULTIPLY", k.op("SINE", k.op("ADD", a, c)), k.op("SINE", k.op("SUBTRACT", a, c)))
        setp(b, base=(0.0105, 0.0105, 0.011), spec=0.42, sheen=0.04)
        k.feed(b.inputs["Roughness"], k.step(weave, -1, 1, 0.68, 0.5))
        k.bump(b, weave, 0.35, 0.0018)
    return material("case_sleeve", build)


def mesh_screen(pitch=2.6, hole=1.0, shade=0.018, axes=(1, 2), name="case_mesh"):
    """Fine perforated steel on a plain face: the holes are really open, but drawn by the shader. Sizes in mm."""
    def build(n, l, b, m):
        k = Net(n, l)
        setp(b, base=(shade,) * 3, rough=0.5)
        parts = k.split(k.coords())
        u, v = (k.op("DIVIDE", parts[i], pitch * MM) for i in axes)
        v2 = k.op("DIVIDE", v, 0.8660254)
        row = k.op("FLOOR", v2)
        du = k.op("SUBTRACT", k.op("FRACT", k.op("ADD", u, k.op("MULTIPLY", row, 0.5))), 0.5)
        dv = k.op("MULTIPLY", k.op("SUBTRACT", k.op("FRACT", v2), 0.5), 0.8660254)
        far = k.op("SQRT", k.op("ADD", k.op("MULTIPLY", du, du), k.op("MULTIPLY", dv, dv)))
        k.feed(b.inputs["Alpha"], k.op("GREATER_THAN", far, hole / pitch))
    return material(name, build)


def pane(edge=False):
    """Clear tempered glass, wiped but not sterile; its ground edge gathers the green of the melt."""
    if edge:
        return glass((0.42, 0.60, 0.54), 0.06)
    def build(n, l, b, m):
        k = Net(n, l)
        tint = (0.90, 0.915, 0.91)
        setp(b, base=tint, rough=0.0, trans=1, ior=1.5)
        p = k.coords()
        # a cloth was drawn over it in wide arcs, a hand touched it near the edge, and dust has settled since
        arc = k.vec("LENGTH", k.vec("ADD", k.vec("MULTIPLY", p, (1, 0, 1)), (1.7, 0, 3.6)), (0, 0, 0))
        wipe = k.noise(k.xyz(k.op("MULTIPLY", arc, 9), k.op("MULTIPLY", k.noise(k.vec("MULTIPLY", p, (0.5, 0.5, 0.5)), 2), 3), 0), 3, 0.6)
        cloud = k.noise(k.vec("MULTIPLY", p, (0.9, 0.9, 0.9)), 3, 0.6)
        dust = k.noise(k.vec("MULTIPLY", p, (120, 120, 120)), 0)
        film = k.op("ADD", k.op("MULTIPLY", k.step(wipe, 0.45, 0.75), k.step(cloud, 0.38, 0.68, 0.0, 0.0075)), k.op("ADD", k.step(dust, 0.74, 0.78, 0.0, 0.05), 0.0012))
        haze, clear = n.new("ShaderNodeBsdfDiffuse"), n.new("ShaderNodeBsdfTransparent")
        haze.inputs[0].default_value = (0.8, 0.8, 0.78, 1)
        clear.inputs[0].default_value = (*tint, 1)
        out = next(x for x in n if x.type == "OUTPUT_MATERIAL")
        soiled, mix = n.new("ShaderNodeMixShader"), n.new("ShaderNodeMixShader")
        for node, sockets in ((soiled, (film, b.outputs[0], haze.outputs[0])), (mix, (n.new("ShaderNodeLightPath").outputs["Is Shadow Ray"], soiled.outputs[0], clear.outputs[0]))):
            for i, v in enumerate(sockets):
                l.new(v, node.inputs[i])
        l.new(mix.outputs[0], out.inputs["Surface"])
    return material("case_pane", build)


def black_screw():
    """Black oxide over steel: dark, but it still has a metal glint."""
    return anodized((0.075, 0.075, 0.078), 0.30, name="case_screw")


def nylon(shade=0.012, rough=0.36):
    return plastic(shade, rough)


# -------------------------------------------------------------------------------------- small parts

def rivet(col, parent, loc, rot):
    """Blind rivet: a shallow dome with the hole its mandrel left."""
    return turn("rivet", [(0, 0.35), (0.75, 0.35), (0.95, 0.95), (1.6, 0.85), (2.3, 0.45), (2.6, 0.0)], coat(0.022, 0.42), 20, 60, col, parent, loc, rot)


def thumbscrew(col, parent, loc, rot, radius=5.0, height=6.0, mat=None):
    """Knurled head standing on loc, pointing along its +Z."""
    mat = mat or anodized((0.035, 0.036, 0.038), 0.36)
    def make():
        teeth, rings = 30, []
        for r, z, cut in ((0.01, height - 0.5, 0), (radius * 0.52, height - 0.5, 0), (radius * 0.6, height, 0), (radius - 0.8, height, 0), (radius - 0.15, height - 0.7, 0.5), (radius, height - 1.1, 1),
                          (radius, 2.3, 1), (radius - 0.5, 1.8, 0.4), (radius * 0.8, 1.6, 0), (radius * 0.8, 0, 0)):
            rings.append([((r - 0.42 * cut * (i % 2)) * math.cos(math.pi * i / teeth), (r - 0.42 * cut * (i % 2)) * math.sin(math.pi * i / teeth), z) for i in range(2 * teeth)])
        return loft("thumbscrew", rings, None, sharp=38, mesh_only=True)
    return stand("thumbscrew", once(("thumb", radius, height, mat.name), make), mat, col, parent, loc, rot)


def blades(r0, r1, height, count, mat, sweep=26, thick=2.3):
    """All blades of a rotor in one mesh: real wing sections that lean forward to the tip. Turning by +Z moves air to -Z."""
    def make():
        rows, half = 12, 7
        chord = [0.5 - 0.5 * math.cos(math.pi * i / half) for i in range(half + 1)]
        section = [(c, 1) for c in reversed(chord)] + [(c, -1) for c in chord[1:-1]]
        rings = []
        for i in range(rows + 1):
            s = i / rows
            r = r0 + (r1 - r0) * s
            wide = 2 * math.pi / count * (0.96 - 0.12 * s)
            lean = math.radians(sweep) * s ** 1.7
            tall = height * (1.0 - 0.10 * s)
            t = thick * (1 - 0.38 * s)
            ring = []
            for c, side in section:
                a = lean + (0.5 - c) * wide
                body = 5 * t * (0.2969 * math.sqrt(c) - 0.1260 * c - 0.3516 * c * c + 0.2843 * c ** 3 - 0.1036 * c ** 4)
                ring.append((r * math.cos(a), r * math.sin(a), (0.5 - c) * tall + 4 * c * (1 - c) * 2.4 + side * body))
            rings.append(ring)
        one = loft("blade", rings, None, caps=True, sharp=60, mesh_only=True)
        bm = bmesh.new()
        for i in range(count):
            bm.from_mesh(one)
            bmesh.ops.rotate(bm, verts=bm.verts[-len(one.vertices):], cent=(0, 0, 0), matrix=Matrix.Rotation(2 * math.pi / count, 3, "Z") if False else Matrix.Rotation(2 * math.pi * i / count, 3, "Z"))
        bmesh.ops.scale(bm, vec=(1 / MM,) * 3, verts=bm.verts[:])
        return finish(bm, "blades", 60)
    return once(("blades", r0, r1, height, count, sweep), make)


def case_fan(name, size, col, parent, loc, rot, count=9):
    """A case fan, 25 mm deep. Air goes in at +Z and out at -Z, past four struts. Returns the pivot of its rotor."""
    root = pivot(name, col, parent, [v * MM for v in loc], rot)
    black, soft = plastic(0.018, 0.44), rubber()
    h, bore, bolt = size / 2, size / 2 - 3.7, {120: 52.5, 140: 62.25}[size]
    corners = [(sx * bolt, sy * bolt) for sx in (1, -1) for sy in (1, -1)]
    def flange():
        bm = flat(rect(-h, -h, h, h, 7), [disc(0, 0, bore, 96)] + [disc(x, y, 2.3, 16) for x, y in corners], 4.2, [0.6, 2.6] + [0.4] * 4, 3)
        return finish(bm, "fan_flange")
    f = once(("flange", size), flange)
    stand("fan_flange", f, black, col, root, (0, 0, 12.5))
    stand("fan_flange", f, black, col, root, (0, 0, -12.5), (180, 0, 0))
    turn("fan_barrel", [(bore, 8.35), (bore, -8.35), (bore + 1.9, -8.35), (bore + 1.9, 8.35), (bore, 8.35)], black, 96, 40, col, root)
    for x, y in corners:
        turn("fan_post", [(4.6, 8.35), (4.6, -8.35)], black, 20, 50, col, root, (x, y, 0))
    pad = lambda: finish(flat([(h + 0.5, h - 24), (h + 0.5, h - 6.5)] + [(h - 6.5 + 7 * math.cos(math.pi / 2 * i / 6), h - 6.5 + 7 * math.sin(math.pi / 2 * i / 6)) for i in range(1, 6)] + [(h - 6.5, h + 0.5), (h - 24, h + 0.5), (h - 17, h - 11), (h - 11, h - 17)],
                                [disc(bolt, bolt, 3.0, 16)], 1.6, 0.5), "fan_pad")
    p = once(("pad", size), pad)
    for i in range(4):
        stand("fan_pad", p, soft, col, root, (0, 0, 13.6), (0, 0, 90 * i))
        stand("fan_pad", p, soft, col, root, (0, 0, -13.6), (180, 0, 90 * i))
    # the outlet side: a cup for the motor on four struts
    turn("fan_cup", [(0, -11.9), (18.5, -11.9), (20.3, -11.4), (21, -10.4), (21, -7.6), (0, -7.6)], black, 56, 40, col, root)
    for i in range(4):
        a = math.radians(90 * i + 45)
        bar("fan_strut", (bore - 18, 4.2, 3.4), black, 0.9, 2, col, root, ((bore + 20) / 2 * math.cos(a) - 6 * math.sin(a), (bore + 20) / 2 * math.sin(a) + 6 * math.cos(a), -9.9), (0, 0, 90 * i + 45 - 7))
    turn("fan_label", [(0, -12.0), (15.5, -12.0), (15.6, -11.8)], plastic(0.045, 0.5), 48, 40, col, root)
    for i, (line, tall) in enumerate((("DC 12V", 3.6), ("0.18 A", 3.0), ("PWM", 2.4))):
        text(line, tall * MM, ink((0.40, 0.40, 0.39)), ((5.2 - 5.0 * i) * MM, 0, -12.02 * MM), (180, 0, 90), col=col, parent=root)
    rotor = pivot(name + "_rotor", col, root, (0, 0, 1.2 * MM))
    r0 = 20.5
    turn("fan_hub", [(0, 8.6), (13.5, 8.6), (13.9, 8.2), (14.5, 8.2), (14.9, 8.6), (17.6, 8.6), (19.6, 7.9), (r0, 6.1), (r0, -8.0), (0, -8.0)], black, 64, 40, col, rotor)
    stand("fan_blades", blades(r0 - 0.6, bore - 1.3, 14.2, count, black), black, col, rotor)
    return rotor


def grommet(col, parent, u, v, w, h, to, rng, push=None, r=7.0):
    """Rubber lip in a cut-out w by h, closed by slit flaps. to places it. push(t) says how far (0..1) the flaps at
    height t (-1..1) are pushed out by what passes through."""
    soft = rubber()
    root = pivot("grommet", col, parent, [c * MM for c in to[0]], to[1])
    prof = [(-2.3, 0.2), (-2.5, 0.9), (-2.1, 1.7), (-1.2, 2.1), (2.6, 2.1), (3.5, 1.7), (3.9, 0.9), (3.9, 0.02), (0, 0.02), (0, -1.2), (-2.3, -1.2)]
    loft("grommet_lip", [[(a, b, z) for a, b in rect(-w / 2 - d, -h / 2 - d, w / 2 + d, h / 2 + d, r + d, 7)] for d, z in prof], soft, along=True, col=col, parent=root)
    wide = w / 2 - 2.0
    n = max(4, int(round((h - 5) / 5.4)))
    step = (h - 5) / n
    for i in range(n):
        t = (-(h - 5) / 2 + step * (i + 0.5)) / (h / 2)
        for side in (-1, 1):
            out = push(t) if push else 0.0
            bend = math.radians(rng.uniform(4, 30) + 66 * out)
            x, z, rings = side * wide, 0.0, []
            for q in range(6):
                a = bend * q / 5
                nx, nz = -side * -math.sin(a), math.cos(a)
                b = step / 2 - 0.16
                y0 = -(h - 5) / 2 + step * (i + 0.5)
                rings.append([(x + nx * e, y0 + f, z + nz * e) for e, f in ((0.35, -b), (0.62, -b * 0.6), (0.62, b * 0.6), (0.35, b), (-0.5, b), (-0.5, -b))])
                x += -side * math.cos(a) * (wide - 0.35) / 5
                z += math.sin(a) * (wide - 0.35) / 5
            loft("grommet_flap", rings, soft, caps=True, sharp=40, col=col, parent=root)
    return root


def bezier(p0, p1, p2, p3, n=24):
    p0, p1, p2, p3 = (np.array(p, float) for p in (p0, p1, p2, p3))
    t = np.linspace(0, 1, n + 1)[:, None]
    return (1 - t) ** 3 * p0 + 3 * (1 - t) ** 2 * t * p1 + 3 * (1 - t) * t * t * p2 + t ** 3 * p3


def rope(name, points, radius, mat, sides=10, col=None, parent=None, caps=False):
    """A round cable along points (mm), its cross-section carried along without twist."""
    p = np.asarray(points, float)
    d = np.gradient(p, axis=0)
    d /= np.linalg.norm(d, axis=1)[:, None]
    side = np.cross(d[0], (0.31, 0.27, 0.91))
    side /= np.linalg.norm(side)
    run = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))]) / 10
    rings = []
    for q, t in zip(p, d):
        side = side - t * (side @ t)
        side /= np.linalg.norm(side)
        up = np.cross(t, side)
        rings.append([q + radius * (side * math.cos(2 * math.pi * i / sides) + up * math.sin(2 * math.pi * i / sides)) for i in range(sides)])
    return loft(name, rings, mat, uv=run, sharp=70, caps=caps, col=col, parent=parent)


def plug(cols, rows, col, parent, loc, rot, tall=15.0, latch=True):
    """The nylon housing on the end of a power cable: one square tube per wire. Mating face on loc, wires leave along +Z."""
    root = pivot("plug", col, parent, [v * MM for v in loc], rot)
    m = nylon(0.013, 0.40)
    for i in range(cols):
        for j in range(rows):
            x, y = (i - (cols - 1) / 2) * 4.2, (j - (rows - 1) / 2) * 4.2
            bar("plug_cell", (4.12, 4.12, tall), m, 0.45, 2, col, root, (x, y, tall / 2))
    bar("plug_belt", (cols * 4.2 + 0.9, rows * 4.2 + 0.9, 3.2), m, 0.5, 2, col, root, (0, 0, tall * 0.36))
    if latch:
        bar("plug_latch", (5.6, 1.5, tall * 0.86), m, 0.4, 2, col, root, (0, -(rows * 2.1 + 3.0), tall * 0.50), (-2, 0, 0))
        bar("plug_latch_foot", (4.4, 3.4, 2.2), m, 0.3, 2, col, root, (0, -(rows * 2.1 + 1.4), tall * 0.66))
    return root


def comb(cols, rows, pitch, r, col, parent, loc, rot, thick=3.2):
    """Cable comb: a small plate with a scalloped edge that keeps the wires in their rows."""
    def make():
        reach, y0 = r + 1.25, (rows - 1) / 2 * pitch
        xs = [(i - (cols - 1) / 2) * pitch for i in range(cols)]
        edge = []
        for x in np.linspace(xs[-1] + reach * 0.94, xs[0] - reach * 0.94, cols * 7 + 1):
            edge.append((x, y0 + max(math.sqrt(max(reach * reach - (x - c) ** 2, 0)) for c in xs)))
        return finish(flat(edge + [(-x, -y) for x, y in edge], (), thick, 0.35), "comb")
    return stand("comb", once(("comb", cols, rows, pitch, r), make), plastic(0.02, 0.34), col, parent, loc, rot)


# ---------------------------------------------------------------------------------------- assemblies

def body(col, root):
    """One folded steel hoop: top, rear, floor and front plate, its long edges rolled over to frame the glass."""
    m = coat()
    hoop = Path([(0, ZB), (XF, ZB), (XF, ZT), (XR, ZT), (XR, ZB), (0, ZB)], (R_FRONT, R_FRONT, R_REAR, R_REAR))
    over = Path([(HW, -LIP), (HW, 0), (-HW, 0), (-HW, -LIP)], (2.5, 2.5))
    y, top = lambda q: over.find(q, 0), lambda q: hoop.find(q, ZT)
    front, rear = lambda q: hoop.find(XF, q), lambda q: hoop.find(XR, q)
    # the dark gaps between the slats run on over the top as vents
    holes = [slot(top(127 - 78 * i), y((k - 4.5) * PITCH), 70, 4.0) for i in range(4) for k in range(10)]
    holes.append(rect(front(44), y(96), front(446), y(-96), 8))
    holes.append(rect(rear(455), y(97.5), rear(35), y(-97.5), 10))
    sheet("body", hoop, over, lambda a, b, c: (a, c, b), m, holes, t=SHEET, bevel=0.3, col=col, parent=root)
    # steel brow and sill: the walnut stands between them
    plate("brow", "front", -HW, rect(XF + 0.8, BROW, 225, ZT, (1.8, 5, 1.8, 1.8)), m, t=2 * HW, bevel=1.4, seg=3, col=col, parent=root)
    plate("sill", "front", -HW, rect(XF + 0.8, ZB, 225, 29, (1.8, 1.8, 1.8, 1.8)), m, t=2 * HW, bevel=1.4, seg=3, col=col, parent=root)
    # what lies behind the slats
    for z in (66, 235, 404):
        bar("rail", (1.9, 200, 13), m, 0.3, 2, col, root, (XF + 0.97, 0, z))
    plate("front_mesh", "right", XF - 2.2, rect(-97, 43, 97, 447), mesh_screen(), t=0.05, bevel=0, col=col, parent=root)
    plate("top_filter", "up", ZT - 4.5, rect(-150, -92, 170, 92), mesh_screen(1.5, 0.52, 0.012, (0, 1), "case_filter"), t=0.05, bevel=0, col=col, parent=root)
    plate("side_steel", "back", HW - 0.4, side_outline(), m, t=3.4, bevel=1.0, seg=3, col=col, parent=root)


def side_outline(d=0.0):
    e = LIP + GAP - d
    return rect(XR + e, ZB + e, XF - e, ZT - e, (max(R_FRONT - e, 2.0), max(R_FRONT - e, 2.0), R_REAR - e, R_REAR - e), 8)


def slats(col, root):
    """Thirteen walnut slats, edges broken with a soft round, every one its own piece of wood."""
    rng = random.Random(4)
    out = []
    size = (SLAT_D, SLAT_W, SLAT_Z[1] - SLAT_Z[0])
    for i in range(SLATS):
        o = bar("slat", size, walnut(), 2.3, 5, col, root, (225 - SLAT_D / 2 - rng.uniform(0, 0.14), (i - (SLATS - 1) / 2) * PITCH + (rng.uniform(-0.13, 0.13) if 0 < i < SLATS - 1 else 0), sum(SLAT_Z) / 2 + rng.uniform(-0.15, 0.15)), (0, 0, rng.uniform(-0.35, 0.35)))
        o.color = (rng.random(), rng.random(), rng.random(), rng.uniform(0.88, 1.12))
        out.append(o)
    return out


PINS = [(-212.5, 58), (-212.5, 432), (195.2, 58), (195.2, 432)]


def glass_side(col, root):
    """The tempered side panel. Its pivot sits in the middle of the pane, on the outer face."""
    e = LIP + GAP
    cx, cz, y = (XR + XF) / 2, (ZB + ZT) / 2, -(HW - 0.4)
    p = pivot("glass", col, root, (cx * MM, y * MM, cz * MM))
    local = lambda loop: [(a - cx, b - cz) for a, b in loop]
    o = plate("pane", "front", 0, local(side_outline()), None, t=4.0, bevel=0.8, seg=2, col=col, parent=p)
    o.data.materials.append(pane())
    o.data.materials.append(pane(True))
    for f in o.data.polygons:
        f.material_index = 0 if abs(f.normal.y) > 0.999 else 1
    # black ceramic print fired onto the inner face: it hides the steel behind it
    ink_ = material("case_print", lambda n, l, b, m: setp(b, base=(0.006, 0.006, 0.0065), rough=0.35, spec=0.4))
    plate("print", "front", 3.86, local(side_outline(-0.9)), ink_, [local(rect(-202, 44, 184, 448, 9, 8))], t=0.04, bevel=0, col=col, parent=p)
    for x, z in PINS:
        turn("pin", [(4.6, 0), (4.6, 0.6), (4.0, 1.1), (1.7, 1.5), (1.6, 3.4), (2.0, 4.0), (2.5, 5.1), (2.3, 6.2), (1.4, 6.9), (0, 7.1)], metal("steel"), 28, 40, col, p, (x - cx, 4.0, z - cz), (-90, 0, 0))
    return p


def frame(col, root):
    """The steel the glass rests on: a flat ring with its inner edge folded in."""
    m = coat(0.022, 0.5)
    x0, z0, x1, z1 = OPEN
    way = lambda d: rect(x0 - d, z0 - d, x1 + d, z1 + d, 7 + d, 8)
    holes = [way(2.2)] + [disc(x, z, 3.5, 24) for x, z in PINS]
    plate("ring", "front", -104.9, side_outline(5.6), m, holes, t=1.0, bevel=[0.2, 0] + [0.25] * 4, col=col, parent=root)
    plate("ring_back", "back", 104.9, side_outline(5.6), m, t=1.0, bevel=0.2, seg=1, col=col, parent=root)
    prof = [(2.2, 0.0)] + [(2.2 - 2.2 * math.sin(a), 2.2 - 2.2 * math.cos(a)) for a in (math.radians(q) for q in (22.5, 45, 67.5, 90))] + [(0, 7.6), (0.3, 8.0), (0.7, 8.0), (1.0, 7.6), (1.0, 2.2), (2.2, 1.0)]
    loft("ring_lip", [[(a, -104.9 + q, b) for a, b in way(d)] for d, q in prof], m, along=True, sharp=60, col=col, parent=root)
    for x, z in PINS:                                       # the spring clips the pins of the glass snap into
        turn("clip", [(2.6, 0.5), (2.9, 0.8), (4.5, 0.8), (4.9, 0.4), (4.9, 0), (3.4, 0), (3.4, -4), (2.6, -4), (2.6, 0.5)], nylon(0.03, 0.42), 28, 40, col, root, (x, -104.9, z), (90, 0, 0))


GATE = 80.0                     # x of the two tall grommets beside the board


def gate_low(power):
    return power["atx"][1] - 134


def tie_loop(col, parent, loc, rot):
    """A strip of the sheet pressed out into a bridge, to tie cables to."""
    def make():
        line = [(-7, -0.6), (-5.6, -0.4), (-4.4, 0.8), (-3.4, 2.6), (-2.2, 3.4), (2.2, 3.4), (3.4, 2.6), (4.4, 0.8), (5.6, -0.4), (7, -0.6)]
        d = np.gradient(np.array(line), axis=0)
        d /= np.linalg.norm(d, axis=1)[:, None]
        rings = [[(x - n * h, y, z + t * h) for y, h in ((-1.9, 0), (-1.7, 0.45), (1.7, 0.45), (1.9, 0), (1.7, -0.45), (-1.7, -0.45))] for (x, z), (t, n) in zip(line, d)]
        return loft("tie_loop", rings, None, sharp=60, mesh_only=True)
    return stand("tie_loop", once(("tie",), make), coat(0.024, 0.5), col, parent, loc, rot)


def tray(col, root, rng, power):
    """The motherboard tray, stepped forward beside the board to make room for cables behind it."""
    m = coat(0.024, 0.5)
    line = Path([(-205, TRAY), (114, TRAY), (123, TRAY - 14), (193, TRAY - 14)], (2.5, 2.5))
    tall = Path([(466, 11), (466, 0), (SHROUD - 1, 0)], (2.0,))
    x, z = lambda q: line.find(q, TRAY), lambda q: tall.find(q, 0)
    gate = power["atx"][1] - 20
    cuts = [(GATE, gate, 28, 80), (GATE, gate - 114, 28, 80), (power["eps"][0] + 12, 443.5, 44, 17), (0, 113.6, 56, 11.5), (152, 125, 18, 9)]
    wide = lambda q: line.find(q, TRAY - 14)
    holes = [rect((x if a < 114 else wide)(a - w / 2), z(b + h / 2), (x if a < 114 else wide)(a + w / 2), z(b - h / 2), min(5, h * 0.45)) for a, b, w, h in cuts]
    holes += [slot(wide(136 + PITCH * i), z(200), 3.0, 78) for i in range(3)]
    sheet("tray", line, tall, lambda a, b, c: (a, b, c), m, holes, t=1.0, bevel=0.22, col=col, parent=root)
    grommet(col, root, 0, 0, 28, 80, ((GATE, TRAY, gate), (90, 0, 0)), rng, lambda t: 1.0 if abs(t) < 0.68 else 0.12)
    grommet(col, root, 0, 0, 28, 80, ((GATE, TRAY, gate - 114), (90, 0, 0)), rng, lambda t: 0.9 if 0.55 < t < 0.95 else 0.0)
    for px, pz in ((131, 118), (186, 118), (131, 452), (186, 452), (96, 116), (56, 452)):
        rivet(col, root, (px, TRAY if px < 114 else TRAY - 14, pz), (90, 0, 0))
    for px, pz, a in ((GATE, gate + 52, 0), (GATE, gate - 57, 0), (GATE, gate - 166, 0), (106, gate, 90), (106, gate - 114, 90), (106, 145, 90), (56, 114, 0)):
        tie_loop(col, root, (px, TRAY, pz), (90, 0, 0) if not a else pose((0, 0, 1), (0, -1, 0)))
    for bx in (-111.84, 43.1, 115.49):                      # standoffs under the nine holes of the board
        for by in (146.15, -11.33, -135.79):
            turn("standoff", [(3.2, 0), (3.2, 6.2)], metal("steel"), 6, 30, col, root, (BOARD[0] + bx, TRAY, BOARD[2] + by), (90, 0, 0))


def shroud(col, root, rng):
    """Cover over the power supply: one folded sheet along the whole case."""
    m = coat(0.022, 0.5)
    line = Path([(TRAY, SHROUD), (-94.5, SHROUD), (-94.5, 23)], (3.0,))
    run = Path([(193, 0), (WALL, 0)])
    y, down, x = lambda q: line.find(q, SHROUD), lambda q: line.find(-94.5, q), lambda q: run.find(q, 0)
    holes = hexes(y(52), x(-30), y(-72), x(-160), 6.4, 2.15, sides=12)
    holes += hexes(down(94), x(176), down(52), x(74), 5.0, 1.6, sides=10)
    holes.append(rect(y(48), x(88), y(24), x(44), 6))
    sheet("shroud", line, run, lambda a, b, c: (c, a, b), m, holes, t=1.0, bevel=0.18, seg=1, col=col, parent=root)
    grommet(col, root, 0, 0, 44, 24, ((66, 36, SHROUD), (0, 0, 0)), rng, r=6)
    for px in (-190, 60, 184):
        rivet(col, root, (px, -94.5, 90), (90, 0, 0))
    bar("supply", (150, 150, 80), plastic(0.012, 0.6), 1, 2, col, root, (WALL + 77, 0, 62))


def rear(col, root, slot_z):
    """The rear wall, set back in the hoop: fan grille, connector opening, expansion slots and their covers."""
    m = coat(0.022, 0.5)
    _, fy, fz = REAR_FAN
    top_slot = slot_z + 20.32 * math.floor((260 - 3.2 - slot_z) / 20.32)
    slots_ = [top_slot - 20.32 * i for i in range(7) if top_slot - 20.32 * i - 15.2 > SHROUD - 1]
    holes = [rect(31.4, 262.5, 75.8, 421, 1.5)] + hexes(fy - 58, fz - 58, fy + 58, fz + 58, 6.6, 3.1, lambda u, v: math.hypot(u - fy, v - fz) < 56)
    holes += [rect(-49, z - 12.1, 66, z - 0.1, 1) for z in slots_] + [rect(-70, 26, 70, 100, 3)]
    holes += [slot(-81, 236 - 8 * i, 26, 3) for i in range(15)]
    plate("rear_wall", "right", WALL, rect(-103.6, 21.6, 105.8, 468.4), m, holes, t=1.0, bevel=0.2, seg=1, col=col, parent=root)
    plate("io_shield", "right", WALL - 1.6, rect(29, 260, 78.2, 423.4, 2), metal("steel"), t=0.4, bevel=0.1, seg=1, col=col, parent=root)
    covers = []
    for z in slots_:
        if -21 < z - slot_z < 1:                            # the bracket of the card fills these two
            continue
        o = plate("slot_cover", "right", WALL + 0.95, rect(-58, z - 6.0 - 9.1, 70, z - 6.0 + 9.1, 1.2), m, [slot(-34 + 9.4 * i, z - 6.0, 3.2, 10) for i in range(11)], t=0.9, bevel=0.2, seg=1, col=col, parent=root)
        covers.append(o)
        thumbscrew(col, root, (WALL + 0.95, -52, z - 6.0), (0, 90, 0), 4.4, 5.5)
    return covers


def fans(col, root):
    """Two 140 mm fans in front, breathing in, one 120 mm at the rear, breathing out."""
    m = coat(0.022, 0.5)
    holes = [disc(FAN_Y, z, 67.5, 72) for z in FAN_Z] + [disc(FAN_Y + a * 62.25, z + b * 62.25, 2.4, 12) for z in FAN_Z for a in (1, -1) for b in (1, -1)]
    plate("fan_plate", "right", 194.8, rect(-103.6, 21.6, 105.8, 468.4), m, holes, t=1.2, bevel=0.2, seg=1, col=col, parent=root)
    rotors = [case_fan("front_fan", 140, col, root, (FANS_X, FAN_Y, z), (0, 90, 0)) for z in reversed(FAN_Z)]
    rotors.append(case_fan("rear_fan", 120, col, root, REAR_FAN, (0, 90, 0)))
    for z in FAN_Z:
        for a in (1, -1):
            for b in (1, -1):
                turn("fan_screw", [(0, 1.0), (1.2, 1.0), (1.4, 1.7), (3.0, 1.5), (3.9, 0.6), (4.0, 0)], black_screw(), 24, 40, col, root, (FANS_X - 14.1, FAN_Y + a * 62.25, z + b * 62.25), (0, -90, 0))
    return rotors


def light_bar(col, root):
    """A slim bar under the roof, behind the frame: its light falls down and inwards, the bar itself stays out of sight."""
    tilt = (28, 0, 0)
    bar("strip_housing", (300, 11, 6), anodized((0.03, 0.031, 0.032), 0.4), 0.8, 2, col, root, (-8, -88, 461.4), tilt)
    return bar("strip", (292, 7.2, 1.4), glow((1.0, 0.90, 0.79), 70.0, "case_strip"), 0.4, 2, col, root, (-8, -86.7, 458.0), tilt)


def feet(col, root):
    for x in (-178, 168):
        for y in (-78, 78):
            turn("foot", [(0, 20), (17.2, 20), (17.2, 18.4), (19.2, 17.8), (19.6, 17.0), (18.6, 5.4), (18.2, 4.6), (0, 4.6)], anodized((0.05, 0.051, 0.053), 0.33), 64, 40, col, root, (x, y, 0))
            turn("foot_pad", [(17.0, 4.7), (17.0, 0.6), (16.4, 0), (0, 0)], rubber(), 48, 40, col, root, (x, y, 0))


def button(col, root):
    """Power button in the brow with a pinhole of white light beside it."""
    at, z = 225.0, 457.6
    face = anodized((0.05, 0.051, 0.053), 0.30)
    turn("button_well", [(5.9, 0.03), (7.1, 0.03), (7.0, -0.2)], plastic(0.004, 0.7), 48, 30, col, root, (at, -88, z), (0, 90, 0))
    turn("button", [(0, 0.25), (3.0, 0.32), (5.1, 0.62), (5.6, 0.45), (5.75, 0)], face, 48, 40, col, root, (at, -88, z), (0, 90, 0))
    return turn("power_light", [(0, 0.12), (0.5, 0.1), (0.75, 0)], glow((1.0, 0.98, 0.94), 30.0, "case_light"), 20, 60, col, root, (at, -74, z), (0, 90, 0))


def bundle(col, parent, line, across, cols, rows, squeeze, rng, combs, wobble=0.4):
    """Sleeved wires that stay in their rows along a line. across is the direction of the columns."""
    m = sleeving()
    line = np.asarray(line, float)
    d = np.gradient(line, axis=0)
    d /= np.linalg.norm(d, axis=1)[:, None]
    wide = across - d * (d @ across)[:, None]
    wide /= np.linalg.norm(wide, axis=1)[:, None]
    deep = np.cross(d, wide)
    s = np.linspace(0, 1, len(line))
    held = np.min([np.abs(s - s[i]) for i in combs] + [s, 1 - s], axis=0) * 6
    held = np.minimum(held, 1) ** 2 * (3 - 2 * np.minimum(held, 1))       # wires only stray between the combs
    pitch = 4.2 * (1 - squeeze * s)
    for i in range(cols):
        for j in range(rows):
            a, c = rng.uniform(-wobble, wobble), rng.uniform(-wobble, wobble)
            rope("wire", line + wide * ((i - (cols - 1) / 2) * pitch + a * held)[:, None] + deep * ((j - (rows - 1) / 2) * pitch + c * held)[:, None], 1.92, m, 10, col, parent)
    for i in combs:
        comb(cols, rows, pitch[i], 1.95, col, parent, line[i] + d[i] * 1.6, pose(wide[i], d[i]))


def lead(name, points, radius, col, parent, mat=None):
    """A thin loose wire through a few points."""
    p = [np.array(q, float) for q in points]
    p = [2 * p[0] - p[1]] + p + [2 * p[-1] - p[-2]]
    out = []
    for a, b, c, d in zip(p, p[1:], p[2:], p[3:]):
        for t in np.linspace(0, 1, 9)[:-1]:
            out.append(0.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t * t + (3 * b - a - 3 * c + d) * t ** 3))
    return rope(name, out + [p[-2]], radius, mat or plastic(0.012, 0.42), 8, col, parent)


def cables(col, root, power, rng):
    """Sleeved power cables, combed; thin leads for the front panel and the fans."""
    p = pivot("cables", col, root)
    out = BOARD[1] - power["atx_up"]
    # 24-pin: out of the grommet, over in one soft arch and down into the right edge of the board
    cx, cz = power["atx"]
    line = bezier((cx, out + 6, cz), (cx - 4, out - 62, cz + 2), (GATE + 10, out - 66, cz - 24), (GATE, 98, cz - 20), 34)
    bundle(col, p, line, np.array((0, 0, 1.0)), 12, 2, 0.06, rng, (6, 25))
    plug(12, 2, col, p, (cx, out + 17, cz), pose((0, 0, 1), (0, -1, 0)))
    # 8-pin: up over the top edge of the board
    ex, ez = power["eps"]
    line = bezier((ex, out + 6, ez), (ex, out - 40, ez - 2), (ex + 14, out - 22, 448), (ex + 12, 98, 443.5), 26)
    bundle(col, p, line, np.array((1.0, 0, 0)), 4, 2, 0.05, rng, (6, 17))
    plug(4, 2, col, p, (ex, out + 17, ez), pose((-1, 0, 0), (0, -1, 0)))
    # front ports: one flat plug and a round cable into the second grommet
    ux, uz = power["usb"]
    bar("usb_plug", (9.6, 13, 33.5), nylon(0.013, 0.42), 0.9, 2, col, p, (ux, BOARD[1] - 13.5, uz))
    bar("usb_grip", (10.4, 4.4, 25), nylon(0.013, 0.42), 0.8, 2, col, p, (ux, BOARD[1] - 18.0, uz))
    lead("usb_cable", [(ux + 2, BOARD[1] - 13, uz - 13), (ux + 3, BOARD[1] - 14, uz - 20), (ux + 14, BOARD[1] - 22, uz - 35), (GATE - 5, BOARD[1] - 22, gate_low(power) + 34), (GATE, TRAY - 2, gate_low(power) + 27), (GATE, TRAY + 18, gate_low(power) + 24)], 2.9, col, p)
    # front panel: switch, light and reset, a pair each, into the pin header at the lower edge
    fx, fz = power["panel"]
    for i in range(7):
        x, z = fx + (i % 4 - (1.5 if i < 4 else 1)) * 2.54, fz + (1.27 if i < 4 else -1.27)
        bar("pin_plug", (2.4, 2.4, 14), nylon(0.014, 0.42), 0.25, 1, col, p, (x, BOARD[1] - 10.5, z), (90, 0, 0))
        q = rng.uniform(-1.5, 1.5)
        lead("lead", [(x, BOARD[1] - 16.5, z), (x + q * 0.4, BOARD[1] - 25 - i % 2 * 2.5, z - 3 + q), (x - 4 + q, BOARD[1] - 23, z - 10), (2 + (i - 3) * 3, TRAY - 8, 114 + q), (2 + (i - 3) * 2.4, TRAY + 12, 113)], 0.72, col, p)
    # fans: one round lead each, along the frame and out through the tray
    for z, dx in zip(FAN_Z, (3, -3)):
        x0, y0 = FANS_X - 10, FAN_Y + 70
        lead("fan_lead", [(x0, y0 - 2, z - 40), (x0 - 1, y0 + 4, z - 52), (x0 - 5, TRAY - 18.5, z - 74 if z < 300 else z - 90), (x0 - 6 + dx, TRAY - 17.5, 170), (152 + dx, TRAY - 20, 134), (152 + dx, TRAY - 12, 125), (152 + dx, TRAY + 8, 124)], 1.5, col, p)
    lead("fan_lead", [(REAR_FAN[0] + 9, 21, 428), (REAR_FAN[0] + 13, 27, 437), (ex - 9, 48, 444), (ex - 6, TRAY - 2, 443), (ex - 6, TRAY + 14, 443)], 1.5, col, p)
    return p


# ------------------------------------------------------------------------------------------- the case

# Where the sockets of the board are, seen from the front (x, z), and how far the wires start above the board.
POWER = {"atx": (33.4, 359.0), "eps": (-158.0, 421.0), "usb": (33.2, 309.0), "panel": (14.0, 127.8), "atx_up": 26.0}


def build(col, parent=None, slot_z=241.7, power=POWER):
    """slot_z: height of the first x16 slot of the board, so the expansion slots line up with it."""
    rng = random.Random(7)
    root = pivot("case", col, parent)
    body(col, root)
    wood = slats(col, root)
    frame(col, root)
    pane_ = glass_side(col, root)
    tray(col, root, rng, power)
    shroud(col, root, rng)
    covers = rear(col, root, slot_z)
    rotors = fans(col, root)
    strip = light_bar(col, root)
    feet(col, root)
    light = button(col, root)
    wires = cables(col, root, power, rng)
    anchor = pivot("board_anchor", col, root, [v * MM for v in BOARD], (90, 0, 0))
    return {"root": root, "glass": pane_, "rotors": rotors, "board_anchor": anchor, "strip": strip, "light": light,
            "cables": wires, "slats": wood, "slot_covers": covers}


# ------------------------------------------------------------------------------------------ look-dev

def stand_in(col, anchor, power=POWER):
    """A plain dark block-out of a motherboard, only for judging the case."""
    mask, dark, fins = plastic(0.014, 0.4), plastic(0.02, 0.5), anodized((0.06, 0.061, 0.063), 0.4)
    bar("board", (244, 305, 1.6), mask, 0.2, 1, col, anchor, (0, 0, -0.8))
    bar("socket24", (10.5, 52.5, 11), dark, 0.3, 1, col, anchor, (power["atx"][0] - BOARD[0], power["atx"][1] - BOARD[2], 5.5))
    bar("socket8", (18.5, 10.5, 11), dark, 0.3, 1, col, anchor, (power["eps"][0] - BOARD[0], power["eps"][1] - BOARD[2], 5.5))
    bar("rear_io", (38, 150, 34), dark, 1.5, 2, col, anchor, (-101, 66, 17))
    bar("slot", (89, 7.5, 11), dark, 0.4, 1, col, anchor, (-28, -30, 5.5))
    bar("chipset", (62, 62, 9), fins, 1.2, 2, col, anchor, (62, -86, 4.5))
    for i in range(4):
        bar("memory", (7, 133, 34), dark, 0.4, 1, col, anchor, (42 + 9.5 * i, 62, 19))
    for i in range(38):
        bar("fin", (118, 44, 0.4), fins, 0, 1, col, anchor, (-38, 62, 40 + 2.9 * i))
    bar("base", (52, 46, 24), dark, 2, 2, col, anchor, (-38, 62, 14))


def desk():
    """A dark table top and a wall, so the case stands somewhere."""
    def top(n, l, b, m):
        k = Net(n, l)
        p = k.vec("MULTIPLY", k.coords(), (0.5, 9, 9))
        f = k.noise(p, 5, 0.6)
        l.new(k.blend(k.step(f, 0.3, 0.7), (0.016, 0.011, 0.008), (0.045, 0.030, 0.021)), b.inputs["Base Color"])
        k.feed(b.inputs["Roughness"], k.step(f, 0.3, 0.7, 0.34, 0.48))
    put(kit.box("desk", (40, 26, 0.3), material("test_desk", top), (0, 4, -0.15), bevel=0))
    put(kit.box("wall", (60, 0.2, 30), material("test_wall", lambda n, l, b, m: setp(b, base=(0.16, 0.16, 0.155), rough=0.9)), (0, 13, 10), bevel=0))


VIEWS = {   # camera, target, lens: the film's own angles in the frame of the PC, then close-ups
    "hero": ((8.7, -15.2, 4.5), (0.0, 0.0, 2.28), 66),
    "front": ((-1.4, -10.2, 3.3), (0.0, 0.0, 2.32), 40),
    "apart": ((9.6, -13.0, 5.6), (-0.4, -0.9, 2.2), 46),
    "slats": ((5.4, -4.6, 4.9), (1.95, -0.62, 4.05), 85),
    "wires": ((-0.2, -5.4, 3.6), (0.75, 0.6, 3.0), 70),
    "inside": ((1.0, -6.6, 3.4), (-0.2, 0.4, 2.3), 34),
    "corner": ((-4.4, -5.6, 5.6), (-1.95, -0.9, 4.35), 90),
    "foot": ((4.6, -5.4, 1.3), (1.75, -0.8, 0.45), 85),
    "fan": ((0.6, -4.2, 3.9), (-1.5, 0.1, 3.75), 60),
    "shroud": ((0.2, -5.0, 2.2), (1.0, -0.6, 0.95), 60),
    "nick": ((3.6, -3.2, 1.0), (2.06, -1.1, 0.27), 200),
}


def look(night=True):
    """Night: weak cool light from the window side, a warm lamp, and the light bar. Day: a low sun and a bright room."""
    if not night:
        world((0.34, 0.37, 0.42), 0.55)
        area("sun", (-9, -12, 9), (0, 0, 2.2), 1.2, 5200, (1.0, 0.82, 0.62))
        area("sky", (-12, -10, 7), (0, 0, 2.2), 8, 1500, (0.80, 0.90, 1.0))
        return
    world((0.010, 0.011, 0.013))
    area("window", (-11, -13, 9), (0, 0, 2.2), 7, 1500, (0.72, 0.85, 1.0))
    area("lamp", (8, -9, 8), (1.5, 0, 2.2), 1.6, 420, (1.0, 0.72, 0.44))
    area("back", (5, 9, 9), (0, 0, 3), 5, 420, (0.80, 0.88, 1.0))


if __name__ == "__main__":
    env = os.environ.get
    reset()
    parts = build(collection("case"))
    stats()
    stand_in(collection("test"), parts["board_anchor"])
    desk()
    look(env("DAY") is None)
    bpy.context.scene.view_settings.exposure = float(env("STOPS", "0"))
    size = tuple(int(v) for v in env("SIZE", "1280x720").split("x"))
    home = parts["glass"].location.copy()
    for view in env("VIEWS", "hero").split(","):
        name, _, state = view.partition(":")
        parts["glass"].location = home + Vector({"apart": (-2.0, -2.4, 0), "off": (0, -0.42, 60)}.get(state, (0, 0, 0)))
        at, to, lens = VIEWS[name]
        camera(at, to, lens)
        shoot(f"{OUT}/{env('TAG', 'test')}_{name}{'_' + state if state else ''}.png", size, int(env("SPP", "48")))
