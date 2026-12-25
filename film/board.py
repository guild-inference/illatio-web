"""The motherboard: board, tower cooler, four sticks of memory, and a solid-state drive under its heat spreader.

Local frame: the board lies in XY with its component side at z = 0 and its parts on +Z; rear connectors on -X, top edge +Y.
Inside this file every shape is written in millimetres, measured from the centre of the board, and turned into the film's
units once, when a mesh is made.
"""
import hashlib
import os
import struct
import sys
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from kit import *  # noqa: E402,F403
from kit import _bump, _coords, _noise, _range  # noqa: E402

OUT = os.path.join(WORK, "board")
SIDE, TOP, UNDER, EDGE = range(4)                           # what a face is, so one shape can carry several materials


# --------------------------------------------------------------------------------------------------- shapes

def corner_normals(v, loop, size, weight, limit):
    """Shading normals: around each corner the broad faces decide and the bevels follow. Flat stays flat, and a bevel of
    one cut turns the light like a round edge."""
    start = np.concatenate(([0], np.cumsum(size)[:-1]))
    face = np.repeat(np.arange(len(size)), size)
    after = np.arange(len(loop)) + 1
    after[start + size - 1] = start
    area = np.add.reduceat(np.cross(v[loop], v[loop[after]]), start, axis=0)
    length = np.linalg.norm(area, axis=1)
    unit = area / np.maximum(length, 1e-12)[:, None]
    order = np.argsort(loop, kind="stable")
    count = np.bincount(loop, minlength=len(v))
    first = np.concatenate(([0], np.cumsum(count)[:-1]))
    table = np.full((len(v), count.max()), -1)
    table[loop[order], np.arange(len(loop)) - first[loop[order]]] = face[order]
    around = table[loop]
    near = np.einsum("ik,ijk->ij", unit[face], unit[around]) > math.cos(math.radians(limit))
    w = np.where((around >= 0) & near, (length ** 2 * weight)[around], 0)
    n = np.einsum("ij,ijk->ik", w, unit[around])
    q = np.linalg.norm(n, axis=1)
    return np.where(q[:, None] > 1e-20, n / np.maximum(q, 1e-20)[:, None], unit[face])


def rotation(turn):
    return np.array(Euler([math.radians(a) for a in turn]).to_matrix())


class Shape:
    """Vertices and faces in millimetres, a tag per face, and shading normals."""

    def __init__(self, verts, faces, tags=None, soft=None, limit=62.0):
        self.v = np.asarray(verts, np.float64).reshape(-1, 3)
        self.size = np.array([len(f) for f in faces], np.int64)
        self.loop = np.array([i for f in faces for i in f], np.int64)
        self.tag = np.zeros(len(faces), np.int64) if tags is None else np.array(tags, np.int64)
        weight = np.ones(len(faces)) if soft is None else np.where(np.asarray(soft, bool), 1e-7, 1.0)
        self.n = corner_normals(self.v, self.loop, self.size, weight, limit)

    def moved(self, at=(0, 0, 0), turn=(0, 0, 0)):
        s, r = object.__new__(Shape), rotation(turn)
        s.v, s.n = self.v @ r.T + np.array(at, float), self.n @ r.T
        s.size, s.loop, s.tag = self.size, self.loop, self.tag
        return s

    def tagged(self, tag):
        s = self.moved()
        s.tag = np.full_like(self.tag, tag)
        return s


def join(*shapes):
    s, base = object.__new__(Shape), 0
    loops = []
    for part in shapes:
        loops.append(part.loop + base)
        base += len(part.v)
    s.v, s.n = np.concatenate([p.v for p in shapes]), np.concatenate([p.n for p in shapes])
    s.size, s.tag, s.loop = np.concatenate([p.size for p in shapes]), np.concatenate([p.tag for p in shapes]), np.concatenate(loops)
    return s


def block(w, d, h, c=0.15, at=(0, 0, 0)):
    """A box standing on at, with every edge cut by c."""
    a, b, e = w / 2, d / 2, h / 2
    c = min(c, 0.45 * min(w, d, h))
    verts, faces, tags, soft, at_corner = [], [], [], [], {}
    signs = [(x, y, z) for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)]
    for x, y, z in signs:
        at_corner[x, y, z] = len(verts)
        verts += [(x * a, y * (b - c), z * (e - c)), (x * (a - c), y * b, z * (e - c)), (x * (a - c), y * (b - c), z * e)]
    ring = [(-1, -1), (1, -1), (1, 1), (-1, 1)]
    for axis in range(3):
        for s in (-1, 1):
            quad = []
            for p, q in ring:
                key = [p, q]
                key.insert(axis, s)
                quad.append(at_corner[tuple(key)] + axis)
            faces.append(quad)
            tags.append((UNDER if s < 0 else TOP) if axis == 2 else SIDE)
            soft.append(False)
        p, q = [i for i in range(3) if i != axis]
        for sp, sq in ring:
            ends = []
            for s in (-1, 1):
                key = [0, 0, 0]
                key[axis], key[p], key[q] = s, sp, sq
                ends.append(at_corner[tuple(key)])
            faces.append([ends[0] + p, ends[1] + p, ends[1] + q, ends[0] + q])
            tags.append(EDGE if q == 2 and sq > 0 else SIDE)
            soft.append(True)
    for key in signs:
        i = at_corner[key]
        faces.append([i, i + 1, i + 2])
        tags.append(EDGE if key[2] > 0 else SIDE)
        soft.append(True)
    v = np.array(verts)
    for f in faces:                                         # a box is convex, so outward is away from its middle
        if np.dot(np.cross(v[f[1]] - v[f[0]], v[f[2]] - v[f[0]]), v[f].mean(0)) < 0:
            f.reverse()
    return Shape(v + np.array(at, float) + (0, 0, e), faces, tags, soft)


def _winding(loop, sign):
    loop = [(float(x), float(y)) for x, y in loop]
    area = sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(loop, loop[1:] + loop[:1]))
    return loop if area * sign > 0 else loop[::-1]


def inset(loop, d):
    """The outline moved to its left by d, mitred."""
    out, n = [], len(loop)
    for i in range(n):
        (x0, y0), (x1, y1), (x2, y2) = loop[i - 1], loop[i], loop[(i + 1) % n]
        a, b = math.hypot(x1 - x0, y1 - y0) or 1, math.hypot(x2 - x1, y2 - y1) or 1
        ax, ay, bx, by = -(y1 - y0) / a, (x1 - x0) / a, -(y2 - y1) / b, (x2 - x1) / b
        k = d / max(0.25, 1 + ax * bx + ay * by)
        out.append((x1 + (ax + bx) * k, y1 + (ay + by) * k))
    return out


def plate(outline, h, c=0.2, holes=(), at=(0, 0, 0), under=0.0, crown=()):
    """An outline [(x, y), ...] raised by h from at, its top edge cut by c and its lower edge by under. holes go through.
    crown gives the outer edge its own steps instead of c, as (distance in, height)."""
    from mathutils.geometry import tessellate_polygon
    loops = [_winding(outline, 1)] + [_winding(q, -1) for q in holes]
    foot = [(under, 0.0)] if under else []
    rim = foot + [(0.0, under), (0.0, h - c)] + ([(c, h)] if c else [])
    steps = [foot + [(0.0, under), *crown] if crown else rim] + [rim] * len(holes)
    verts, faces, tags, soft, first = [], [], [], [], []
    for lp, levels in zip(loops, steps):
        first.append(len(verts))
        for d, z in levels:
            verts += [(x, y, z) for x, y in (inset(lp, d) if d else lp)]
        n = len(lp)
        for k in range(len(levels) - 1):
            a, b = first[-1] + k * n, first[-1] + (k + 1) * n
            slanted = levels[k][0] != levels[k + 1][0]
            for i in range(n):
                j = (i + 1) % n
                faces.append([a + i, a + j, b + j, b + i])
                tags.append(EDGE if slanted and k else SIDE)
                soft.append(slanted and not crown)
    for up in (True, False):
        ends = [[o + ((len(levels) - 1) if up else 0) * len(lp) + i for i in range(len(lp))] for o, lp, levels in zip(first, loops, steps)]
        if len(loops) == 1:
            faces.append(ends[0] if up else ends[0][::-1])
            tags.append(TOP if up else UNDER)
            soft.append(False)
            continue
        flat = [i for ring in ends for i in ring]
        for tri in tessellate_polygon([[Vector((verts[i][0], verts[i][1], 0)) for i in ring] for ring in ends]):
            p, q, r = (verts[flat[t]] for t in tri)
            area = (q[0] - p[0]) * (r[1] - p[1]) - (r[0] - p[0]) * (q[1] - p[1])
            if abs(area) < 1e-9:
                continue
            f = [flat[t] for t in tri]
            faces.append(f if (area > 0) == up else f[::-1])
            tags.append(TOP if up else UNDER)
            soft.append(False)
    return Shape(np.array(verts) + np.array(at, float), faces, tags, soft)


def slab(outline, thick, c=0.15, x=0.0):
    """An outline [(y, z), ...] standing upright: extruded along X, centred on x."""
    return plate(outline, thick, c, at=(0, 0, x - thick / 2), under=c).moved(turn=(90, 0, 90))


def strip(path, width):
    """A thin springy strip along a path in the XZ plane, width measured along Y."""
    verts = [(x, s * width / 2, z) for x, z in path for s in (-1, 1)]
    return Shape(verts, [[2 * i, 2 * i + 1, 2 * i + 3, 2 * i + 2] for i in range(len(path) - 1)])


def turned(profile, steps=32, at=(0, 0, 0), phase=0.0):
    """Spins [(radius, z), ...] about Z. List it from the bottom up, along the outside."""
    verts, faces, rings = [], [], []
    a = 2 * math.pi * (np.arange(steps) + phase) / steps
    for r, z in profile:
        rings.append((len(verts), 1 if r < 1e-6 else steps))
        verts += [(0, 0, z)] if r < 1e-6 else list(zip(r * np.cos(a), r * np.sin(a), np.full(steps, z)))
    flat_cap = lambda i, j: abs(profile[i][1] - profile[j][1]) < 1e-6
    for k in range(len(profile) - 1):
        (p, np_), (q, nq) = rings[k], rings[k + 1]
        if np_ == 1 and flat_cap(k, k + 1):
            faces.append([q + i for i in reversed(range(steps))])
        elif nq == 1 and flat_cap(k, k + 1):
            faces.append([p + i for i in range(steps)])
        else:
            for i in range(steps):
                j = (i + 1) % steps
                faces.append(list(dict.fromkeys([p + i % np_, p + j % np_, q + j % nq, q + i % nq])))
    return Shape(np.array(verts) + np.array(at, float), faces)


def bend(points, r, steps=6):
    """A polyline with its corners rounded to radius r."""
    p = [np.array(q, float) for q in points]
    out = [p[0]]
    for a, b, c in zip(p, p[1:], p[2:]):
        u, w = (a - b) / np.linalg.norm(a - b), (c - b) / np.linalg.norm(c - b)
        half = math.acos(max(-1, min(1, float(u @ w)))) / 2
        if half > math.radians(89.5):
            out.append(b)
            continue
        cut = min(r / math.tan(half), 0.499 * np.linalg.norm(a - b), 0.499 * np.linalg.norm(c - b))
        rr = cut * math.tan(half)
        mid = b + (u + w) / np.linalg.norm(u + w) * rr / math.sin(half)
        s, e = b + u * cut - mid, b + w * cut - mid
        total = math.pi - 2 * half
        for i in range(steps + 1):
            t = total * i / steps
            out.append(mid + (s * math.sin(total - t) + e * math.sin(t)) / math.sin(total))
    return out + [p[-1]]


def sweep(path, section, up=(0, 0, 1), caps=True):
    """Pulls a flat outline [(a, b), ...] along a path; b points towards up where the path starts."""
    p = np.array(path, float)
    t = np.gradient(p, axis=0)
    t[0], t[-1] = p[1] - p[0], p[-1] - p[-2]
    t /= np.linalg.norm(t, axis=1)[:, None]
    u = np.array(up, float) - t[0] * float(np.dot(up, t[0]))
    if np.linalg.norm(u) < 1e-6:
        u = np.cross(t[0], (0.0, 1.0, 0.0) if abs(t[0][1]) < 0.9 else (1.0, 0.0, 0.0))
    u /= np.linalg.norm(u)
    verts, faces, n = [], [], len(section)
    for i in range(len(p)):
        if i:
            axis = np.cross(t[i - 1], t[i])
            s = np.linalg.norm(axis)
            if s > 1e-9:
                axis, angle = axis / s, math.atan2(s, float(t[i - 1] @ t[i]))
                u = u * math.cos(angle) + np.cross(axis, u) * math.sin(angle) + axis * float(axis @ u) * (1 - math.cos(angle))
        side = np.cross(u, t[i])
        verts += [p[i] + side * a + u * b for a, b in section]
    for i in range(len(p) - 1):
        for j in range(n):
            k = (j + 1) % n
            faces.append([i * n + j, i * n + k, (i + 1) * n + k, (i + 1) * n + j])
    if caps:
        faces += [list(range(n))[::-1], [(len(p) - 1) * n + j for j in range(n)]]
    return Shape(verts, faces)


def rod(points, r, steps=12, round_=0.0, caps=True):
    path = bend(points, round_) if round_ else points
    return sweep(path, circle(r, steps), caps=caps, up=(0.13, 0.31, 0.94))


def softened(outline, r, steps=3):
    """The outline with its corners rounded to radius r, for plate()."""
    p = [(x, y, 0) for x, y in _winding(outline, 1)]
    mid = tuple((a + b) / 2 for a, b in zip(p[-1], p[0]))
    return [(q[0], q[1]) for q in bend([mid, *p, mid], r, steps)][1:]


# ------------------------------------------------------------------------------------------------ lettering
# Board makers letter their silkscreens with a single stroke, so this is a stroke alphabet. Each point is two hexadecimal
# digits, x then y, on a grid 8 wide and 12 (c) tall; / lifts the pen.
GLYPHS = {
    "A": "00 4c 80/14 74", "B": "00 0c 6c 7b 78 66 06/66 85 82 60 00", "C": "8a 6c 2c 0a 02 20 60 82", "D": "00 0c 5c 89 83 50 00",
    "E": "8c 0c 00 80/06 66", "F": "8c 0c 00/06 66", "G": "8a 6c 2c 0a 02 20 60 82 86 56", "H": "00 0c/80 8c/06 86", "I": "40 4c",
    "J": "7c 72 50 20 02", "K": "00 0c/8c 05/37 80", "L": "0c 00 70", "M": "00 0c 45 8c 80", "N": "00 0c 80 8c",
    "O": "20 02 0a 2c 6c 8a 82 60 20", "P": "00 0c 6c 8a 87 65 05", "Q": "20 02 0a 2c 6c 8a 82 60 20/53 80",
    "R": "00 0c 6c 8a 87 65 05/45 80", "S": "8a 6c 2c 0a 08 26 66 84 82 60 20 02", "T": "0c 8c/4c 40", "U": "0c 02 20 60 82 8c",
    "V": "0c 40 8c", "W": "0c 20 48 60 8c", "X": "00 8c/0c 80", "Y": "0c 46 8c/46 40", "Z": "0c 8c 00 80",
    "0": "20 02 0a 2c 6c 8a 82 60 20", "1": "2a 4c 40", "2": "0a 2c 6c 8a 88 00 80", "3": "0c 8c 47 67 85 82 60 20 02",
    "4": "60 6c 04 84", "5": "8c 1c 06 27 67 85 82 60 20 02", "6": "7b 6c 2c 09 02 20 60 82 85 67 27 05", "7": "0c 8c 30",
    "8": "26 08 0a 2c 6c 8a 88 66 26 04 02 20 60 82 84 66", "9": "11 20 60 83 8a 6c 2c 0a 07 25 65 87",
    "-": "16 76", "_": "00 80", "+": "42 4a/06 86", ".": "40 41", "/": "00 8c", ":": "43 44/48 49",
}
STROKES = {ch: [[(int(p[0], 16) / 2, int(p[1], 16) / 2) for p in run.split()] for run in spec.split("/")] for ch, spec in GLYPHS.items()}


def written(text, size, at=(0, 0), turn=0.0, align=0.0):
    """Strokes [(x, y), ...] of a line of lettering, size mm tall, centred on at (align -1 starts there, 1 ends there)."""
    k = size / 6
    widths = [3.4 if ch in "I.1:" else 3.2 if ch == " " else 5.5 for ch in text]
    x = -(sum(widths) - 1.5) * (align + 1) / 2
    ca, sa = math.cos(math.radians(turn)), math.sin(math.radians(turn))
    out = []
    for ch, w in zip(text, widths):
        shift = -1.0 if ch in "I.1:" else 0.0
        for run in STROKES.get(ch, []):
            pts = [((x + px + shift) * k, (py - 3) * k) for px, py in run]
            out.append([(at[0] + px * ca - py * sa, at[1] + px * sa + py * ca) for px, py in pts])
        x += w
    return out


def lettering(text, size, weight=None, z=0.0, align=0.0, at=(0, 0), turn=0.0):
    """The same lettering as flat ribbons, for laser marks on parts."""
    half = (weight or size * 0.13) / 2
    verts, faces = [], []
    for run in written(text, size, at, turn, align):
        for (x0, y0), (x1, y1) in zip(run, run[1:]):
            q = math.hypot(x1 - x0, y1 - y0) or 1
            ux, uy = (x1 - x0) / q * half, (y1 - y0) / q * half
            i = len(verts)
            verts += [(x0 - ux + uy, y0 - uy - ux, z), (x1 + ux + uy, y1 + uy - ux, z), (x1 + ux - uy, y1 + uy + ux, z), (x0 - ux - uy, y0 - uy + ux, z)]
            faces.append([i, i + 1, i + 2, i + 3])
    return Shape(verts, faces)


# ---------------------------------------------------------------------------------------------------- batch

class Batch:
    """Gathers thousands of small parts into one mesh. Each part keeps a random number, 'part', that materials use to
    make no two of them quite the same."""

    def __init__(self, seed=1):
        self.v, self.n, self.loop, self.size, self.slot, self.part = [], [], [], [], [], []
        self.mats, self.count, self.rng = [], 0, np.random.default_rng(seed)

    def _slot(self, mat):
        if mat not in self.mats:
            self.mats.append(mat)
        return self.mats.index(mat)

    def add(self, shape, mat, places=((0.0, 0.0, 0.0),)):
        """mat is a material, or {tag: material} with None for the rest. places are (x, y, z) or (x, y, z, turn about Z)."""
        p = np.atleast_2d(np.asarray(places, np.float64))
        n, m = len(p), len(shape.v)
        yaw = np.radians(p[:, 3]) if p.shape[1] > 3 else np.zeros(n)
        c, s = np.cos(yaw)[:, None], np.sin(yaw)[:, None]
        spin = lambda a: np.stack([a[None, :, 0] * c - a[None, :, 1] * s, a[None, :, 0] * s + a[None, :, 1] * c, np.broadcast_to(a[None, :, 2], (n, len(a)))], -1)
        self.v.append((spin(shape.v) + p[:, None, :3]).reshape(-1, 3))
        self.n.append(spin(shape.n).reshape(-1, 3))
        self.loop.append((shape.loop[None] + (np.arange(n) * m)[:, None]).ravel() + self.count)
        self.size.append(np.tile(shape.size, n))
        if isinstance(mat, dict):
            slots = np.array([self._slot(mat.get(t, mat.get(None))) for t in shape.tag])
        else:
            slots = np.full(len(shape.size), self._slot(mat))
        self.slot.append(np.tile(slots, n))
        self.part.append(np.repeat(self.rng.random(n), len(shape.size)))
        self.count += n * m
        return self

    def mesh(self, name):
        me = bpy.data.meshes.new(name)
        v, loop, size = np.concatenate(self.v) * MM, np.concatenate(self.loop), np.concatenate(self.size)
        me.vertices.add(len(v))
        me.loops.add(len(loop))
        me.polygons.add(len(size))
        me.vertices.foreach_set("co", v.astype(np.float32).ravel())
        me.loops.foreach_set("vertex_index", loop.astype(np.int32))
        me.polygons.foreach_set("loop_start", np.concatenate(([0], np.cumsum(size)[:-1])).astype(np.int32))
        me.polygons.foreach_set("material_index", np.concatenate(self.slot).astype(np.int32))
        for m in self.mats:
            me.materials.append(m)
        me.attributes.new("part", "FLOAT", "FACE").data.foreach_set("value", np.concatenate(self.part).astype(np.float32))
        me.update(calc_edges=True)
        me.attributes.new("custom_normal", "FLOAT_VECTOR", "CORNER").data.foreach_set("vector", np.concatenate(self.n).astype(np.float32).ravel())
        me.update()
        return me

    def emit(self, name, col, parent=None, loc=None, rot=None):
        return put(bpy.data.objects.new(name, self.mesh(name)), col, parent, loc, rot)


# ------------------------------------------------------------------------------------------- printed artwork

class Art:
    """The artwork of one circuit board, drawn in millimetres from its centre and kept as a picture with three layers:
    copper under the solder mask (red), bare metal (green), white print (blue). Drawing is recorded first; the picture is
    only made when a drawing with exactly these strokes is not on disk yet."""
    COPPER, METAL, INK = range(3)

    def __init__(self, name, w, h, scale):
        self.name, self.w, self.h, self.scale, self.ops = name, w, h, scale, []

    def line(self, layer, pts, width, value=1.0):
        self.ops.append(("line", layer, [(round(float(x), 3), round(float(y), 3)) for x, y in pts], width, value))

    def rect(self, layer, x, y, w, h, value=1.0):
        self.ops.append(("rect", layer, round(float(x), 3), round(float(y), 3), round(float(w), 3), round(float(h), 3), value))

    def disc(self, layer, x, y, r, value=1.0):
        self.line(layer, [(x, y), (x, y)], 2 * r, value)

    def area(self, layer, pts, value):
        self.ops.append(("area", layer, [(round(float(x), 3), round(float(y), 3)) for x, y in pts], value))

    def word(self, text, x, y, size=1.3, turn=0.0, align=0.0, weight=None):
        for run in written(text, size, (x, y), turn, align):
            self.line(self.INK, run, weight or max(0.11, size * 0.13))

    def frame(self, x, y, w, h, width=0.15, gaps=0.0):
        """A printed outline around a part; gaps leaves only its corners."""
        a, b = w / 2, h / 2
        if not gaps:
            self.line(self.INK, [(x - a, y - b), (x + a, y - b), (x + a, y + b), (x - a, y + b), (x - a, y - b)], width)
            return
        for sx in (-1, 1):
            for sy in (-1, 1):
                self.line(self.INK, [(x + sx * (a - gaps), y + sy * b), (x + sx * a, y + sy * b), (x + sx * a, y + sy * (b - gaps))], width)

    def tracks(self, runs, width=0.13, gap=0.13):
        """Traces that belong together: first the clearance around all of them, then the copper."""
        for r in runs:
            self.line(self.COPPER, r, width + 2 * gap, 0.0)
        for r in runs:
            self.line(self.COPPER, r, width, 1.0)

    def via(self, x, y, r=0.26, clear=True):
        if clear:
            self.disc(self.COPPER, x, y, r + 0.13, 0.0)
        self.disc(self.COPPER, x, y, r, 1.0)
        self.disc(self.COPPER, x, y, r * 0.45, 0.35)

    def stitch(self, x, y, nx, ny, dx=1.0, dy=1.0):
        for i in range(nx):
            for j in range(ny):
                self.disc(self.COPPER, x + (i - (nx - 1) / 2) * dx, y + (j - (ny - 1) / 2) * dy, 0.17, 0.3)

    def wander(self, seed, tries, box, lanes=(1, 1, 2, 2, 4, 8), reach=(3, 24)):
        """Fills what is left of box with short buses that turn at 45 degrees and never cross anything."""
        self.ops.append(("wander", seed, tries, box, lanes, reach))

    # -- making the picture
    def picture(self):
        key = hashlib.md5(repr((3, self.w, self.h, self.scale, self.ops)).encode()).hexdigest()[:10]
        path = os.path.join(OUT, "textures", f"{self.name}_{key}.png")
        if not os.path.exists(path):
            W, H = int(round(self.w * self.scale)), int(round(self.h * self.scale))
            layers = [np.ones((H, W), np.float32), np.zeros((H, W), np.float32), np.zeros((H, W), np.float32)]
            for op in self.ops:
                getattr(self, "_" + op[0])(layers, *op[1:])
            os.makedirs(os.path.dirname(path), exist_ok=True)
            save_png(path, np.dstack([(np.clip(a, 0, 1) * 255 + 0.5).astype(np.uint8) for a in layers])[::-1])
        return path

    def _window(self, x0, y0, x1, y1, layer):
        k, H, W = self.scale, *layer.shape
        a, b = max(0, int((x0 + self.w / 2) * k) - 1), max(0, int((y0 + self.h / 2) * k) - 1)
        c, d = min(W, int((x1 + self.w / 2) * k) + 2), min(H, int((y1 + self.h / 2) * k) + 2)
        if c <= a or d <= b:
            return None
        x = (np.arange(a, c) + 0.5) / k - self.w / 2
        y = (np.arange(b, d) + 0.5) / k - self.h / 2
        return layer[b:d, a:c], x[None, :], y[:, None]

    def _line(self, layers, layer, pts, width, value):
        half, k = width / 2, self.scale
        for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
            slanted = min(abs(x1 - x0), abs(y1 - y0)) > 4
            n = int(max(abs(x1 - x0), abs(y1 - y0)) // 4) + 1 if slanted else 1
            for i in range(n):
                ax, ay, bx, by = (x0 + (x1 - x0) * i / n, y0 + (y1 - y0) * i / n, x0 + (x1 - x0) * (i + 1) / n, y0 + (y1 - y0) * (i + 1) / n)
                win = self._window(min(ax, bx) - half, min(ay, by) - half, max(ax, bx) + half, max(ay, by) + half, layers[layer])
                if win is None:
                    continue
                w, x, y = win
                dx, dy = bx - ax, by - ay
                q = dx * dx + dy * dy
                t = np.clip(((x - ax) * dx + (y - ay) * dy) / q, 0, 1) if q else 0.0
                cover = np.clip((half - np.hypot(x - ax - t * dx, y - ay - t * dy)) * k + 0.5, 0, 1)
                w += (value - w) * cover

    def _rect(self, layers, layer, cx, cy, wd, ht, value):
        win = self._window(cx - wd / 2, cy - ht / 2, cx + wd / 2, cy + ht / 2, layers[layer])
        if win is not None:
            w, x, y = win
            cover = np.clip((wd / 2 - np.abs(x - cx)) * self.scale + 0.5, 0, 1) * np.clip((ht / 2 - np.abs(y - cy)) * self.scale + 0.5, 0, 1)
            w += (value - w) * cover

    def _area(self, layers, layer, pts, value):
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        win = self._window(min(xs), min(ys), max(xs), max(ys), layers[layer])
        if win is None:
            return
        w, x, y = win
        inside = np.zeros(w.shape, bool)
        for (x0, y0), (x1, y1) in zip(pts, pts[1:] + pts[:1]):
            if y0 != y1:
                inside ^= ((y0 > y) != (y1 > y)) & (x < (x1 - x0) * (y - y0) / (y1 - y0) + x0)
        w[inside] = value

    def _wander(self, layers, seed, tries, box, lanes, reach):
        rnd, cell = random.Random(seed), 6
        cu = layers[0]
        H, W = cu.shape[0] // cell, cu.shape[1] // cell
        busy = (cu[:H * cell, :W * cell].reshape(H, cell, W, cell).min((1, 3)) < 0.98) | (layers[1][:H * cell, :W * cell].reshape(H, cell, W, cell).max((1, 3)) > 0.02)
        k = self.scale / cell
        way = [(1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1), (0, -1), (1, -1)]
        for _ in range(tries):
            n, pitch, width = rnd.choice(lanes), rnd.choice((0.30, 0.34, 0.4)), rnd.choice((0.12, 0.14, 0.18))
            x, y, d = rnd.uniform(box[0], box[2]), rnd.uniform(box[1], box[3]), rnd.randrange(0, 8, 2)
            pts = [(x, y)]
            for leg in range(rnd.randrange(2, 5)):
                far = rnd.uniform(*reach) if leg % 2 == 0 else rnd.uniform(1.2, 5)
                x, y = x + way[d][0] * far, y + way[d][1] * far
                pts.append((x, y))
                d = (d + rnd.choice((-1, 1))) % 8
            half = (n - 1) * pitch / 2
            if any(not (box[0] + half + 1 < px < box[2] - half - 1 and box[1] + half + 1 < py < box[3] - half - 1) for px, py in pts):
                continue
            cells = []
            for side in np.arange(-half - 0.35, half + 0.36, 0.2):
                q = parallel(pts, side)
                for (x0, y0), (x1, y1) in zip(q, q[1:]):
                    m = int(math.hypot(x1 - x0, y1 - y0) / 0.2) + 2
                    cells.append(np.stack([(np.linspace(y0, y1, m) + self.h / 2) * k, (np.linspace(x0, x1, m) + self.w / 2) * k]).astype(int))
            iy, ix = np.concatenate(cells, 1)
            iy, ix = np.clip(iy, 0, H - 1), np.clip(ix, 0, W - 1)
            if busy[iy, ix].any():
                continue
            busy[iy, ix] = True
            runs = [parallel(pts, (i - (n - 1) / 2) * pitch) for i in range(n)]
            for run in runs:
                self._line(layers, 0, run, width + 0.26, 0.0)
            for i, run in enumerate(runs):
                self._line(layers, 0, run, width, 1.0)
                for e, (ex, ey) in enumerate((run[0], run[-1])):
                    for r, v in ((0.36, 0.0), (0.24, 1.0), (0.11, 0.35)):
                        self._line(layers, 0, [(ex, ey), (ex, ey)], 2 * r, v)


def parallel(pts, d):
    """The polyline moved sideways by d, mitred at its corners."""
    normals = []
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        q = math.hypot(x1 - x0, y1 - y0) or 1
        normals.append((-(y1 - y0) / q, (x1 - x0) / q))
    out = []
    for i, (x, y) in enumerate(pts):
        a, b = normals[max(0, i - 1)], normals[min(i, len(normals) - 1)]
        k = d / (1 + a[0] * b[0] + a[1] * b[1])
        out.append((x + (a[0] + b[0]) * k, y + (a[1] + b[1]) * k))
    return out


def save_png(path, rgb):
    h, w = rgb.shape[:2]
    raw = np.zeros((h, w * 3 + 1), np.uint8)
    raw[:, 1:] = rgb.reshape(h, -1)
    chunk = lambda kind, data: struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    with open(path + ".part", "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw.tobytes(), 4)) + chunk(b"IEND", b""))
    os.replace(path + ".part", path)


# ------------------------------------------------------------------------------------------------ materials

def _wire(l, value, socket, colour=False):
    if hasattr(value, "is_linked"):
        l.new(value, socket)
    else:
        socket.default_value = (*value, 1) if colour else value


def _mix(n, l, fac, a, b):
    """Blends two numbers or two colours; each may be a value or a socket."""
    colour = any(isinstance(v, (tuple, list)) or getattr(v, "type", "") == "RGBA" for v in (a, b))
    m = n.new("ShaderNodeMix")
    m.data_type = "RGBA" if colour else "FLOAT"
    i = 6 if colour else 2
    _wire(l, fac, m.inputs[0])
    _wire(l, a, m.inputs[i], colour)
    _wire(l, b, m.inputs[i + 1], colour)
    return m.outputs[2 if colour else 0]


def _math(n, l, op, *values):
    m = n.new("ShaderNodeMath")
    m.operation = op
    for v, s in zip(values, m.inputs):
        _wire(l, v, s)
    return m.outputs[0]


def _part(n):
    a = n.new("ShaderNodeAttribute")
    a.attribute_name = "part"
    return a.outputs[2]


def _own(n, l, vector):
    """Moves a texture by the object's own random number, so linked copies do not share their smudges."""
    info, add = n.new("ShaderNodeObjectInfo"), n.new("ShaderNodeVectorMath")
    l.new(vector, add.inputs[0])
    l.new(_math(n, l, "MULTIPLY", info.outputs["Random"], 37.0), add.inputs[1])
    return add.outputs[0]


# base colour, metal, roughness; then: spread of the roughness, size of the smudges, fine grain (size, strength),
# brush (stretch per axis), vary (difference in tone from part to part), spec, coat
FINISH = {
    "black_alu": dict(base=(0.034, 0.035, 0.037), metal=1, rough=0.36, spread=0.07, smudge=2.2, grain=(950, 0.10)),
    "cut_alu": dict(base=(0.74, 0.75, 0.76), metal=1, rough=0.20, spread=0.06, smudge=5),
    "fin_alu": dict(base=(0.80, 0.81, 0.82), metal=1, rough=0.27, spread=0.08, smudge=2, brush=(260, 5, 260), grain=(1, 0.035)),
    "nickel": dict(base=(0.66, 0.645, 0.62), metal=1, rough=0.20, spread=0.07, smudge=4),
    "steel": dict(base=(0.56, 0.56, 0.56), metal=1, rough=0.27, spread=0.08, smudge=4, vary=0.08),
    "tin": dict(base=(0.70, 0.70, 0.68), metal=1, rough=0.30, spread=0.12, smudge=30, vary=0.16),
    "gold": dict(base=(0.96, 0.69, 0.30), metal=1, rough=0.21, spread=0.09, smudge=18, vary=0.07),
    "nylon": dict(base=(0.017, 0.017, 0.018), rough=0.47, spread=0.08, smudge=4, grain=(520, 0.09)),
    "latch": dict(base=(0.045, 0.046, 0.048), rough=0.42, spread=0.08, smudge=5, grain=(520, 0.07)),
    "shell": dict(base=(0.020, 0.0205, 0.021), rough=0.44, spread=0.08, smudge=1.6, grain=(330, 0.14)),
    "mlcc": dict(base=(0.30, 0.205, 0.125), rough=0.40, spread=0.05, smudge=30, vary=0.22),
    "mlcc_dark": dict(base=(0.135, 0.088, 0.060), rough=0.42, spread=0.05, smudge=30, vary=0.22),
    "mlcc_pale": dict(base=(0.43, 0.345, 0.255), rough=0.42, spread=0.05, smudge=30, vary=0.18),
    "resistor": dict(base=(0.012, 0.012, 0.014), rough=0.30, spread=0.06, smudge=30),
    "mould": dict(base=(0.0205, 0.0205, 0.0215), rough=0.56, spread=0.06, smudge=7, grain=(1300, 0.16), vary=0.12),
    "laser": dict(base=(0.20, 0.20, 0.19), rough=0.75, spread=0.03, smudge=60),
    "print": dict(base=(0.60, 0.61, 0.58), rough=0.68, spread=0.03, smudge=60),
    "ferrite": dict(base=(0.050, 0.051, 0.054), rough=0.56, spread=0.08, smudge=12, grain=(420, 0.5), vary=0.18, metal=0.25),
    "rubber": dict(base=(0.013, 0.013, 0.014), rough=0.78, spread=0.06, smudge=5),
    "pad": dict(base=(0.25, 0.255, 0.26), rough=0.82, spread=0.05, smudge=6, grain=(260, 0.25)),
    "substrate": dict(base=(0.022, 0.032, 0.024), rough=0.45, spread=0.05, smudge=20),
    "laminate_edge": dict(base=(0.055, 0.046, 0.028), rough=0.72, spread=0.06, smudge=12, grain=(700, 0.3)),
    "dark": dict(base=(0.004, 0.004, 0.004), rough=0.85, spread=0.02, smudge=5),
    "clear": dict(base=(0.55, 0.53, 0.44), rough=0.25, spread=0.05, smudge=20),
    "zinc": dict(base=(0.40, 0.405, 0.41), metal=1, rough=0.34, spread=0.09, smudge=9, vary=0.1),
}


def finish(name):
    """One of the finishes above: a base tone, smudges in the gloss, fine grain, and small differences between parts."""
    f = FINISH[name]

    def build(n, l, b, m):
        base, rough, metal = f["base"], f["rough"], f.get("metal", 0)
        setp(b, base=base, rough=rough, metal=metal, spec=f.get("spec", 0.5), coat=f.get("coat", 0))
        v = _own(n, l, _coords(n, l))
        big = _noise(n, l, v, f["smudge"], 5)
        fine = _noise(n, l, v, f["smudge"] * 21, 3)
        both = _math(n, l, "MULTIPLY_ADD", fine, 0.4, big)
        l.new(_range(n, l, both, rough - f["spread"], rough + f["spread"], 0.48, 0.94), b.inputs["Roughness"])
        if f.get("vary"):
            tone = _range(n, l, _part(n), 1 - f["vary"], 1 + f["vary"], 0, 1)
            scale = n.new("ShaderNodeVectorMath")
            scale.operation = "SCALE"
            scale.inputs[0].default_value = base
            l.new(tone, scale.inputs["Scale"])
            l.new(scale.outputs[0], b.inputs["Base Color"])
        if f.get("grain"):
            size, strength = f["grain"]
            g = _noise(n, l, _coords(n, l, f["brush"]) if f.get("brush") else v, size, 2)
            _bump(n, l, b, g, strength, 0.0012)
    return material("board_" + name, build)


def laminate(art, bare=(0.0105, 0.0115, 0.0110), copper=(0.0185, 0.0195, 0.0195), plated=(0.96, 0.69, 0.30), rough=0.43, back=False):
    """Solder mask over the copper in art, with its bare metal and its white print. back: art is the side seen from below."""
    def build(n, l, b, m):
        setp(b, base=copper, rough=rough, spec=0.5)
        path = art.picture()
        t = n.new("ShaderNodeTexImage")
        t.image = bpy.data.images.load(path, check_existing=True)
        t.image.colorspace_settings.name = "Non-Color"
        t.interpolation = "Cubic"
        t.extension = "EXTEND"
        c, place = n.new("ShaderNodeTexCoord"), n.new("ShaderNodeMapping")
        place.inputs["Scale"].default_value = ((-1 if back else 1) / (art.w * MM), 1 / (art.h * MM), 1)
        place.inputs["Location"].default_value = (0.5, 0.5, 0)
        l.new(c.outputs["Object"], place.inputs["Vector"])
        l.new(place.outputs[0], t.inputs["Vector"])
        split = n.new("ShaderNodeSeparateColor")
        l.new(t.outputs["Color"], split.inputs[0])
        cu, metal, ink = split.outputs
        v = _coords(n, l)
        smudge = _math(n, l, "MULTIPLY_ADD", _noise(n, l, v, 60, 3), 0.4, _noise(n, l, v, 1.7, 5))
        speck = _noise(n, l, v, 900, 2)
        print_ = _math(n, l, "MULTIPLY", ink, _range(n, l, speck, 0.72, 1.0, 0.35, 0.55))
        tone = _mix(n, l, print_, _mix(n, l, metal, _mix(n, l, cu, bare, copper), plated), (0.60, 0.61, 0.58))
        l.new(tone, b.inputs["Base Color"])
        l.new(metal, b.inputs["Metallic"])
        gloss = _math(n, l, "ADD", _mix(n, l, cu, rough + 0.09, rough), _range(n, l, smudge, -0.07, 0.09, 0.48, 0.94))
        l.new(_mix(n, l, print_, _mix(n, l, metal, gloss, 0.26), 0.66), b.inputs["Roughness"])
        relief = _math(n, l, "MULTIPLY_ADD", ink, 0.35, _math(n, l, "MULTIPLY_ADD", metal, -0.45, cu))
        relief = _math(n, l, "MULTIPLY_ADD", speck, 0.05, relief)
        _bump(n, l, b, relief, 0.55, 0.0006)
    return material("laminate_" + art.name, build)


# ---------------------------------------------------------------------------------------------- small parts
# Each returns its solids as (shape, finish) pairs, standing on z = 0, and the pads under it as (x, y, w, h).

def two_ended(l, w, h, e, body):
    """Chip capacitors and resistors: a body, two tinned ends, and solder that climbs them."""
    ends = [block(e, w, h, 0.07 * min(1, h), (s * (l - e) / 2, 0, 0.03)) for s in (-1, 1)]
    f = 0.24 + 0.22 * h
    side, z = w * 0.46, (0.62 * h, 0.22 * h, 0.012)
    verts = [(x, y, q) for x, q in ((0, z[0]), (0.3 * f, z[1]), (f, z[2])) for y in (-side, side)] + [(0, -side, 0.01), (0, side, 0.01)]
    wedge = Shape(verts, [[0, 2, 3, 1], [2, 4, 5, 3], [0, 6, 4, 2], [1, 3, 5, 7]])
    solder = [wedge.moved((l / 2, 0, 0)), wedge.moved((-l / 2, 0, 0), (0, 0, 180))]
    return [(block(l - 2 * e + 0.06, w * 0.95, h * 0.96, 0.05 * min(1, h), (0, 0, 0.03)), body), (join(*ends, *solder), "tin")], \
        [(s * (l / 2 - e / 2 + f / 2 + 0.03), 0, e + f + 0.12, w + 0.16) for s in (-1, 1)]


def gull(reach, width, rise, thick=0.15):
    """One gull-wing leg leaving its body at x = 0 towards +X."""
    path = [(-0.1, 0, rise), (reach * 0.22, 0, rise), (reach * 0.52, 0, thick * 0.6), (reach, 0, thick * 0.6)]
    a, b = width / 2, thick / 2
    return sweep(bend(path, 0.12, 1), [(-a, -b), (a, -b), (a, b), (-a, b)])


def legged(w, h, t, pins, pitch, reach, width, marks=(), sides=2):
    """A moulded package with legs on two sides (left and right) or on all four. pins is the number per side."""
    body = plate(softened([(-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2)], 0.15, 1), t, 0.12, at=(0, 0, 0.12), under=0.1)
    leg, legs, pads = gull(reach, width, 0.12 + t * 0.45), [], []
    for s in range(sides):
        turn = s * 360 / sides
        out = (w if s * 4 // sides % 2 == 0 else h) / 2
        c, q = round(math.cos(math.radians(turn))), round(math.sin(math.radians(turn)))
        for i in range(pins):
            k = (i - (pins - 1) / 2) * pitch
            legs.append(leg.moved((c * out - q * k, q * out + c * k, 0), (0, 0, turn)))
            m = out + reach * 0.75
            pads.append((c * m - q * k, q * m + c * k, *((reach * 0.75, width * 1.35) if c else (width * 1.35, reach * 0.75))))
    solids = [(body, "mould"), (join(*legs), "tin")]
    if marks:
        s = min(h * 0.17, w * 0.92 / (max(map(len, marks)) * 0.92))
        solids.append((join(*[lettering(q, s, z=t + 0.128, at=(0, (len(marks) / 2 - i - 0.5) * s * 1.75)) for i, q in enumerate(marks)]), "laser"))
    if w > 3:
        solids.append((turned([(0.05 * min(w, h), 0), (0, 0)], 16, (-w * 0.38, h * 0.38, t + 0.127)), "dark"))
    return solids, pads


def leadless(w, h, t, pins, pitch, marks=(), top="mould"):
    """A flat package whose contacts only show as tin along its foot."""
    body = plate(softened([(-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2)], 0.12, 1), t, 0.08, at=(0, 0, 0.06))
    feet, pads = [], []
    for i in range(pins):
        k = (i - (pins - 1) / 2) * pitch
        for s in (-1, 1):
            feet += [block(0.5, pitch * 0.5, 0.2, 0, (s * (w / 2 - 0.2), k, 0.03)), block(pitch * 0.5, 0.5, 0.2, 0, (k, s * (h / 2 - 0.2), 0.03))]
            pads += [(s * (w / 2 + 0.12), k, 0.55, pitch * 0.55), (k, s * (h / 2 + 0.12), pitch * 0.55, 0.55)]
    solids = [(body, top), (join(*feet), "tin")]
    if marks:
        s = min(h * 0.17, w * 0.86 / (max(map(len, marks)) * 0.92))
        solids.append((join(*[lettering(q, s, z=t + 0.068, at=(0, (len(marks) / 2 - i - 0.5) * s * 1.75)) for i, q in enumerate(marks)]), "laser"))
    solids.append((turned([(0.045 * min(w, h), 0), (0, 0)], 14, (-w * 0.36, h * 0.36, t + 0.067)), "laser"))
    return solids, pads


def sot(legs=(2, 1), mark="A6"):
    body = plate(softened([(-0.65, -1.45), (0.65, -1.45), (0.65, 1.45), (-0.65, 1.45)], 0.1, 1), 0.95, 0.12, at=(0, 0, 0.1), under=0.1)
    out, pads = [], []
    for s, count in zip((-1, 1), legs):
        for i in range(count):
            y = 0 if count == 1 else (i - (count - 1) / 2) * 1.9 / (count - 1)
            out.append(gull(0.55, 0.4, 0.5, 0.13).moved((s * 0.65, y, 0), (0, 0, 0 if s > 0 else 180)))
            pads.append((s * 1.1, y, 0.75, 0.62))
    return [(body, "mould"), (join(*out), "tin"), (lettering(mark, 0.75, z=1.055, turn=90), "laser")], pads


def tabbed(w=5.0, h=6.0, t=1.0, mark="4C06N"):
    """A power transistor: flat body, tinned feet, tab at the back."""
    feet = [block(0.62, 0.6, 0.24, 0.03, (x, -h / 2 - 0.02, 0.02)) for x in (-1.905, -0.635, 0.635, 1.905)] + [block(4.4, 0.7, 0.24, 0.03, (0, h / 2 + 0.05, 0.02))]
    pads = [(x, -h / 2 - 0.25, 0.75, 0.9) for x in (-1.905, -0.635, 0.635, 1.905)] + [(0, h / 2 + 0.2, 4.6, 1.0)]
    return [(block(w, h, t, 0.12, (0, 0, 0.04)), "mould"), (join(*feet), "tin"), (lettering(mark, 0.85, z=t + 0.045, at=(0, 0.4)), "laser")], pads


def choke(w=7.0, h=4.6, mark="R22"):
    s = w / 2
    body = plate(softened([(-s, -s), (s, -s), (s, s), (-s, s)], 0.55, 2), h, 0.38, at=(0, 0, 0.2), under=0.25)
    straps = [block(0.32, w * 0.42, h * 0.5, 0.05, (q * (s + 0.08), 0, 0.02)) for q in (-1, 1)] + [block(1.1, w * 0.42, 0.22, 0.04, (q * (s - 0.2), 0, 0.02)) for q in (-1, 1)]
    return [(body, "ferrite"), (join(*straps), "tin"), (lettering(mark, w * 0.25, w * 0.034, z=h + 0.207), "print")], \
        [(q * (s + 0.15), 0, 1.5, w * 0.52) for q in (-1, 1)]


def can(r=3.15, h=7.7, mark=("561", "6.3"), base=True):
    """A polymer capacitor: aluminium can with a rolled groove, rated on its top."""
    foot = r * 1.05
    cut = r * 0.38
    solids = []
    low = 0.0
    if base:
        low = 0.9
        solids.append((plate([(-foot, -foot), (foot, -foot), (foot, foot - cut), (foot - cut, foot), (cut - foot, foot), (-foot, foot - cut)], 1.0, 0.1), "nylon"))
    solids.append((turned([(r * 0.95, low), (r, low + 0.25), (r, low + 0.75), (r * 0.94, low + 1.05), (r, low + 1.35), (r, h - 0.42), (r * 0.965, h - 0.14),
                           (r * 0.89, h), (r * 0.84, h - 0.07), (0, h - 0.07)], 40), "can"))
    a = np.radians(np.linspace(200, 340, 22))
    solids.append((Shape([(r * 0.83 * math.cos(q), r * 0.83 * math.sin(q), h - 0.055) for q in a], [list(range(len(a)))]), "resistor"))
    solids.append((join(*[lettering(q, r * 0.36, r * 0.06, z=h - 0.055, at=(0, r * (0.42 - 0.5 * i))) for i, q in enumerate(mark)]), "resistor"))
    return solids, [(s * r * 0.75, 0, r * 1.05, r * 0.55) for s in (-1, 1)]


FINISH["can"] = dict(base=(0.70, 0.71, 0.72), metal=1, rough=0.26, spread=0.07, smudge=9, vary=0.05)


def header(nx, ny, pitch=2.54, tall=8.4, missing=()):
    """Bare pin header: a black base notched between the pins, square gold pins with pointed tips."""
    q, half = pitch, pitch / 2
    cell = plate([(-half + 0.45, -half), (half - 0.45, -half), (half, -half + 0.45), (half, half - 0.45), (half - 0.45, half), (-half + 0.45, half), (-half, half - 0.45), (-half, -half + 0.45)], 2.5, 0.12)
    pin = turned([(0.45, 2.3), (0.45, tall - 0.5), (0.2, tall), (0, tall)], 4, phase=0.5)
    at = [((i - (nx - 1) / 2) * q, (j - (ny - 1) / 2) * q) for i in range(nx) for j in range(ny)]
    return [(join(*[cell.moved((x, y, 0)) for x, y in at]), "nylon"), (join(*[pin.moved((x, y, 0)) for k, (x, y) in enumerate(at) if k not in missing]), "gold")], \
        [(x, y, 1.5, 1.5) for x, y in at]


def fan_header():
    """Four pins and the tall guide the plug slides along."""
    pin = turned([(0.45, 2.8), (0.45, 10.6), (0.2, 11.1), (0, 11.1)], 4, phase=0.5)
    base = [block(10.2, 3.3, 3.0, 0.2, (0, 0, 0)), block(7.2, 1.1, 8.2, 0.2, (-0.6, 2.05, 0)), block(10.2, 0.8, 3.0, 0.2, (0, 2.0, 0))]
    return [(join(*base), "nylon"), (join(*[pin.moved(((i - 1.5) * 2.54, 0, 0)) for i in range(4)]), "gold")], [((i - 1.5) * 2.54, 0, 1.6, 1.6) for i in range(4)]


def crystal(w=3.2, h=2.5):
    return [(block(w, h, 0.45, 0.05), "resistor"), (block(w * 0.93, h * 0.92, 0.42, 0.12, (0, 0, 0.4)), "steel"), (lettering("25.00", h * 0.2, z=0.825), "resistor")], \
        [(sx * w * 0.36, sy * h * 0.36, w * 0.42, h * 0.42) for sx in (-1, 1) for sy in (-1, 1)]


def light():
    """A status light, off."""
    return [(block(1.6, 0.8, 0.3, 0.04), "print"), (block(1.05, 0.78, 0.45, 0.12, (0, 0, 0.26)), "clear"), (join(block(0.3, 0.8, 0.34, 0.03, (-0.68, 0, 0)), block(0.3, 0.8, 0.34, 0.03, (0.68, 0, 0))), "gold")], \
        [(s * 0.85, 0, 0.8, 0.9) for s in (-1, 1)]


def button():
    body = plate(softened([(-3, -3), (3, -3), (3, 3), (-3, 3)], 0.4, 2), 3.4, 0.2)
    lid = plate(softened([(-2.9, -2.9), (2.9, -2.9), (2.9, 2.9), (-2.9, 2.9)], 0.5, 2), 0.35, 0.1, at=(0, 0, 3.35))
    return [(body, "nylon"), (lid, "steel"), (turned([(1.7, 3.6), (1.7, 5.1), (1.5, 5.3), (0, 5.3)], 28), "latch")], [(sx * 3.4, sy * 2.2, 1.4, 1.2) for sx in (-1, 1) for sy in (-1, 1)]


KINDS = {
    "c0201": lambda: two_ended(0.6, 0.3, 0.3, 0.15, "mlcc"),
    "c0402": lambda: two_ended(1.0, 0.5, 0.5, 0.24, "mlcc"),
    "c0402d": lambda: two_ended(1.0, 0.5, 0.5, 0.24, "mlcc_dark"),
    "c0603": lambda: two_ended(1.6, 0.8, 0.8, 0.34, "mlcc"),
    "c0603p": lambda: two_ended(1.6, 0.8, 0.8, 0.34, "mlcc_pale"),
    "c0805": lambda: two_ended(2.0, 1.25, 1.2, 0.42, "mlcc_dark"),
    "c1206": lambda: two_ended(3.2, 1.6, 1.5, 0.5, "mlcc_pale"),
    "r0201": lambda: two_ended(0.6, 0.3, 0.23, 0.15, "resistor"),
    "r0402": lambda: two_ended(1.0, 0.5, 0.35, 0.22, "resistor"),
    "r0603": lambda: two_ended(1.6, 0.8, 0.45, 0.3, "resistor"),
    "bead": lambda: two_ended(2.5, 2.0, 1.2, 0.5, "ferrite"),
    "sot3": lambda: sot((2, 1), "A6"),
    "sot6": lambda: sot((3, 3), "K2F"),
    "so8": lambda: legged(3.9, 4.9, 1.45, 4, 1.27, 1.05, 0.42, ("25Q", "256"), 2),
    "tssop": lambda: legged(4.4, 6.5, 1.0, 10, 0.65, 0.95, 0.24, ("LV245", "4K7"), 2),
    "qfp": lambda: legged(14, 14, 1.4, 32, 0.4, 1.0, 0.2, ("SIO-6798", "2447-B1", "E2 K1"), 4),
    "qfp48": lambda: legged(7, 7, 1.4, 12, 0.5, 1.0, 0.24, ("ADC97", "2446"), 4),
    "qfn7": lambda: leadless(7, 7, 0.9, 12, 0.5, ("PWM8", "2445 C")),
    "qfn5": lambda: leadless(5, 5, 0.85, 8, 0.5, ("P51", "44K2")),
    "qfn4": lambda: leadless(4, 4, 0.85, 6, 0.5, ("CK4", "K1")),
    "qfn3": lambda: leadless(3, 3, 0.8, 4, 0.5, ("H5",)),
    "fet": tabbed,
    "choke7": lambda: choke(7.2, 4.6, "R22"),
    "choke5": lambda: choke(5.2, 3.2, "1R0"),
    "choke3": lambda: choke(3.2, 1.6, "R47"),
    "can": lambda: can(3.15, 7.7),
    "can5": lambda: can(2.5, 5.8, ("271", "6.3")),
    "can8": lambda: can(4.0, 9.5, ("102", "16V")),
    "xtal": crystal,
    "led": light,
    "button": button,
    "fan": fan_header,
    "pins2x5": lambda: header(5, 2, missing=(9,)),
    "pins2x9": lambda: header(9, 2),
    "pins1x3": lambda: header(3, 1),
    "pins1x2": lambda: header(2, 1),
}
_kinds = {}


class Floor:
    """Sets parts on a board and, in the same move, draws the pads, vias and print that belong under them."""

    def __init__(self, batch, art):
        self.batch, self.art = batch, art

    def put(self, kind, places, z=0.0, tails=False):
        if kind not in _kinds:
            _kinds[kind] = KINDS[kind]()
        solids, pads = _kinds[kind]
        places = [(p[0], p[1], p[2] if len(p) > 2 else 0) for p in places]
        for shape, name in solids:
            self.batch.add(shape, finish(name), [(x, y, z, t) for x, y, t in places])
        for x, y, t in places:
            c, s = math.cos(math.radians(t)), math.sin(math.radians(t))
            for px, py, w, h in pads:
                a, b = x + px * c - py * s, y + px * s + py * c
                if abs(s) > 0.7:
                    w, h = h, w
                self.art.rect(Art.COPPER, a, b, w + 0.3, h + 0.3, 0.0)
                self.art.rect(Art.COPPER, a, b, w, h, 1.0)
                self.art.rect(Art.METAL, a, b, w - 0.04, h - 0.04)
            if tails:
                reach = max(abs(p[0]) + p[2] / 2 for p in pads)
                for e in (-1, 1):
                    q = [(x + e * c * k, y + e * s * k) for k in (reach - 0.1, reach + 0.55)]
                    self.art.tracks([q], 0.2, 0.12)
                    self.art.via(*q[1], 0.24, clear=False)
        return self

    def rank(self, kind, x, y, nx, ny=1, dx=1.4, dy=1.4, turn=0, z=0.0, tails=False):
        """An ordered group, nx by ny, centred on x, y."""
        return self.put(kind, [(x + (i - (nx - 1) / 2) * dx, y + (j - (ny - 1) / 2) * dy, turn) for j in range(ny) for i in range(nx)], z, tails)

    def add(self, solids, *places):
        for shape, name in solids:
            mat = {t: finish(q) for t, q in name.items()} if isinstance(name, dict) else finish(name)
            self.batch.add(shape, mat, places or ((0, 0, 0),))
        return self


# ----------------------------------------------------------------------------------- sockets and connectors
SEAT = 3.0                                                  # height of a memory module's lower edge above the board
KEY = -1.9                                                  # the module's notch, along its length from the middle
FINGERS = [-63.4 + 0.85 * i for i in range(70)] + [0.95 + 0.85 * i for i in range(74)]
LANES = [-41.5 + i for i in range(11)] + [-28.5 + i for i in range(71)]     # the contacts of an x16 slot; its key is at -30


def memory_slot():
    """A memory socket running along Y: two walls, the comb that keeps the contacts apart, a guide at each end."""
    walls = [block(2.1, 131, 8.9, 0.22, (s * 2.4, 0, 0.3)) for s in (-1, 1)] + [block(3.4, 131, 2.4, 0, (0, 0, 0.3))]
    ribs = [block(0.62, 0.32, 5.5, 0, (s * 1.09, y + 0.425, 2.6)) for y in FINGERS for s in (-1, 1)]
    key = block(2.4, 1.3, 5.2, 0.15, (0, KEY, 2.6))
    cheek = [(0.85, 65), (3.6, 65), (3.6, 73.4), (1.8, 73.4), (1.8, 69.4), (0.85, 69.4)]
    cheeks = [plate([(sx * x, sy * y) for x, y in cheek], 15.4, 0.3, at=(0, 0, 0.3)) for sx in (-1, 1) for sy in (-1, 1)]
    feet = [block(7.2, 9.2, 2.2, 0.2, (0, s * 69.6, 0.3)) for s in (-1, 1)]
    spring = strip([(1.37, 3.4), (0.98, 4.5), (0.70, 6.0), (0.84, 7.3), (1.36, 8.75)], 0.46)
    contacts = [spring.moved((0, y, 0), (0, 0, 0 if s > 0 else 180)) for y in FINGERS for s in (-1, 1)]
    return [(join(*walls, key, *cheeks, *feet), "nylon"), (join(*ribs), "nylon"), (join(*contacts), "gold")]


def memory_latch():
    """The lever at the +Y end of a socket. Its axle is the origin; the slot's middle lies 71.3 mm towards -Y."""
    lever = slab([(-1.5, -1.6), (1.3, -1.6), (1.7, 7), (2.9, 16.2), (-0.7, 16.2), (-1.7, 11)], 3.2, 0.25)
    nose = block(1.5, 5.0, 1.7, 0.25, (0, -3.6, 8.7))
    tab = plate(softened([(-3.4, -1.2), (3.4, -1.2), (3.4, 5.2), (-3.4, 5.2)], 0.9, 3), 2.3, 0.45, at=(0, 0, 16.0), under=0.3)
    grips = [block(5.2, 0.55, 0.5, 0.18, (0, 1.6 + 1.25 * i, 18.2)) for i in range(3)]
    return [(join(lever, nose, tab, *grips), "latch")]


def card_slot(contacts=82, armour=False):
    """A PCIe socket running along X, its contact comb showing at the top. Origin at its middle, on the board."""
    xs = LANES[:contacts]
    mid = (xs[0] + xs[-1]) / 2
    xs = [x - mid for x in xs]
    key = xs[10] + 1.5
    length = xs[-1] - xs[0] + 6.6
    walls = [block(length, 2.2, 10.9, 0.25, (0, s * 2.6, 0.3)) for s in (-1, 1)] + [block(length, 3.6, 3.2, 0, (0, 0, 0.3))]
    ends = [block(2.6, 7.4, 10.9, 0.25, (s * (length / 2 - 1.3), 0, 0.3)) for s in (-1, 1)]
    ribs = [block(0.36, 0.66, 6.4, 0, (x + 0.5, s * 1.18, 4.2)) for x in xs for s in (-1, 1)]
    spring = strip([(1.5, 4.4), (1.05, 5.6), (0.80, 7.3), (0.95, 8.9), (1.5, 10.5)], 0.52)
    springs = [spring.moved((x, 0, 0), (0, 0, 90 * s)) for x in xs for s in (-1, 1)]
    solids = [(join(*walls, *ends, block(1.7, 2.6, 7.2, 0.2, (key, 0, 3.4))), "nylon"), (join(*ribs), "nylon"), (join(*springs), "gold")]
    if contacts > 60:                                       # the clip that holds a card's tail
        x = length / 2
        clip = plate(softened([(0, 0), (9.4, 0), (9.4, 3.4), (7.2, 5.4), (7.2, 11.5), (10.6, 15.4), (9.4, 16.8), (4.6, 13.8), (3.4, 11), (0, 11)], 0.5, 2), 3.4, 0.3, at=(0, 0, -1.7), under=0.3)
        solids += [(clip.moved((x + 0.2, 0, 0.3), (90, 0, 0)), "latch"), (join(*[block(8.0, 1.5, 7.0, 0.25, (x + 4.2, s * 2.75, 0.3)) for s in (-1, 1)]), "nylon")]
    if armour:
        sheet = [(3.85, 1.6), (4.15, 1.6), (4.15, 11.15), (3.75, 11.55), (1.35, 11.55), (0.98, 11.1), (1.22, 10.95), (1.5, 11.25), (3.6, 11.25), (3.85, 11.0)]
        long_ = length + 0.4
        side = plate(sheet, long_, 0, at=(0, 0, -long_ / 2)).moved(turn=(90, 0, 90))
        ends = [block(0.3, 8.0, 9.7, 0.08, (s * (long_ / 2 + 0.1), 0, 1.7)) for s in (-1, 1)]
        tabs = [block(2.4, 0.3, 1.8, 0.05, (x, s * 4.0, 0)) for x in np.linspace(-0.44, 0.44, 5) * length for s in (-1, 1)]
        welds = [turned([(0.62, 0), (0.5, -0.12), (0, -0.16)], 14).moved((x, s * 4.17, 6.3), (90 * s, 0, 0)) for x in np.linspace(-0.4, 0.4, 5) * length for s in (-1, 1)]
        solids.append((join(side, side.moved(turn=(0, 0, 180)), *ends, *tabs, *welds), "steel"))
    return solids


def power_socket(n):
    """A 4.2 mm pitch power header, n by 2, running along X: keyed wells with a pin in each."""
    w, d, wells, pins = n * 4.2 + 1.2, 9.8, [], []
    for i in range(n):
        for j in (-1, 1):
            x, y, a, k = (i - (n - 1) / 2) * 4.2, j * 2.1, 1.78, 0.95
            if (i * 5 + (j > 0) * 2) % 3 == 0:
                hole = [(-a, -a), (a, -a), (a, a), (-a, a)]
            else:
                hole = [(-a, -a), (a, -a), (a, a - k), (a - k, a), (k - a, a), (-a, a - k)]
            wells.append([(x + px, y + py * j) for px, py in hole])
            pins.append(turned([(0.74, 2.0), (0.74, 9.2), (0.35, 10.1), (0, 10.1)], 4, (x, y, 0), 0.5))
    shell = plate(softened([(-w / 2, -d / 2), (w / 2, -d / 2), (w / 2, d / 2), (-w / 2, d / 2)], 0.35, 2), 10.7, 0.22, wells, (0, 0, 2.0))
    hook = slab([(d / 2 - 0.1, 5.0), (d / 2 + 1.5, 10.4), (d / 2 + 1.5, 11.6), (d / 2 - 0.1, 11.6)], 4.4, 0.15)
    guides = [block(0.9, 0.9, 10.4, 0.15, (s * w * 0.32, d / 2 + 0.35, 1.8)) for s in (-1, 1)]
    return [(join(shell, block(w - 0.2, d - 0.2, 2.2, 0.15), hook, *guides), "nylon"), (join(*pins), "tin")], w


def data_ports():
    """Two stacked SATA ports facing +X."""
    def well(z):
        return [(-5.3, z - 1.3), (5.3, z - 1.3), (5.3, z + 1.3), (-3.6, z + 1.3), (-3.6, z + 3.0), (-5.3, z + 3.0)]
    front = plate(softened([(-8.3, 0.3), (8.3, 0.3), (8.3, 15.2), (-8.3, 15.2)], 0.5, 2), 6.0, 0.25, [well(3.4), well(10.2)], (0, 0, 1.0)).moved(turn=(90, 0, 90))
    back = block(8.0, 16.6, 14.9, 0.4, (-3.0, 0, 0.3))
    tongue = [block(4.8, 8.6, 0.9, 0.1, (3.2, 0.5, z - 0.55)) for z in (3.4, 10.2)]
    gold = [block(4.4, 0.6, 0.06, 0, (3.3, 0.5 + (i - 3) * 1.15, z + 0.34)) for i in range(7) for z in (3.4, 10.2)]
    return [(join(front, back, *tongue), "nylon"), (join(*gold), "gold")]


def box_header(w=31.4, d=8.4, h=9.2, nx=10, pitch=2.0, metal=False):
    """A shrouded front-panel header running along X."""
    t = 0.45 if metal else 1.3
    well = [(-w / 2 + t, -d / 2 + t), (w / 2 - t, -d / 2 + t), (w / 2 - t, d / 2 - t), (-w / 2 + t, d / 2 - t)]
    shell = plate(softened([(-w / 2, -d / 2), (w / 2, -d / 2), (w / 2, d / 2), (-w / 2, d / 2)], 0.8 if metal else 0.4, 3), h - 1.6, 0.15, [well], (0, 0, 1.6))
    pin = turned([(0.34, 1.4), (0.34, h - 1.9), (0.12, h - 1.4), (0, h - 1.4)], 4, phase=0.5)
    pins = [pin.moved(((i - (nx - 1) / 2) * pitch, j * pitch / 2, 0)) for i in range(nx) for j in (-1, 1) if (i, j) != (nx - 1, 1)]
    tongue = [(block(w * 0.62, 0.9, h - 2.4, 0.1, (0, 0, 1.4)), "nylon")] if metal else [(join(*pins), "gold")]
    return [(shell, "steel" if metal else "nylon"), (block(w - 0.1, d - 0.1, 1.9, 0.1), "nylon"), *tongue]


def drive_socket():
    """The M.2 connector: opening towards +X, the drive's edge lies in it."""
    body = plate(softened([(-3.0, -11.4), (2.2, -11.4), (2.2, -10.2), (3.0, -10.2), (3.0, 10.2), (2.2, 10.2), (2.2, 11.4), (-3.0, 11.4)], 0.2, 1), 2.4, 0.12)
    roof = block(3.6, 22.8, 0.8, 0.15, (-1.2, 0, 3.75))
    back = block(1.6, 22.8, 4.3, 0.15, (-2.3, 0, 0.1))
    ys = [(i - 18) * 0.5 for i in range(37)]
    tips = [block(0.9, 0.22, 0.22, 0, (0.95, y, 3.72)) for y in ys] + [block(1.1, 0.22, 0.2, 0, (2.2, y + 0.25, 2.38)) for y in ys]
    feet = [block(1.1, 0.24, 0.2, 0, (-3.4, y, 0.02)) for y in ys] + [block(2.4, 1.2, 0.3, 0.05, (1.2, s * 11.7, 0.02)) for s in (-1, 1)]
    return [(join(body, roof, back), "nylon"), (join(*tips), "gold"), (join(*feet), "tin")]


def pan_screw(r=3.4, h=2.2):
    """A pan head with a cross recess."""
    w, a = 0.17 * r, 0.5 * r
    cross = [(w, w), (w, a), (-w, a), (-w, w), (-a, w), (-a, -w), (-w, -w), (-w, -a), (w, -a), (w, -w), (a, -w), (a, w)]
    head = plate(circle(r, 40), h, 0, [cross], crown=[(0, 0.34 * h), (0.05 * r, 0.56 * h), (0.15 * r, 0.78 * h), (0.3 * r, 0.94 * h), (0.42 * r, h)])
    return [(head, "zinc"), (turned([(r * 0.6, 0.25 * h), (0, 0.25 * h)], 16), "dark")]


def coin_cell():
    """A CR2032 in its holder."""
    ring = plate(circle(11.7, 56), 3.3, 0.35, [circle(10.25, 56)], (0, 0, 0.1))
    ears = [block(5.2, 3.4, 4.6, 0.4, (s * 11.4, 0, 0.1)) for s in (-1, 1)]
    cell = turned([(9.5, 0.9), (9.95, 1.2), (10.0, 3.7), (9.72, 4.1), (9.2, 4.22), (8.9, 4.22), (8.8, 4.12), (0, 4.12)], 72)
    marks = join(lettering("CR2032", 2.1, 0.2, 4.135, at=(0, -3.6)), lettering("3V", 2.1, 0.2, 4.135, at=(0, -0.4)), lettering("+", 3.2, 0.3, 4.135, at=(0, 4.2)))
    clip = sweep([(-13.4, 0, 1.2), (-13.0, 0, 4.9), (-9.6, 0, 5.2), (-7.4, 0, 4.4), (-6.8, 0, 4.7)], [(-1.5, -0.14), (1.5, -0.14), (1.5, 0.14), (-1.5, 0.14)], up=(1, 0, 0.1))
    return [(join(ring, *ears, block(22, 22, 0.8, 0.1, (0, 0, 0.1))), "nylon"), (cell, "nickel"), (marks, "laser"), (clip, "steel")]


# ------------------------------------------------------------------------------------------------ heatsinks

def fin_wall():
    """The heatsink left of the processor: a solid outer wall and a comb of fins, their tops cut along one slope."""
    wall = slab([(-41, 0), (41, 0), (41, 30), (39.6, 31.4), (-39.6, 31.4), (-41, 30)], 6.5, 0.4, -7.0)
    base = block(20.5, 82, 5.4, 0.3, (0, 0, 0))
    fin = plate([(-4.0, 4.5), (10.2, 4.5), (10.2, 19.5), (1.6, 31.2), (-4.0, 31.2)], 1.15, 0.16, at=(0, 0, -0.575), under=0.16).moved(turn=(90, 0, 0))
    n = 28
    return [(join(wall, base, *[fin.moved((0, (i - (n - 1) / 2) * 2.96, 0)) for i in range(n)]), "black_alu")]


def fin_bar(length=84):
    """The one above the processor: the same comb, turned, without the wall."""
    base = block(length, 19, 5.4, 0.3)
    fin = plate([(-9.3, 4.5), (9.3, 4.5), (9.3, 20.5), (4.2, 27.2), (-9.3, 27.2)], 1.15, 0.16, at=(0, 0, -0.575), under=0.16).moved(turn=(90, 0, -90))
    n = int(length / 2.96)
    return [(join(base, *[fin.moved(((i - (n - 1) / 2) * 2.96, 0, 0)) for i in range(n)]), "black_alu")]


def spreader(length=100.0, width=24.0):
    """A drive's heat spreader along X: a flat plate, a rank of long fins, a screw at each end."""
    a, b = length / 2, width / 2
    base = plate(softened([(-a, -b), (a, -b), (a, b), (-a, b)], 1.6, 4), 2.3, 0.32, under=0.25)
    run = a - 10.5
    fin = plate([(-run, 2.0), (run, 2.0), (run - 3.6, 6.8), (-run + 3.6, 6.8)], 1.25, 0.2, at=(0, 0, -0.625), under=0.2).moved(turn=(90, 0, 0))
    n = 8
    solids = [(base, {EDGE: "cut_alu", None: "black_alu"}), (join(*[fin.moved((0, (i - (n - 1) / 2) * 2.75, 0)) for i in range(n)]), "black_alu")]
    for s in (-1, 1):
        solids += [(q.moved((s * (a - 5.0), 0, 2.25), (0, 0, 24 * s)), m) for q, m in pan_screw(2.5, 1.5)]
        solids.append((turned([(3.5, 2.31), (3.1, 2.32)], 36, (s * (a - 5.0), 0, 0)), "cut_alu"))
    return solids


def chipset_sink(w=64.0, d=62.0):
    """Low, wide, and mostly calm: a plate with a field of shallow ribs."""
    a, b = w / 2, d / 2
    base = plate(softened([(-a, -b + 7), (-a + 7, -b), (a, -b), (a, b - 7), (a - 7, b), (-a, b)], 1.6, 4), 6.4, 0.45, at=(0, 0, 2.4), under=0.3)
    ribs = []
    for i in range(15):
        y = b - 5.0 - i * 3.05
        left, right = -a + 4.5, a - 4.5 - max(0.0, y - (b - 9.5))
        ribs.append(plate([(left, 0), (right, 0), (right - 1.6, 2.4), (left + 1.6, 2.4)], 1.9, 0.22, at=(0, 0, -0.95), under=0.22).moved((0, y, 8.7), (90, 0, 0)))
    posts = [turned([(2.2, 0), (2.2, 2.6)], 16, (sx * (a - 9), sy * (b - 9), 0)) for sx in (-1, 1) for sy in (-1, 1)]
    return [(base, {EDGE: "cut_alu", None: "black_alu"}), (join(*ribs), "black_alu"), (join(*posts), "steel"), (block(26, 26, 2.3, 0.1), "mould")]


def rear_block():
    """The rear connectors and the shroud over them. The ports face -X."""
    top = [(-119.2, 2.0), (-90.0, 2.0), (-90.0, 25.5), (-99.5, 37.6), (-117.6, 37.6), (-119.2, 36.0)]
    top[2:4] = [(-90.8, 24.9), (-100.3, 37.0), (-100.3, 37.6)]
    body = plate(top, 143, 0.4, under=0.4).moved((0, 138, 0), (90, 0, 0))
    slope = math.degrees(math.atan2(12.1, 9.5))
    cuts = [softened([(-5.0, y - 0.95), (5.0, y - 0.95), (5.0, y + 0.95), (-5.0, y + 0.95)], 0.9, 3) for y in np.arange(-46, 47, 4.0)]
    panel = plate([(-7.7, -71.5), (7.7, -71.5), (7.7, 71.5), (-7.7, 71.5)], 1.0, 0.3, cuts, (0, 0, -1.0)).moved((-94.75, 66.5, 31.55), (0, slope, 0))
    lines = [block(1.15, 118, 0.7, 0.25, (-104.4 - 2.5 * i, 66.5, 37.3)) for i in range(4)]
    solids = [(join(body, panel, *lines), "shell")]
    steel, dark, black = [], [], []

    def port(y, z, w, h, r=0.4, tongue=True):
        well = softened([(y - w / 2 + 0.4, z + 0.4), (y + w / 2 - 0.4, z + 0.4), (y + w / 2 - 0.4, z + h - 0.4), (y - w / 2 + 0.4, z + h - 0.4)], r, 2)
        rim = softened([(y - w / 2, z), (y + w / 2, z), (y + w / 2, z + h), (y - w / 2, z + h)], r + 0.2, 2)
        steel.append(plate(rim, 5, 0.1, [well]).moved((-118.8, 0, 0), (90, 0, -90)))
        dark.append(block(0.3, w - 0.6, h - 0.6, 0, (-119.3, -y, z + 0.3)))
        if tongue:
            black.append(block(3.6, w * 0.78, h * 0.3, 0.1, (-121.0, -y, z + h * 0.5)))
    # plate() runs its outline along -Y after the turn, so port positions are given negated.
    for y, z, w, h in ((-131, 4, 15, 6), (-131, 12, 16, 5.6), (-112, 3, 14.6, 6.8), (-112, 10.6, 14.6, 6.8), (-112, 18.2, 14.6, 6.8), (-94, 3, 14.6, 6.8), (-94, 10.6, 14.6, 6.8),
                       (-94, 18.2, 14.6, 6.8), (-76, 3, 14.6, 6.8), (-76, 10.6, 14.6, 6.8), (-76, 19.5, 9.2, 3.4), (-57, 3, 16, 13.4), (-57, 17.4, 14.6, 6.8), (-38, 3, 16, 13.4), (-38, 17.4, 14.6, 6.8)):
        port(y, z, w, h)
    for y in (18, 6):
        for z in (7.5, 19.5, 30.5):
            steel.append(turned([(4.3, 0), (4.3, 3.4), (3.9, 3.8), (2.0, 3.8), (1.9, 3.4), (1.9, 0.4)], 28).moved((-119, y - 4, z), (0, -90, 0)))
            dark.append(turned([(1.9, 0), (0, 0)], 20).moved((-119.6, y - 4, z), (0, -90, 0)))
    return solids + [(join(*steel), "steel"), (join(*dark), "dark"), (join(*black), "nylon")]


# ------------------------------------------------------------------------------------------ the motherboard
# Where things stand on the board, in millimetres from its middle.
W, H = 244.0, 305.0
HOLES = [(x, y) for x in (-111.84, 43.1, 115.49) for y in (146.15, -11.33, -135.79)]
CPU = (-17.0, 76.0)
SLOTS = (52.0, 61.6, 71.2, 80.8)                            # the four memory sockets
SLOT_Y = 74.0
PCIE = (-31.0, -33.3)                                       # the first x16 slot
DRIVE = (-32.0, -7.0)                                       # the middle of the solid-state drive


def route(art):
    """The copper that has a reason: memory lanes, PCIe pairs, links to the chipset, power planes and their stitching."""
    for k in range(9):                                      # processor to memory, one group per byte lane
        y0, y1 = CPU[1] + (k - 4) * 7.4, SLOT_Y + (k - 4) * 14.4
        run = [(12, y0), (18, y0), (18 + abs(y1 - y0), y1), (90, y1)]
        art.tracks([parallel(run, (i - 4.5) * 0.36) for i in range(10)], 0.14, 0.11)
        for side in (-1, 1):                                # the two that wait for the others
            x, base, amp = 18 + abs(y1 - y0) + 1.5, y1 + side * 2.7, 0.75
            snake = [(x, base)]
            while x < 47:
                snake += [(x, base + side * amp), (x + 0.5, base + side * amp), (x + 0.5, base - side * amp * 0.2), (x + 1.0, base - side * amp * 0.2)]
                x += 1.0
            if len(snake) > 4:
                art.tracks([snake], 0.13, 0.11)
    for i in range(16):                                     # processor to the first slot
        xs, xc = PCIE[0] - 29 + 4.4 * i, CPU[0] - 27 + 3.3 * i
        run = [(xc, 40), (xc, 30), (xs, 30 - abs(xs - xc)), (xs, -29)]
        art.tracks([parallel(run, d) for d in (-0.17, 0.17)], 0.16, 0.16)
    for i in range(8):                                      # processor to chipset
        x = 24 + i * 1.5
        run = [(x, 38), (x, 8), (x + 16, -8), (x + 16, -46)]
        art.tracks([parallel(run, d) for d in (-0.17, 0.17)], 0.16, 0.16)
    for i in range(6):                                      # chipset to the drive ports
        y = -84 + i * 7.2
        art.tracks([parallel([(96, y), (103, y), (106, y + 3), (114, y + 3)], d) for d in (-0.17, 0.17)], 0.16, 0.16)
    for i in range(7):                                      # chipset to the rear, under the card
        y = -46.5 - i * 1.3
        art.tracks([parallel([(36, y), (20, y), (14, y + 6 - 0 * i), (-84, y + 6), (-92, y + 14), (-104, y + 14)], d) for d in (-0.17, 0.17)], 0.16, 0.16)
    gaps = [[(-122, 30), (-60, 30), (-50, 40), (-50, 112), (-44, 118), (22, 118), (28, 124), (28, 153)], [(46.5, 153), (46.5, -4), (52, -9), (122, -9)],
            [(-83, -152), (-83, -20), (-89, -14), (-122, -14)], [(88, -9), (88, 118), (94, 124), (94, 153)], [(24, -40), (24, -108), (30, -114), (122, -114)],
            [(108, -9), (108, 60)], [(-78, 34), (-78, 20), (-66, 8), (-66, -20)]]
    for g in gaps:
        art.line(art.COPPER, g, 0.45, 0.0)
    for x, y, nx, ny, d in ((-54.5, 77, 2, 34, 1.9), (-17, 116.8, 34, 2, 1.9), (92, 113, 8, 5, 1.2), (-70, 24, 10, 6, 1.2), (36, 30, 9, 7, 1.3), (52, -38, 14, 3, 1.3), (-98, 22, 10, 8, 1.4),
                            (30, -70, 3, 20, 1.5), (102, -98, 6, 8, 1.3), (60, -112, 24, 3, 1.4), (-60, -66, 22, 2, 1.6), (-112, -60, 5, 14, 1.4)):
        art.stitch(x, y, nx, ny, d, d)
    a, b = W / 2, H / 2                                     # the edge: copper pulled back, a fence of vias
    art.line(art.COPPER, [(-a + 0.7, -b + 0.7), (a - 0.7, -b + 0.7), (a - 0.7, b - 0.7), (-a + 0.7, b - 0.7), (-a + 0.7, -b + 0.7)], 0.5, 0.0)
    for i in range(98):
        for s in (-1, 1):
            art.disc(art.COPPER, -a + 1.8 + i * 2.48, s * (b - 1.7), 0.17, 0.3)
    for i in range(122):
        for s in (-1, 1):
            art.disc(art.COPPER, s * (a - 1.7), -b + 1.8 + i * 2.48, 0.17, 0.3)
    for x, y in HOLES:
        art.disc(art.METAL, x, y, 4.4)
        for i in range(12):
            q = math.radians(30 * i)
            art.disc(art.METAL, x + 3.75 * math.cos(q), y + 3.75 * math.sin(q), 0.22, 0.0)


def furnish(f):
    """Every fixed part of the board, group by group."""
    art, put, rank, add = f.art, f.put, f.rank, f.add
    word = art.word
    # memory sockets
    slot = memory_slot()
    add(slot, *[(x, SLOT_Y, 0) for x in SLOTS])
    for x, name in zip(SLOTS, ("DIMM_A1", "DIMM_A2", "DIMM_B1", "DIMM_B2")):
        art.frame(x, SLOT_Y, 7.8, 152.5)
        word(name, x, -7.2, 1.35)
        for y in np.arange(-64, 65, 3.2):
            art.rect(art.METAL, x, SLOT_Y + y, 1.0, 1.0)
    for x in (56.8, 66.4, 76.0):
        for k in range(8):
            rank("c0402" if k % 2 else "c0402d", x, SLOT_Y + (k - 3.5) * 16.4, 1, 5, 1, 1.75, 90)
    rank("c0402", 86.4, SLOT_Y, 1, 48, 1, 2.6, 90)
    rank("c0402d", 46.6, SLOT_Y + 2, 1, 36, 1, 2.9, 90)
    # around the processor
    rank("c0805", 17.6, CPU[1], 2, 17, 2.6, 2.2, 0)
    rank("c0805", CPU[0], 116.6, 19, 1, 2.6, 2.4, 90)
    rank("c0603p", CPU[0], 35.0, 18, 2, 1.7, 2.6, 90)
    rank("choke7", -61.2, 77, 1, 7, 1, 10.0, 0)
    rank("choke7", CPU[0], 122.8, 7, 1, 10.0, 1, 90)
    rank("can5", -51.6, 77, 1, 10, 1, 6.1, 90)
    add(fin_wall(), (-78, 77, 2.4))
    add(fin_bar(), (-15.5, 137.6, 2.4))
    for i in range(7):
        put("fet", [(-72, 47 + 10 * i, 90)])
        put("fet", [(CPU[0] - 30 + 10 * i, 132, 0)])
    add(socket_hardware(), (*CPU, 0))
    pipe = rod([(-78, 112, 9), (-78, 137.6, 9), (-40, 137.6, 9)], 3.0, 18, 11)
    add([(pipe, "nickel")])
    add(rear_block())
    eps, w = power_socket(4)
    add(eps, (-76, 146.0, 0, 0))
    word("CPU_PWR1", -76, 138.9, 1.3)
    put("fan", [(33, 148.2, 0)])
    word("CPU_FAN", 33, 144.6, 1.2)
    word("VRM", -62.5, 36.5, 1.2)
    put("qfn7", [(-66, 27.5, 0)])
    rank("c0402", -66, 21.6, 6, 2, 1.7, 1.3, 90)
    rank("r0402", -58.2, 27.5, 2, 6, 1.7, 1.2, 0)
    rank("c0603", -74, 27.5, 1, 5, 1.7, 1.5, 0)
    # right of the memory: its power, status lights, the 24-pin
    main, w = power_socket(12)
    add(main, (115.4, 84, 0, -90))
    word("ATX_PWR1", 115.6, 55.2, 1.3)
    rank("choke7", 96, 98, 1, 3, 1, 9.0, 0)
    rank("fet", 104.4, 98, 1, 3, 1, 9.0, 90)
    rank("can", 94.6, 78.5, 1, 2, 1, 7.6, 0)
    rank("can", 102.4, 78.5, 1, 2, 1, 7.6, 0)
    rank("c0805", 98.5, 68, 7, 2, 2.2, 3.2, 90)
    put("qfn5", [(97, 60.5, 0)])
    rank("r0402", 104.6, 60.5, 2, 6, 1.8, 1.15, 0)
    rank("c0402", 90.8, 60.5, 2, 6, 1.8, 1.15, 0)
    for i, name in enumerate(("BOOT", "VGA", "DRAM", "CPU")):
        put("led", [(100.5, 121.5 + 3 * i, 0)])
        word(name, 98.2, 121.5 + 3 * i, 1.15, align=1)
        put("r0402", [(104, 121.5 + 3 * i, 0)])
    put("fan", [(88.5, 148.2, 0), (102, 148.2, 0)])
    word("SYS_FAN1", 88.5, 144.4, 1.1)
    word("SYS_FAN2", 102, 144.4, 1.1)
    rank("button", 115.2, 128, 1, 2, 1, 9.0, 0)
    word("PWR", 115.2, 137.6, 1.1)
    word("RST", 115.2, 118.6, 1.1)
    add(box_header(), (115.2, 34, 0, 90))
    word("USB_1", 108.8, 34, 1.25, 90)
    add(box_header(10.6, 5.6, 7.2, 6, 0.8, True), (115.6, 9.5, 0, 90))
    word("USB_C1", 109.6, 9.5, 1.15, 90)
    put("tssop", [(101, 41, 0), (101, 31, 0)])
    rank("c0402", 94, 41, 2, 4, 1.8, 1.3, 0)
    rank("c0402", 94, 31, 2, 4, 1.8, 1.3, 0)
    rank("sot6", 99, 20, 5, 1, 3.6, 1, 0)
    rank("r0402", 99, 15.5, 9, 2, 1.5, 1.7, 90)
    rank("choke5", 95, 6, 1, 2, 1, 6.4, 0)
    rank("can5", 102.5, 6, 1, 2, 1, 6.4, 0)
    # between the memory and the chipset
    rank("choke7", 62.5, -19.5, 3, 1, 9.4, 1, 90)
    rank("can", 90, -19.5, 3, 1, 7.6, 1, 0)
    rank("fet", 62.5, -29.5, 3, 1, 9.4, 1, 0)
    put("qfn5", [(87, -30, 0)])
    rank("c0603", 95.5, -30, 4, 3, 2.3, 1.7, 0)
    rank("c0805", 62.5, -37.2, 11, 1, 2.3, 1, 90)
    rank("r0402", 87, -37.4, 9, 2, 1.4, 1.7, 90)
    put("xtal", [(29.5, -18, 0)])
    put("qfn7", [(31, -28.5, 0)])
    rank("c0402", 31, -35.4, 7, 2, 1.4, 1.7, 90)
    rank("r0402", 39, -28.5, 2, 7, 1.7, 1.15, 0)
    word("CLK", 31, -23.3, 1.0)
    # the drive, the first slot, the second drive under its own spreader
    add(drive_socket(), (DRIVE[0] - 41.0, DRIVE[1], 0))
    word("M2_1", 24.5, DRIVE[1] - 4, 1.5)
    for length in (42, 60):
        x = DRIVE[0] - 40 + length
        art.disc(art.METAL, x, DRIVE[1], 2.9)
        art.disc(art.INK, x, DRIVE[1], 1.7)
        word(f"22{length}", x + 4.6, DRIVE[1], 1.2, 90)
    rank("c0402", DRIVE[0] - 24, DRIVE[1] + 8.4, 14, 1, 1.5, 1, 90)
    rank("c0402d", DRIVE[0] + 14, DRIVE[1] - 8.4, 14, 1, 1.5, 1, 90)
    post = [(turned([(2.75, 0), (2.75, 2.45), (2.55, 2.6), (1.35, 2.6), (1.2, 2.4), (1.2, 0.6), (0, 0.6)], 28), "steel")]
    add(post, (DRIVE[0] + 40, DRIVE[1], 0))
    tall = [(turned([(3.0, 0), (3.0, 5.1), (2.8, 5.3), (1.4, 5.3), (1.25, 5.1), (1.25, 1.5), (0, 1.5)], 6), "steel")]
    add(tall, (DRIVE[0] - 45, DRIVE[1], 0), (DRIVE[0] + 45, DRIVE[1], 0))
    rank("c0402", PCIE[0] + 2.0, -23.6, 32, 1, 2.2, 1, 90)
    add(card_slot(82, True), (*PCIE, 0))
    word("PCIE_1", 29, -40.5, 1.5)
    rank("r0402", -36, -40.9, 24, 1, 1.4, 1, 90)
    rank("c0402d", 4, -40.9, 12, 1, 1.4, 1, 90)
    add(drive_socket(), (DRIVE[0] - 41.0, -58, 0))
    add([(s.moved((0, 0, 5.3)), m) for s, m in spreader()], (DRIVE[0], -58, 0))
    add(tall, (DRIVE[0] - 45, -58, 0), (DRIVE[0] + 45, -58, 0))
    word("M2_2", 23.4, -54, 1.5)
    # chipset and the ports it feeds
    add(chipset_sink(), (66, -76, 0))
    ports = data_ports()
    for i, y in enumerate((-32, -51, -70)):
        add(ports, (115.5, y - 6, 0))
        word(f"SATA_{2 * i + 1}_{2 * i + 2}", 106.2, y - 6, 1.2, 90)
    rank("c0402", 101.5, -56, 1, 14, 1, 1.5, 0)
    rank("c0402", 101.5, -92, 1, 9, 1, 1.5, 0)
    rank("c0402", 30.4, -62, 1, 11, 1, 1.5, 0)
    rank("c0402d", 30.4, -88, 1, 11, 1, 1.5, 0)
    # between the slots
    put("qfp", [(-60, -80.5, 0)])
    rank("c0402", -72.6, -80.5, 2, 7, 1.8, 1.4, 0)
    rank("r0402", -47.4, -80.5, 2, 9, 1.8, 1.4, 0)
    put("so8", [(-38, -80.5, 90), (-28.5, -80.5, 90)])
    word("U7", -38, -75.2, 1.0)
    word("U8", -28.5, -75.2, 1.0)
    rank("r0402", -17, -77.5, 8, 2, 1.4, 1.8, 90)
    rank("c0402", -17, -84.0, 8, 2, 1.4, 1.8, 90)
    put("tssop", [(-4.5, -80.5, 90)])
    rank("sot3", 8, -80.5, 3, 2, 3.8, 4.4, 90)
    put("choke5", [(20.6, -77, 0)])
    put("can5", [(20.6, -84.5, 0)])
    add(card_slot(82), (PCIE[0], -94.3, 0))
    word("PCIE_2", 26, -101.5, 1.5)
    add(card_slot(18), (-63, -114.6, 0))
    word("PCIE_3", -63, -108.2, 1.3)
    add(coin_cell(), (-32, -114.6, 0, 180))
    word("BAT1", -32, -128.6, 1.2)
    put("so8", [(-7, -109.5, 0), (-7, -118.5, 0)])
    word("BIOS", -7, -124.2, 1.2)
    rank("r0402", 1.6, -109.5, 2, 4, 1.8, 1.4, 0)
    rank("r0402", 1.6, -118.5, 2, 4, 1.8, 1.4, 0)
    put("pins1x2", [(9, -124.5, 0)])
    word("CLR_CMOS", 9, -121.2, 1.0)
    rank("sot3", 12, -108, 3, 1, 4, 1, 0)
    rank("c0402d", 12, -113.4, 8, 2, 1.4, 1.7, 90)
    add(card_slot(82), (PCIE[0], -134.9, 0))
    word("PCIE_4", 26, -128.4, 1.5)
    # sound and network, behind their gap in the copper
    put("qfn7", [(-101, -31, 0)])
    put("xtal", [(-91.5, -27, 0)])
    rank("c0402", -101, -24.6, 7, 1, 1.4, 1, 90)
    rank("c0402", -101, -37.4, 7, 1, 1.4, 1, 90)
    rank("r0402", -109, -31, 2, 7, 1.8, 1.2, 0)
    put("choke3", [(-91.5, -33.5, 0)])
    rank("sot6", -101, -45, 5, 1, 4.2, 1, 0)
    rank("bead", -101, -52, 6, 1, 3.4, 1, 90)
    put("qfp48", [(-100, -66, 0)])
    rank("c0603", -109.5, -66, 1, 6, 1, 1.7, 0)
    rank("c0603", -90.4, -66, 1, 6, 1, 1.7, 0)
    rank("can5", -101.5, -80, 4, 2, 6.6, 6.6, 90)
    put("so8", [(-92, -96, 0), (-103, -96, 0)])
    rank("c0603", -101, -104, 9, 2, 2.0, 2.6, 90)
    rank("r0603", -101, -110.6, 9, 2, 2.0, 2.6, 90)
    rank("bead", -101, -118.5, 5, 1, 4.0, 1, 90)
    word("AUDIO", -101, -125, 1.4)
    # below the chipset, and the headers along the lower edge
    rank("can", 34, -117.5, 3, 1, 7.6, 1, 0)
    rank("choke5", 60.5, -118, 2, 1, 7.0, 1, 0)
    put("qfn7", [(78, -119.5, 0)])
    rank("c0402", 78, -126.4, 7, 2, 1.4, 1.7, 90)
    rank("r0402", 87, -119.5, 2, 8, 1.8, 1.25, 0)
    put("tssop", [(98, -120, 90)])
    rank("c0402", 98, -127, 8, 1, 1.4, 1, 90)
    rank("sot3", 110, -118, 2, 2, 5, 4.6, 0)
    rank("r0402", 60.5, -127, 14, 2, 1.4, 1.8, 90)
    rank("c0603", 34, -127.6, 9, 1, 2.0, 1, 90)
    low = -147.2
    put("pins2x5", [(-106, low, 0), (-88, low, 0), (-22, low, 0), (-4, low, 0)])
    for x, name in ((-106, "AUDIO1"), (-88, "COM1"), (-22, "USB_2"), (-4, "USB_3")):
        word(name, x, low + 4.6, 1.15)
        art.frame(x, low, 13.6, 6.0)
    put("pins2x9", [(-60, low, 0), (96, low, 0)])
    word("TPM1", -60, low + 4.6, 1.15)
    word("F_PANEL", 96, low + 4.6, 1.15)
    put("fan", [(16, low - 0.6, 180), (62, low - 0.6, 180)])
    word("SYS_FAN3", 16, low + 3.8, 1.1)
    word("SYS_FAN4", 62, low + 3.8, 1.1)
    # screws
    add([(s, m) for s, m in pan_screw()], *[(x, y, 0, 31 * i) for i, (x, y) in enumerate(HOLES)])
    # numbers beside some of the parts, as a board house prints them
    rnd = random.Random(5)
    for x, y, p in ((-69, 52, "PL"), (-69, 72, "PL"), (-69, 92, "PL"), (90.5, 103, "PL"), (90.5, 94, "PL"), (99, 86.6, "EC"), (66.8, -13.2, "PL"), (86, -13.4, "EC"), (97.6, -13.4, "EC"), (79, -33.4, "PQ"),
                    (-86, -80.5, "PU"), (-52, -71.2, "C"), (-44, -71.2, "R"), (3, -74.6, "Q"), (13, -74.6, "Q"), (26, -80, "PL"), (8, -104.6, "Q"), (17, -104.6, "Q"), (-92, -20.6, "Y"), (-114.5, -66, "C"),
                    (-101, -89, "EC"), (-92, -100.8, "U"), (-103, -100.8, "U"), (34, -111.4, "EC"), (60.5, -113.4, "PL"), (78, -113.6, "U"), (104.6, -113.2, "Q"), (112, -113.2, "Q"), (31, 40, "C"), (31, 112, "C")):
        word(f"{p}{rnd.randrange(12, 987)}", x, y, 0.95)
    for x, y, n in ((38, 20, 5), (-86, 8, 4), (24, 14, 4), (108, 116, 3), (-20, -121, 4)):
        for i in range(n):
            art.disc(art.METAL, x + i * 2.0, y, 0.5)
    art.wander(11, 15000, (-W / 2 + 2.5, -H / 2 + 2.5, W / 2 - 2.5, H / 2 - 2.5))


def motherboard(col, root):
    art, b = Art("board", W, H, 24), Batch(7)
    route(art)
    furnish(Floor(b, art))
    a, c = W / 2, H / 2
    sheet = plate(softened([(-a, -c), (a, -c), (a, c), (-a, c)], 1.2, 3), 1.6, 0.12, [circle(2.0, 24, x, y) for x, y in HOLES], (0, 0, -1.6), under=0.12)
    mask, edge = laminate(art, plated=(0.72, 0.71, 0.67)), finish("laminate_edge")
    pcb = Batch(1).add(sheet, {SIDE: edge, None: mask}).emit("board_pcb", col, root)
    return [pcb, b.emit("board_parts", col, root)]


# ------------------------------------------------------------------------------------------------ the cooler
PIPES = [(-20.0 + 7.2 * i, 46.0 if i % 2 == 0 else 29.0) for i in range(6)]     # where each heat pipe rises: x, and y to both sides
STACK = (44.0, 52, 2.0)                                     # height of the lowest fin, how many, their pitch
CROWN = 155.0


def loft(rings, caps=True):
    """Joins outlines with the same number of points into one skin."""
    n = len(rings[0])
    faces = [[i * n + j, i * n + (j + 1) % n, (i + 1) * n + (j + 1) % n, (i + 1) * n + j] for i in range(len(rings) - 1) for j in range(n)]
    if caps:
        faces += [list(range(n))[::-1], [(len(rings) - 1) * n + j for j in range(n)]]
    return Shape([p for r in rings for p in r], faces)


def fin_outline(x0=-26.0, x1=22.0, y1=62.5, teeth=1.6, n=15):
    step = 2 * (y1 - 3) / n
    front = [(x1 - teeth - 1.4, -y1), (x1 - teeth, -y1 + 1.4)]
    for i in range(n):
        y = -y1 + 3 + i * step
        front += [(x1 - teeth, y + 0.10 * step), (x1, y + 0.36 * step), (x1, y + 0.64 * step), (x1 - teeth, y + 0.90 * step)]
    front += [(x1 - teeth, y1 - 1.4), (x1 - teeth - 1.4, y1), (3.4, y1), (2.4, y1 - 2.2), (-2.4, y1 - 2.2), (-3.4, y1)]
    return front + [(x0 + x1 - x, -y) for x, y in front]


def tower_fin():
    """One fin of the stack, with the folded lips that set its distance from the next one."""
    holes = [circle(3.0, 14, x, s * y) for x, y in PIPES for s in (-1, 1)]
    lips = [block(w, 0.34, 1.62, 0, (x, s * 62.3, -1.62)) for x, w in ((-14, 19), (11, 13)) for s in (-1, 1)]
    return [(join(plate(fin_outline(), 0.38, 0, holes), *lips), "fin_alu")]


def tower_top():
    """The uppermost fin: thicker, with collars around the pipes and pressed ribs that keep it flat."""
    holes = [circle(3.05, 28, x, s * y) for x, y in PIPES for s in (-1, 1)]
    sheet = plate(fin_outline(), 0.8, 0.12, holes)
    collar = turned([(4.5, 0.79), (3.9, 0.95), (3.6, 1.5), (3.45, 2.1), (3.2, 2.2), (3.04, 2.05), (3.04, 0.6)], 30)
    rib = plate(softened([(-1.3, -15), (1.3, -15), (1.3, 15), (-1.3, 15)], 1.29, 6), 0.5, 0, crown=[(0.0, 0.0), (0.25, 0.22), (0.6, 0.4), (1.0, 0.49)], at=(0, 0, 0.79))
    ribs = [rib.moved((x, 0, 0)) for x in np.linspace(-20, 16, 7)]
    lips = [block(w, 0.34, 1.62, 0, (x, s * 62.3, -1.62)) for x, w in ((-14, 19), (11, 13)) for s in (-1, 1)]
    return [(join(sheet, *[collar.moved((x, s * y, 0)) for x, y in PIPES for s in (-1, 1)], *ribs, *lips), "fin_alu")]


def tower_base():
    """Cold plate, clamped pipes, and the sprung bar that presses them down."""
    solids = [(plate(softened([(-20, -20), (20, -20), (20, 20), (-20, 20)], 2, 4), 3.0, 0.3), "nickel")]
    lower = plate(softened([(-25, -22), (21, -22), (21, 22), (-25, 22)], 1.5, 3), 5.9, 0.35, at=(0, 0, 3.0))
    upper = plate(softened([(-25, -22), (21, -22), (21, 22), (-25, 22)], 1.5, 3), 6.0, 0.5, at=(0, 0, 9.05))
    ribs = [block(43, 1.6, 6.2, 0.2, (-2, s * (9.5 + 3.6 * i), 14.5)) for i in range(4) for s in (-1, 1)]
    solids.append((join(lower, upper, *ribs), "black_alu"))
    for x, y in PIPES:
        path = bend([(x, -y, CROWN - 9), (x, -y, 9), (x, y, 9), (x, y, CROWN - 9)], 17, 14)
        tip = turned([(3.0, CROWN - 9.2), (3.0, CROWN - 4.6), (2.8, CROWN - 3.4), (2.1, CROWN - 2.1), (1.45, CROWN - 1.4), (1.35, CROWN - 0.5), (1.05, CROWN), (0, CROWN)], 28)
        solids.append((join(sweep(path, circle(3.0, 20), caps=False), tip.moved((x, y, 0)), tip.moved((x, -y, 0))), "nickel"))
    bar = plate(softened([(-44, -6), (44, -6), (44, 6), (-44, 6)], 4, 5), 2.4, 0.3, at=(0, 0, 15.1), under=0.2)
    solids.append((bar, "zinc"))
    coil = [(3.3 * math.cos(t), 3.3 * math.sin(t), 17.5 + 6.6 * t / (2 * math.pi * 5)) for t in np.linspace(0, 2 * math.pi * 5, 90)]
    spring = join(sweep(coil, circle(0.45, 6)), turned([(4.6, 24.1), (4.6, 26.2), (4.2, 26.7), (2.4, 26.7), (2.2, 25.0), (0, 25.0)], 32))
    solids += [(spring.moved((s * 39, 0, 0)), "zinc") for s in (-1, 1)]
    return solids


def socket_hardware():
    """What shows of the socket beside the cooler: frame, lever, and the rails the cooler screws to. Origin on the board."""
    frame = plate(softened([(-27, -36), (27, -36), (27, 36), (-27, 36)], 2.5, 4), 1.4, 0.25, [softened([(-18, -21), (18, -21), (18, 21), (-18, 21)], 2, 3)], (0, 0, 4.6), under=0.2)
    body = plate(softened([(-26, -26), (26, -26), (26, 26), (-26, 26)], 1.2, 3), 4.5, 0.3, at=(0, 0, 0.1))
    lid = plate(softened([(-17.5, -20), (17.5, -20), (17.5, 20), (-17.5, 20)], 1.4, 3), 3.2, 0.5, at=(0, 0, 4.2))
    lever = sweep(bend([(20, 33, 6.6), (29.5, 33, 6.6), (29.5, -31, 6.6), (34, -35, 6.6), (34, -39.5, 6.6)], 2.0, 5), circle(0.95, 12))
    screws = [turned([(3.1, 6.0), (3.1, 7.2), (2.6, 7.6), (0, 7.6)], 24, (x, y, 0)) for x, y in ((0, 31.5), (-20, -31.5), (20, -31.5))]
    rails, posts = [], []
    for s in (-1, 1):
        rails.append(plate(softened([(s * 39 - 5, -43.5), (s * 39 + 5, -43.5), (s * 39 + 5, 43.5), (s * 39 - 5, 43.5)], 4, 5), 2.0, 0.25, at=(0, 0, 9.0), under=0.2))
        posts += [turned([(3.6, 0), (3.6, 9.0)], 6, (s * 39, q * 39, 0)) for q in (-1, 1)]
    heads = [q.moved((sx * 39, sy * 39, 11.0)) for sx in (-1, 1) for sy in (-1, 1) for q, m in pan_screw(3.2, 2.0) if m == "zinc"]
    return [(join(frame, lever, *screws), "steel"), (body, "nylon"), (lid, "nickel"), (join(*rails), "zinc"), (join(*posts), "nylon"), (join(*heads), "zinc")]


def blade(hub=20.4, tip=56.7):
    """One fan blade: broad, swept forward, twisted, thin at its edges."""
    rows, cols, rings = 16, 12, []
    for i in range(rows + 1):
        u = i / rows
        r = hub - 0.8 + (tip - hub + 0.8) * u
        wide = math.radians(45 - 8 * u) * (1 - 0.30 * max(0.0, (u - 0.8) / 0.2) ** 2.4)
        lean = math.radians(-9 * u + 31 * u * u)
        rise = math.tan(math.radians(42 - 18 * u))
        top, low = [], []
        for j in range(cols + 1):
            v = 0.5 * math.sin(math.pi * (j / cols - 0.5))
            a, arc = lean + wide * v, r * wide * v
            z = arc * rise * 0.92 + 1.5 * (1 - 4 * v * v)
            thick = 0.16 + (0.85 - 0.35 * u) * math.sqrt(max(0.0, 1 - (2 * v) ** 4))
            top.append((r * math.cos(a), r * math.sin(a), z + thick))
            low.append((r * math.cos(a), r * math.sin(a), z - thick))
        rings.append(top + low[::-1])
    return loft(rings)


def fan_rotor(blades=9):
    hub = turned([(19.6, -8.6), (20.6, -8.2), (20.6, 8.4), (20.0, 9.9), (18.6, 10.6), (17.4, 10.6), (17.0, 10.25), (16.6, 10.25), (16.2, 10.6), (0, 10.6)], 72)
    return [(join(hub, *[blade().moved(turn=(0, 0, 360 * i / blades)) for i in range(blades)]), "shell")]


def fan_frame():
    """A 120 x 120 x 25 mm frame. Its open side faces +Z, the struts that hold the motor lie at the back."""
    square = softened([(-60, -60), (60, -60), (60, 60), (-60, 60)], 5.0, 6)
    bores = [circle(58.4, 96)] + [circle(2.2, 18, sx * 52.5, sy * 52.5) for sx in (-1, 1) for sy in (-1, 1)]
    rims = [plate(square, 3.6, 0.45, bores, (0, 0, z), under=0.45) for z in (-12.8, 9.2)]
    duct = turned([(58.4, -12.6), (59.5, -9.3), (59.5, 9.3), (58.4, 12.6)], 96)
    lining = turned([(58.4, 12.6), (57.75, 9.0), (57.6, 0), (57.75, -9.0), (58.4, -12.6)], 96)
    posts = [turned([(4.4, -9.3), (4.4, 9.3)], 20, (sx * 52.5, sy * 52.5, 0)) for sx in (-1, 1) for sy in (-1, 1)]
    webs = [block(1.6, 9.0, 18.6, 0.2, (0, 0, -9.3)).moved((sx * 47.6, sy * 47.6, 0), (0, 0, 45 * sx * sy + 90)) for sx in (-1, 1) for sy in (-1, 1)]
    motor = turned([(21.2, -12.7), (21.2, -9.6), (20.6, -9.1), (0, -9.1)], 64)
    under = turned([(0, -12.7), (21.2, -12.7)], 64)
    struts = [sweep([(20.5 * math.cos(t), 20.5 * math.sin(t), -11.2), (40 * math.cos(t + 0.10), 40 * math.sin(t + 0.10), -11.2), (58.6 * math.cos(t + 0.26), 58.6 * math.sin(t + 0.26), -11.2)],
                    [(-1.5, -1.4), (1.5, -1.4), (1.0, 1.4), (-1.0, 1.4)]) for t in np.arange(4) * math.pi / 2 + 0.5]
    corner = softened([(60.3, 60.3), (43, 60.3), (43, 56.6), (47.4, 47.4), (56.6, 43), (60.3, 43)], 1.6, 3)
    pads = [plate(corner, 1.5, 0.3, [circle(3.0, 18, 52.5, 52.5)], (0, 0, z), under=0.3).moved(turn=(0, 0, 90 * i)) for i in range(4) for z in (-13.1, 11.6)]
    return [(join(*rims, duct, lining, *posts, *webs, motor, under, *struts), "shell"), (join(*pads), "rubber")]


def cooler(col, root):
    """A single tower over the processor. Origin at the foot of its cold plate."""
    p = pivot("cooler", col, root, (CPU[0] * MM, CPU[1] * MM, 0.074))
    solid = Batch(5)
    for shape, name in tower_base():
        solid.add(shape, finish(name))
    low, count, pitch = STACK
    axis = (35.4, 0.0, 94.0)                                # the middle of the fan, which blows towards -X
    wire = []
    for s in (-1, 1):                                       # each clip hooks into the fan's corners and springs into the fins' groove
        far, near, y = axis[0] + 13.2, 0.0, s * 61.7
        half = [(far - 4.0, s * 52.5, 52.5), (far + 1.2, s * 52.5, 52.5), (far + 1.2, y + s * 0.6, 47.0), (far + 1.2, y + s * 1.2, 40.0), (18, y + s * 1.4, 34.0), (near, y - s * 0.4, 30.0)]
        pts = [(x, q, axis[2] + z) for x, q, z in half] + [(x, q, axis[2] - z) for x, q, z in reversed(half)]
        wire.append(sweep(bend(pts, 2.6, 5), circle(0.75, 10)))
    solid.add(join(*wire), finish("steel"))
    plug = join(block(10.4, 5.9, 11.0, 0.35), *[block(0.9, 0.7, 9.0, 0.15, (x, -3.1, 1.0)) for x in (-4.2, 4.2)])
    foot = (33 - CPU[0], 148.2 - CPU[1], 3.1 - 7.4)
    solid.add(plug, finish("nylon"), [foot])
    leads = [sweep(bend([(foot[0] + d, foot[1], foot[2] + 10), (foot[0] + d, foot[1], foot[2] + 19), (foot[0] - 7 + d, 66, 25), (31 + d * 0.8, 58.5, 30), (31 + d * 0.8, 56.5, 37)], 7, 6), circle(0.72, 8)) for d in (-3.8, -1.27, 1.27, 3.8)]
    solid.add(join(*leads), finish("rubber"))
    solid.emit("cooler_body", col, p)
    fin = Batch(6)
    for shape, name in tower_fin():
        fin.add(shape, finish(name))
    me, rnd = fin.mesh("cooler_fin"), random.Random(4)
    for i in range(count):                                  # stamped and pressed on by hand: no two lie exactly alike
        put(bpy.data.objects.new("cooler_fin", me), col, p, (rnd.gauss(0, 0.05) * MM, rnd.gauss(0, 0.06) * MM, (low + i * pitch + rnd.gauss(0, 0.03)) * MM), (rnd.gauss(0, 0.03), rnd.gauss(0, 0.05), rnd.gauss(0, 0.04)))
    lid = Batch(6)
    for shape, name in tower_top():
        lid.add(shape, finish(name))
    lid.emit("cooler_top", col, p, (0, 0, (low + count * pitch) * MM))
    mount = pivot("cooler_fan", col, p, [a * MM for a in axis], (0, 90, 0))
    frame, rotor = Batch(8), Batch(8)
    for batch, solids in ((frame, fan_frame()), (rotor, fan_rotor())):
        for shape, name in solids:
            batch.add(shape, finish(name))
    frame.emit("fan_frame", col, mount)
    turn = pivot("fan_rotor", col, mount)
    rotor.emit("fan_rotor_mesh", col, turn)
    return p, turn


# --------------------------------------------------------------------------------------------- the experts

def _window_glow(n, l, w, h):
    """Coordinates inside one window, in millimetres: x, y, and how far a point lies outside the window's edge."""
    c, split = n.new("ShaderNodeTexCoord"), n.new("ShaderNodeSeparateXYZ")
    l.new(c.outputs["Object"], split.inputs[0])
    x, y = (_math(n, l, "DIVIDE", split.outputs[i], MM) for i in (0, 1))
    dx, dy = (_math(n, l, "MAXIMUM", _math(n, l, "SUBTRACT", _math(n, l, "ABSOLUTE", v), q / 2), 0.0) for v, q in ((x, w), (y, h)))
    return x, y, _math(n, l, "SQRT", _math(n, l, "ADD", _math(n, l, "MULTIPLY", dx, dx), _math(n, l, "MULTIPLY", dy, dy)))


def cell_window(name, w, h, rows, columns, gain=1.0):
    """The bottom of an expert's window: a memory array, etched so finely that it hardly shows asleep. Awake, its lines
    carry the light. Lit per object, like the kit's cells: obj.color = (r, g, b, power)."""
    def build(n, l, b, m):
        setp(b, base=(0.02, 0.021, 0.023), rough=0.24, metal=0.35)
        x, y, _ = _window_glow(n, l, w, h)
        stripe = lambda v, size, count, wide: _math(n, l, "GREATER_THAN", _math(n, l, "FRACT", _math(n, l, "ADD", _math(n, l, "MULTIPLY", v, count / size), 100.5)), wide)
        spine = lambda v, wide: _math(n, l, "GREATER_THAN", _math(n, l, "ABSOLUTE", v), wide)
        array = _math(n, l, "MULTIPLY", stripe(y, h, rows, 0.32), stripe(x, w, columns, 0.18))
        array = _math(n, l, "MULTIPLY", array, _math(n, l, "MULTIPLY", spine(x, w * 0.028), spine(y, h * 0.022)))
        l.new(_mix(n, l, array, (0.010, 0.0105, 0.012), (0.034, 0.036, 0.040)), b.inputs["Base Color"])
        l.new(_mix(n, l, array, 0.36, 0.20), b.inputs["Roughness"])
        info = n.new("ShaderNodeObjectInfo")
        l.new(info.outputs["Color"], b.inputs["Emission Color"])
        far = _math(n, l, "ADD", _math(n, l, "POWER", _math(n, l, "ABSOLUTE", _math(n, l, "MULTIPLY", x, 2 / w)), 2.6), _math(n, l, "POWER", _math(n, l, "ABSOLUTE", _math(n, l, "MULTIPLY", y, 2 / h)), 2.6))
        shape = _math(n, l, "MULTIPLY", _mix(n, l, array, 0.32, 1.0), _range(n, l, far, 1.25, 0.38, 0.0, 1.5))
        l.new(_math(n, l, "MULTIPLY", _math(n, l, "MULTIPLY", info.outputs["Alpha"], shape), gain), b.inputs["Emission Strength"])
    return material(name, build)


def cell_halo(name, w, h, margin, strength=0.2):
    """Light that has soaked into the package around a window. It only adds light: asleep, it is not there."""
    def build(n, l, b, m):
        _, _, d = _window_glow(n, l, w, h)
        fade = _math(n, l, "POWER", _range(n, l, d, 1.0, 0.0, 0.0, margin), 2.6)
        info, glow_, clear, add = (n.new(k) for k in ("ShaderNodeObjectInfo", "ShaderNodeEmission", "ShaderNodeBsdfTransparent", "ShaderNodeAddShader"))
        l.new(info.outputs["Color"], glow_.inputs["Color"])
        l.new(_math(n, l, "MULTIPLY", _math(n, l, "MULTIPLY", info.outputs["Alpha"], fade), strength), glow_.inputs["Strength"])
        l.new(glow_.outputs[0], add.inputs[0])
        l.new(clear.outputs[0], add.inputs[1])
        l.new(add.outputs[0], next(q for q in n if q.type == "OUTPUT_MATERIAL").inputs["Surface"])
        n.remove(b)
        m.cycles.emission_sampling = "NONE"
    return material(name, build)


def cell(name, w, h, margin, rows, columns, sunk):
    """One expert as a mesh: the window's floor, sunk below the package's face, and the ring its light soaks into."""
    a, b, p, q = w / 2, h / 2, w / 2 + margin, h / 2 + margin
    floor = Shape([(-a, -b, -sunk), (a, -b, -sunk), (a, b, -sunk), (-a, b, -sunk)], [[0, 1, 2, 3]])
    ring = Shape([(-a, -b, 0), (a, -b, 0), (a, b, 0), (-a, b, 0), (-p, -q, 0), (p, -q, 0), (p, q, 0), (-p, q, 0)], [[4, 5, 1, 0], [5, 6, 2, 1], [6, 7, 3, 2], [7, 4, 0, 3]])
    return Batch().add(floor, cell_window(name, w, h, rows, columns)).add(ring, cell_halo(name + "_halo", w, h, margin)).mesh(name)


def cells_on(mesh, col, parent, places, first, into):
    """Hangs one linked cell at each place and files it under its expert's number."""
    for i, (x, y, z) in enumerate(places):
        o = bpy.data.objects.new(f"expert_{first + i:03d}", mesh)
        o.color = (1.0, 0.145, 0.0098, 0.0)
        # Rings of neighbours overlap; a hair of height between them keeps every one of them visible.
        into[first + i] = put(o, col, parent, (x * MM, y * MM, (z + 0.006 + 0.004 * (i % 4 + 4 * (i // 8 % 2))) * MM))


def package(w, h, t, wells=(), marks=(), size=0.9, at=(0.0, 0.0), lift=0.18):
    """A memory package on its solder balls: dark laminate below, moulding above, with a well for each expert."""
    base = block(w, h, 0.22, 0, (0, 0, lift))
    side = softened([(-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2)], 0.12, 1)
    body = plate(side, t, 0.07, wells, (0, 0, lift + 0.22))
    top = lift + 0.22 + t
    gap = turned([(0.2, 0), (0.25, lift / 2), (0.2, lift)], 6)
    balls = [gap.moved((s * (w / 2 - 0.6), y, 0)) for y in np.arange(-h / 2 + 0.8, h / 2 - 0.6, 0.8) for s in (-1, 1)] + [gap.moved((x, s * (h / 2 - 0.6), 0)) for x in np.arange(-w / 2 + 0.8, w / 2 - 0.6, 0.8) for s in (-1, 1)]
    solids = [(base, "substrate"), (body, "mould"), (join(*balls), "tin")]
    if marks:
        solids.append((join(*[lettering(q, size, z=top + 0.004, at=(at[0], at[1] - i * size * 1.5)) for i, q in enumerate(marks)]), "laser"))
    solids.append((turned([(0.32, 0), (0, 0)], 18, (-w / 2 + 0.95, h / 2 - 0.95, top + 0.004)), "laser"))
    return solids, top


def leaf(w, h, t=0.045, c=0.03):
    """A gold contact: a thin raised pad with soft sides, lying on z = 0."""
    a, b = w / 2, h / 2
    ring = [(-1, -1), (1, -1), (1, 1), (-1, 1)]
    verts = [(x * a, y * b, 0) for x, y in ring] + [(x * (a - c), y * (b - c), t) for x, y in ring]
    return Shape(verts, [[4, 5, 6, 7]] + [[i, (i + 1) % 4, 4 + (i + 1) % 4, 4 + i] for i in range(4)], soft=[False] + [True] * 4)


def grid(nx, ny, w, h, dx, dy, x=0.0, y=0.0):
    """Middles of nx by ny windows, row by row from the upper left."""
    return [(x + (i - (nx - 1) / 2) * dx, y + ((ny - 1) / 2 - j) * dy) for j in range(ny) for i in range(nx)]


def well(x, y, w, h):
    return [(x - w / 2, y - h / 2), (x + w / 2, y - h / 2), (x + w / 2, y + h / 2), (x - w / 2, y + h / 2)]


# ------------------------------------------------------------------------------------------ a stick of memory
STICK = (133.35, 31.25, 1.27)
CHIPS = [s * x for s, xs in ((-1, (57.4, 44.4, 31.4, 18.4)), (1, (18.4, 31.4, 44.4, 57.4))) for x in xs]
CHIP_V = 17.2                                               # height of the packages' middle above the module's lower edge
RAM_CELL = (2.3, 2.9)


def stick_outline():
    a, h = STICK[0] / 2, STICK[1]
    arc = lambda cx, cy, r, t0, t1, n: [(cx + r * math.cos(math.radians(t0 + (t1 - t0) * i / n)), cy + r * math.sin(math.radians(t0 + (t1 - t0) * i / n))) for i in range(n + 1)]
    right = [*arc(a, 9.5, 1.25, -90, -270, 10), *arc(a, 17.3, 1.5, -90, -270, 10), *arc(a - 1, h - 1, 1.0, 0, 90, 4)]
    left = [(-x, y) for x, y in reversed(right)]
    pts = [(-a + 0.7, 0), *arc(KEY, 4.4, 0.75, 180, 0, 8), (a - 0.7, 0), (a, 0.7), *right, *left, (-a, 0.7)]
    pts[1:1] = [(KEY - 0.75, 0)]
    i = pts.index((a - 0.7, 0))
    pts[i:i] = [(KEY + 0.75, 0)]
    return [(x, y - h / 2) for x, y in pts]


def stick_side(front):
    """One face of a module: its artwork and its parts, seen from outside, x along the module, y up from its middle."""
    art, b = Art("stick_front" if front else "stick_back", STICK[0], STICK[1], 44), Batch(3)
    f, up = Floor(b, art), lambda v: v - STICK[1] / 2
    face = STICK[2] / 2
    sign = 1 if front else -1                               # the back is seen from behind, so its x runs the other way
    fingers = [u * sign for u in FINGERS]
    for i, u in enumerate(fingers):                         # each contact runs up to its resistor or to a via
        top = 5.6 if min(abs(u - c) for c in CHIPS) < 5.0 else (5.0 if i % 2 else 5.9)
        art.tracks([[(u, up(3.8)), (u, up(top))]], 0.2, 0.12)
        art.rect(art.METAL, u, up(0.2), 0.14, 0.5)
        if top != 5.6:
            art.via(u, up(top), 0.22, clear=False)
    for c in CHIPS:
        near = [u for u in fingers if abs(u - c) < 5.0]
        for i, u in enumerate(near):                        # and from the resistor into the package
            x = c + (i - (len(near) - 1) / 2) * 0.8
            if i % 4 == 2:
                run, y, side = [(u, up(6.7))], 7.0, 1
                while y < 10.2:
                    run += [(u + 0.16 * side, up(y)), (u + 0.16 * side, up(y + 0.22))]
                    y, side = y + 0.34, -side
                run += [(x, up(10.8)), (x, up(12))]
            else:
                run = [(u, up(6.7)), (u, up(9.6 - abs(x - u))), (x, up(9.6)), (x, up(12))]
            art.tracks([run], 0.12, 0.1)
    for s in (-1, 1):                                       # the address bus along the top
        for i in range(7):
            v, out = 27.5 + i * 0.36, 63.5 - i * 0.9
            art.tracks([[(s * (10 + i * 0.7), up(23.5 + 0 * i)), (s * (10 + i * 0.7), up(v - 0.6)), (s * (10.6 + i * 0.7), up(v)), (s * out, up(v)), (s * (out + 0.8), up(v - 0.8)), (s * (out + 0.8), up(24.5))]], 0.14, 0.1)
    art.line(art.COPPER, [(-66, up(4.6)), (-66, up(30.6)), (66, up(30.6)), (66, up(4.6))], 0.25, 0.0)
    for c in CHIPS:
        art.stitch(c, up(24.0), 9, 1, 1.0, 1.0)
        art.frame(c, up(CHIP_V), 10.9, 12.5, 0.12, 1.1)
    # parts
    for i, c in enumerate(CHIPS):
        near = [u for u in fingers if abs(u - c) < 5.0]
        f.put("r0201", [(u, up(6.2), 90) for u in near], face)
        f.rank("c0402", c, up(9.05), 5, 1, 1.9, 1, 90, face)
        f.rank("c0402" if i % 2 else "c0402d", c, up(25.9), 4, 1, 2.4, 1, 90, face)
        art.word(f"U{i + 1 if front else i + 9}", c - 5.0, up(25.9), 0.95, align=-1)
        art.area(art.INK, [(c - 6.1, up(23.4)), (c - 5.7, up(23.0)), (c - 6.5, up(23.0))], 1.0)
    for x in (24.9, 37.9, 50.9):
        for s in (-1, 1):
            f.rank("c0402", s * x, up(CHIP_V), 1, 4, 1, 2.6, 0, face)
    if front:
        f.put("qfn5", [(0, up(20.6), 0)], face)
        f.put("choke3", [(-7.7, up(22.6), 90), (-7.7, up(17.9), 90), (7.7, up(22.6), 90)], face)
        f.put("qfn3", [(7.7, up(17.7), 0)], face)
        f.rank("c0603", 0, up(26.3), 8, 1, 1.9, 1, 90, face)
        f.rank("c0402", -4.35, up(20.6), 1, 3, 1, 1.8, 90, face)
        f.rank("c0402", 4.35, up(20.6), 1, 3, 1, 1.8, 90, face)
        f.rank("r0402", 0, up(15.4), 12, 1, 1.45, 1, 90, face)
        f.rank("c0402", 0, up(12.9), 12, 1, 1.45, 1, 90, face)
        f.rank("c0402d", 5.2, up(9.6), 5, 1, 1.45, 1, 90, face)
        f.rank("r0402", -7.6, up(9.6), 4, 1, 1.45, 1, 90, face)
        art.word("8GB 1RX8", -62.8, up(29.55), 1.05, align=-1)
    else:
        f.rank("c0402", 0, up(13), 12, 1, 1.45, 1, 90, face)
        for x in (-6, 0, 6):
            for sx in (-1, 1):
                art.rect(art.METAL, x + sx * 1.1, up(20), 0.9, 1.7)
            art.frame(x, up(20), 4.4, 3.0, 0.12)
    for sx in (-1, 1):
        art.disc(art.METAL, sx * 62.6, up(6.9), 0.55)
    art.wander(5 if front else 6, 5000, (-65.5, up(5.2), 65.5, up(30.2)), (1, 1, 1, 2, 3), (1.5, 9))
    contact = leaf(0.6, 3.75)
    b.add(contact, finish("gold"), [(u, up(0.45 + 3.75 / 2), face) for u in fingers])
    return art, b


def stick(col):
    """The four parts every stick shares: printed board, front, back, and one cell; plus where the cells sit."""
    front, parts = stick_side(True)
    back, rear = stick_side(False)
    face = STICK[2] / 2
    wells = [well(x, y, *RAM_CELL) for x, y in grid(3, 2, *RAM_CELL, 2.95, 3.55, 0, -1.6)]
    lit, top = package(10.0, 11.6, 0.78, wells, ("D5A16G8", "2447 K4"), 0.95, (0.5, 4.35))
    plain, _ = package(10.0, 11.6, 0.78, (), ("D5A16G8", "2447 K4"), 0.95, (0.5, 4.35))
    y = CHIP_V - STICK[1] / 2
    for batch, solids in ((parts, lit), (rear, plain)):
        for shape, name in solids:
            batch.add(shape, finish(name), [(x, y, face) for x in CHIPS])
    sheet = plate(stick_outline(), STICK[2], 0.16, at=(0, 0, -face), under=0.16)
    board = Batch(1).add(sheet, {SIDE: finish("laminate_edge"), UNDER: laminate(back, back=True), None: laminate(front)})
    places = [(x + cx, y + cy, face + top) for x in CHIPS for cx, cy in grid(3, 2, *RAM_CELL, 2.95, 3.55, 0, -1.6)]
    return board.mesh("stick_board"), parts.mesh("stick_front"), rear.mesh("stick_back"), cell("cell_ram", *RAM_CELL, 0.62, 12, 8, 0.07), places


def memory(col, root, cells):
    board, parts, rear, one, places = stick(col)
    pivots = []
    for s, x in enumerate(SLOTS):
        p = pivot(f"stick_{s + 1}", col, root, (x * MM, SLOT_Y * MM, (SEAT + STICK[1] / 2) * MM))
        frame = pivot(f"stick_{s + 1}_frame", col, p, rot=(90, 0, 90))     # the module's length along Y, its chips facing +X
        put(bpy.data.objects.new("stick_board", board), col, frame)
        put(bpy.data.objects.new("stick_front", parts), col, frame)
        put(bpy.data.objects.new("stick_back", rear), col, frame, rot=(0, 180, 0))
        cells_on(one, col, frame, places, 64 + 48 * s, cells)
        pivots.append(p)
    return pivots


def latches(col, root):
    """The levers of the memory sockets, closed. Turn one about X to open it: +25 degrees at the top end, -25 at the lower."""
    b = Batch()
    for shape, name in memory_latch():
        b.add(shape, finish(name))
    me, out = b.mesh("latch"), []
    for x in SLOTS:
        for s in (1, -1):
            p = pivot("latch", col, root, (x * MM, (SLOT_Y + s * 71.3) * MM, SEAT * MM))
            put(bpy.data.objects.new("latch", me), col, p, rot=(0, 0, 0 if s > 0 else 180))
            out.append(p)
    return out


# ------------------------------------------------------------------------------------------ solid-state drive
FLASH = [-14.8 + 14.65 * i for i in range(4)]
SSD_CELL = (1.2, 1.2)
SSD_PITCH, SSD_LIFT = (1.52, 1.52), 1.5


def drive_outline():
    arc = [(40 + 1.75 * math.cos(math.radians(t)), 1.75 * math.sin(math.radians(t))) for t in range(270, 89, -15)]
    notch = [(-40, 6.72), (-37.1, 6.72), (-36.68, 6.55), (-36.5, 6.12), (-36.68, 5.7), (-37.1, 5.52), (-40, 5.52)]
    return [(-39.7, -9.92), (-36.4, -9.92), (-36.05, -10.2), (-36, -10.7), (-35.7, -11), (39.2, -11), (40, -10.2), *arc, (40, 10.2), (39.2, 11), (-35.7, 11), (-36, 10.7),
            (-36.05, 10.2), (-36.4, 9.92), (-39.7, 9.92), (-40, 9.6), *notch, (-40, -9.6)]


def drive(col, root, cells):
    """The drive, its chips up. Origin on its printed board's upper face, in the middle."""
    art, b = Art("drive", 80, 22, 60), Batch(4)
    f = Floor(b, art)
    pins = [i * 0.5 for i in range(-18, 19) if abs(i * 0.5 - 6.12) > 0.95]
    for i, y in enumerate(pins):
        art.rect(art.METAL, -39.85, y, 0.4, 0.12)
        art.tracks([[(-37.6, y), (-36.7 + 0.35 * (i % 2), y)]], 0.16, 0.1)
        art.via(-36.6 + 0.4 * (i % 2), y, 0.16, clear=False)
    for k in range(4):                                      # four pairs from the contacts to the controller
        y = -7.2 + 3.2 * k
        art.tracks([parallel([(-36.4, y), (-35.6, y), (-34.6, y * 0.72), (-33.5, y * 0.72)], d) for d in (-0.14, 0.14)], 0.13, 0.1)
    for s in (-1, 1):                                       # flash bus, along both edges
        art.tracks([[(-23, s * (3 + i * 0.4)), (-22.4 - 0.06 * i, s * (3.6 + i * 0.4)), (-22.4 - 0.06 * i, s * (7.2 + i * 0.22)), (-21.2, s * (8.4 + i * 0.22)), (35, s * (8.4 + i * 0.22))] for i in range(3)], 0.11, 0.09)
    art.line(art.COPPER, [(39.6, -10.6), (-35.6, -10.6)], 0.2, 0.0)
    art.line(art.COPPER, [(39.6, 10.6), (-35.6, 10.6)], 0.2, 0.0)
    f.rank("c0402", -35.15, -1.9, 1, 9, 1, 1.75, 90)
    f.put("choke3", [(-32.6, 8.75, 0), (-28.6, 8.75, 0)])
    f.put("qfn3", [(-24.4, 8.7, 0)])
    f.put("xtal", [(-32.2, -8.7, 0)])
    f.rank("c0402", -26.4, -8.75, 6, 2, 1.45, 1.8, 90)
    for i, x in enumerate(FLASH):
        f.rank("c0402", x, 9.75, 7, 1, 1.72, 1, 90)
        f.rank("r0402" if i % 2 else "c0402d", x, -9.75, 7, 1, 1.72, 1, 90)
        art.frame(x, 0, 14.4, 17.4, 0.1, 1.2)
    art.disc(art.METAL, 40, 0, 2.75)
    art.word("REV 1.2", -34.8, -10.35, 0.6, align=-1)
    art.wander(9, 3000, (-35.6, -10.4, 37, 10.4), (1, 1, 2), (1, 6))
    gold = finish("gold")
    b.add(leaf(2.5, 0.35), gold, [(-38.4, y, 0) for y in pins])
    # controller under a nickel lid
    base = block(11.4, 12.6, 0.3, 0.02, (0, 0, 0.12))
    lid = plate(softened([(-5.1, -5.7), (5.1, -5.7), (5.1, 5.7), (-5.1, 5.7)], 0.9, 4), 0.85, 0.16, at=(0, 0, 0.4))
    marks = join(*[lettering(q, 1.05, z=1.254, at=(0, 1.8 - 1.7 * i)) for i, q in enumerate(("CT8-K4", "2448 E2", "F1903"))])
    f.add([(base, "substrate"), (lid, "nickel"), (marks, "resistor")], (-28.6, 0.05, 0))
    # four flash packages, 64 windows each
    spots = grid(8, 8, *SSD_CELL, *SSD_PITCH, 0, SSD_LIFT)
    flash, top = package(14, 17, 0.78, [well(x, y, *SSD_CELL) for x, y in spots], ("NF8T23-B4", "2447 K1"), 1.0, (0, -5.6))
    for shape, name in flash:
        b.add(shape, finish(name), [(x, 0, 0) for x in FLASH])
    under = Art("drive_back", 80, 22, 40)
    for y in pins:
        under.rect(under.METAL, 39.85, y, 0.4, 0.12)
    under.disc(under.METAL, -40, 0, 2.75)
    under.wander(4, 4000, (-37, -10.4, 35.6, 10.4), (1, 1, 2, 4), (2, 12))
    b.add(leaf(2.5, 0.35).moved(turn=(180, 0, 0)), gold, [(-38.4, y, -0.8) for y in pins])
    p = pivot("ssd", col, root, (DRIVE[0] * MM, DRIVE[1] * MM, 0.034))
    sheet = plate(drive_outline(), 0.8, 0.1, at=(0, 0, -0.8), under=0.1)
    Batch(1).add(sheet, {SIDE: finish("laminate_edge"), UNDER: laminate(under, back=True), None: laminate(art)}).emit("ssd_board", col, p)
    b.emit("ssd_parts", col, p)
    one = cell("cell_ssd", *SSD_CELL, 0.42, 7, 5, 0.07)
    cells_on(one, col, p, [(x + cx, cy, top) for x in FLASH for cx, cy in spots], 256, cells)
    cover = pivot("ssd_cover", col, root, (DRIVE[0] * MM, DRIVE[1] * MM, 0.053))
    c = Batch(2)
    for shape, name in spreader() + [(block(69, 18, 0.72, 0.1, (5.5, 0, -0.71)), "pad")]:
        c.add(shape, {t: finish(q) for t, q in name.items()} if isinstance(name, dict) else finish(name))
    c.emit("ssd_cover", col, cover)
    return p, cover


def build(col, parent=None):
    root, cells = pivot("board", col, parent), {}
    motherboard(col, root)
    out = {"root": root, "cells": cells, "sticks": memory(col, root, cells), "latches": latches(col, root)}
    out["cooler"], rotor = cooler(col, root)
    out["rotors"] = [rotor]
    out["ssd"], out["ssd_cover"] = drive(col, root, cells)
    out["pcie"] = pivot("pcie", col, root, (PCIE[0] * MM, PCIE[1] * MM, 0.1155))
    return out


if __name__ == "__main__":
    reset()
    build(collection("board"))
    stats()
