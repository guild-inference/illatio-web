"""The processor: a package with a bare silicon die of 512 cells, 32 x 16. The star of the macro leg.

Local frame: the package lies on z = 0, +Z up, X along its long side. Cell i sits in column i % 32, row i // 32, row 0 at +Y.
Light a cell with obj.color = (r, g, b, power). Every map is drawn here with numpy and kept in film-work/die/textures.
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from kit import *
from kit import _bump, _coords, _finish, _noise
import struct
import zlib

HOME = os.path.join(WORK, "die")
MAPS = drawn_by(__file__)

# ------------------------------------------------------------------------------------- small numpy tools

def save_png(path, a):
    """a: float array (rows from the bottom up, columns, 3 or 4 channels) in 0..1, saved as plain 8-bit data."""
    a = (np.clip(a[::-1], 0, 1) * 255 + 0.5).astype(np.uint8)
    h, w, c = a.shape
    raw = np.concatenate([np.zeros((h, 1), np.uint8), a.reshape(h, w * c)], axis=1).tobytes()
    chunk = lambda k, d: struct.pack(">I", len(d)) + k + d + struct.pack(">I", zlib.crc32(k + d))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".part", "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, {3: 2, 4: 6}[c], 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw, 4)) + chunk(b"IEND", b""))
    os.replace(path + ".part", path)


def blur(a, r):
    """Three box blurs: close to a Gaussian. Edges repeat."""
    a = a.astype(np.float64)
    for _ in range(3):
        for ax in (0, 1):
            p = np.cumsum(np.pad(a, [(r + 1, r) if i == ax else (0, 0) for i in (0, 1)], mode="edge"), axis=ax)
            n = p.shape[ax]
            a = (np.take(p, np.arange(2 * r + 1, n), axis=ax) - np.take(p, np.arange(0, n - 2 * r - 1), axis=ax)) / (2 * r + 1)
    return a.astype(np.float32)


def cloud(rng, h, w, r):
    """Soft random field in 0..1 with features about r pixels wide."""
    k = max(2, r // 2)
    small = rng.random((h // k + 3, w // k + 3))
    a = blur(np.repeat(np.repeat(small, k, 0), k, 1)[:h, :w], r // 2)
    return (a - a.min()) / (a.max() - a.min())


# ------------------------------------------------------------------------------- the floorplan of a cell
T = 1024                        # pixels across one cell: about a micron each
FILM_NM = 320.0
GRAPHITE, BRONZE, STEEL = 0.03, 0.17, 0.51    # film codes, in parts of FILM_NM of oxide, seen at the macro camera's angle
HOT = 4.0                       # the strongest light a map can hold


def encode(light):
    return np.clip(light / HOT, 0, 1) ** (1 / 2.2)


class Plan:
    """A piece of layout: maps for the shader, and the blocks that stand up as real relief."""

    def __init__(self, seed, w=T, h=T):
        self.r = np.random.default_rng(seed)
        new = lambda v: np.full((h, w), v, np.float32)
        self.w, self.h = w, h
        self.high, self.film, self.rough, self.tone = new(0.0), new(GRAPHITE), new(0.40), new(0.08)
        self.emit, self.metal = new(0.0), new(0.0)
        self.blocks = []        # (x0, y0, x1, y1, bottom, top, chamfer): pixels, and microns for the heights

    def put(self, x0, y0, x1, y1, **maps):
        s = np.s_[max(0, int(y0)):int(y1), max(0, int(x0)):int(x1)]
        for k, v in maps.items():
            getattr(self, k)[s] = v

    def block(self, x0, y0, x1, y1, bottom, top, chamfer=2.0):
        self.blocks.append((x0, y0, x1, y1, bottom, top, chamfer))

    def bar(self, x0, y0, x1, y1, bottom, top, tone=0.55, rough=0.24, relief=True):
        """A run of bare metal."""
        self.put(x0, y0, x1, y1, metal=1.0, tone=tone, rough=rough, emit=0.0, high=0.6)
        if relief:
            self.block(x0, y0, x1, y1, bottom, top, 1.2)

    def moat(self, x0, y0, x1, y1, glow=0.5):
        """The channel around the blocks, where the light underneath shows."""
        self.put(x0, y0, x1, y1, tone=0.045, film=GRAPHITE, rough=0.42, high=0.0, metal=0.0, emit=glow)

    def bank(self, x0, y0, x1, y1, bottom, top, side=1, tone=0.42, film=BRONZE, heat=1.0, foot="low", split=0.5):
        """A memory macro: word lines across, a strap every few of them, a strip of word-line drivers somewhere in the
        middle, sense amplifiers along the lower or upper edge. Light enters from the side that faces the spine."""
        r = self.r
        x0, y0, x1, y1 = (int(v) for v in (x0, y0, x1, y1))
        W, H = x1 - x0, y1 - y0
        self.put(x0, y0, x1, y1, tone=0.50, film=film, rough=0.30, high=0.2, emit=0.03, metal=0.0)
        self.block(x0, y0, x1, y1, bottom, top, 2.5)
        toe = 15 if H > 90 else 8
        X0, X1 = x0 + 4, x1 - 4
        Y0, Y1 = (y0 + toe, y1 - 4) if foot == "low" else (y0 + 4, y1 - toe)
        w, h = X1 - X0, Y1 - Y0
        yy, xx = np.arange(h)[:, None], np.arange(w)[None, :]
        step = 34
        group = yy // step
        tones = r.normal(0, 0.040, h // step + 2)[group]
        films = r.normal(0, 0.006, h // step + 2)[group]
        word, strap = (yy % 6) < 3, (yy % step) >= step - 3
        cut = (xx % 58) >= 56
        half = np.where(xx < w * split, 0.0, 0.025)
        s = np.s_[Y0:Y1, X0:X1]
        self.tone[s] = np.where(strap, tone * 1.45, np.where(cut, tone * 0.55, tone + half + tones + 0.08 * word - 0.05 * ((xx % 4) < 2)))
        self.film[s] = film + films + 0.3 * half
        self.rough[s] = np.where(strap, 0.24, 0.26 + 0.6 * np.abs(tones))
        self.high[s] = np.where(strap, 0.75, 0.25 + 0.3 * word) * np.where(cut, 0.5, 1)
        # Asleep nothing of this shows. Awake, light runs along the word lines, away from the drivers.
        n = h // 6 + 2
        line = 0.10 + 0.95 * r.random(n) ** 3.5
        line = np.where(r.random(n) < 0.05, 2.0, line)[yy // 6]
        away = (w - xx if side > 0 else xx) / 300.0
        bits = r.random((n, w // 19 + 2))[yy // 6, xx // 19]
        self.emit[s] = np.where(strap | cut, 0.02, np.where(word, line * (0.25 + 0.75 * np.exp(-away)) * (0.5 + 0.5 * (bits > 0.35)), 0.07)) * heat
        if W > 110:                                             # word-line drivers
            c = int(X0 + w * split)
            q = np.s_[Y0:Y1, c - 5:c + 5]
            tick = ((yy % 12) < 7)
            self.tone[q], self.film[q], self.high[q] = np.where(tick, 0.42, 0.06), STEEL, np.where(tick, 0.6, 0.0)
            self.emit[q] = np.where(tick, 0.04, 1.1) * heat
        a = np.s_[y0 + 2:y0 + toe - 3, X0:X1] if foot == "low" else np.s_[y1 - toe + 3:y1 - 2, X0:X1]
        tick = (np.arange(w)[None, :] % 9) < 5
        self.tone[a], self.film[a], self.high[a] = np.where(tick, 0.55, 0.10), STEEL, np.where(tick, 0.7, 0.0)
        self.emit[a] = np.where(tick, 0.04, 0.8) * heat

    def logic(self, x0, y0, x1, y1, bottom=None, top=None, tone=0.24, heat=1.0):
        """Placed and routed gates: rows of small cells, denser in some places than in others, with wires over them."""
        r = self.r
        x0, y0, x1, y1 = (int(v) for v in (x0, y0, x1, y1))
        w, h = x1 - x0, y1 - y0
        if top:
            self.block(x0, y0, x1, y1, bottom, top, 2.0)
        pitch = 9
        gate = np.zeros((h, w), np.float32)
        for j in range(0, h, pitch):
            edges = np.cumsum(r.integers(3, 19, w // 7 + 4))
            v = r.random(len(edges) + 1)
            gate[j:j + pitch - 2] = v[np.searchsorted(edges, np.arange(w), side="right")]
            gate[j + pitch - 2:j + pitch] = -1
        crowd, tint, live = cloud(r, h, w, 80), cloud(r, h, w, 120), cloud(r, h, w, 60)
        s = np.s_[y0:y1, x0:x1]
        rail = gate < 0
        g = np.where(rail, 0.0, gate)
        self.tone[s] = np.where(rail, tone * 1.2, tone * (0.40 + 1.15 * g ** 2)) * (0.45 + 1.1 * crowd)
        self.film[s] = STEEL - 0.045 + 0.09 * tint
        self.rough[s] = 0.32 + 0.14 * g
        self.high[s] = np.where(rail, 0.35, 0.55 * g)
        self.metal[s] = 0
        self.emit[s] = np.where(rail, 0.02, np.where(g > 0.82, 0.25 + 6.0 * (g - 0.82), 0.05)) * (0.12 + 1.2 * live ** 1.6) * heat
        for _ in range(int(w * h / 1300)):             # upper-metal wires, thickest where the logic is crowded
            x, y = int(r.integers(2, max(3, w - 8))), int(r.integers(2, max(3, h - 8)))
            if r.random() > crowd[y, x] * 1.25:
                continue
            n = int(r.integers(16, 130))
            q = np.s_[y0 + y:min(y1 - 1, y0 + y + 2), x0 + x:min(x1 - 1, x0 + x + n)] if r.random() < 0.62 else np.s_[y0 + y:min(y1 - 1, y0 + y + n), x0 + x:min(x1 - 1, x0 + x + 2)]
            self.tone[q], self.high[q] = 0.50, 0.9
            self.emit[q] = (0.25 + 2.2 * r.random() ** 2.5) * (0.2 + 0.9 * live[y, x]) * heat

    def matrix(self, x0, y0, x1, y1, nx, ny, bottom, top):
        """The arithmetic: a grid of small identical units with wires between them."""
        r = self.r
        self.moat(x0, y0, x1, y1, 0.32)
        px, py = (x1 - x0) / nx, (y1 - y0) / ny
        for i in range(nx):
            for j in range(ny):
                u0, v0, u1, v1 = int(x0 + i * px + 3), int(y0 + j * py + 3), int(x0 + (i + 1) * px - 3), int(y0 + (j + 1) * py - 3)
                on = 0.15 + 1.0 * r.random() ** 2
                self.put(u0, v0, u1, v1, tone=0.34 + 0.05 * r.random(), film=STEEL - 0.03 + 0.03 * r.random(), rough=0.27, high=0.5, emit=0.05)
                self.block(u0, v0, u1, v1, bottom, top, 1.5)
                um, vm = (u0 + u1) // 2, (v0 + v1) // 2
                self.put(u0 + 4, v0 + 4, um - 2, v1 - 4, tone=0.22, film=BRONZE, high=0.35, emit=on * 0.5)
                for v in range(v0 + 5, v1 - 5, 5):
                    self.put(um + 1, v, u1 - 4, v + 3, tone=0.46, film=STEEL, high=0.8, emit=on * (0.4 + 1.3 * r.random()))
                self.put(um - 1, v0 + 3, um + 1, v1 - 3, tone=0.05, high=0.0, emit=2.2 * on)

    def maps(self):
        """Two RGBA images: relief, film, roughness, tone; and light, scattered light, bare metal, cover."""
        soft = 0.55 * blur(self.emit, 8) + 0.45 * blur(self.emit, 32)
        return np.dstack([self.high, self.film, self.rough, self.tone]), np.dstack([encode(self.emit), encode(soft), self.metal, blur(self.metal, 1)])


def cell_plan(seed):
    """Every cell is the same machine: a large memory, a spine of drivers, a smaller memory with its tags, a block of
    arithmetic, a sea of logic with register files standing in it, and a bus along one edge. Seeds change only the detail."""
    p = Plan(seed)
    r = p.r
    j = lambda a: int(r.integers(-a, a + 1))
    p.moat(0, 0, T, T, 0.30)
    end, bus = T - 14, 116
    ax, ay = 560 + j(12), 420 + j(14)               # lower right corner of the big memory
    bx = ax + 70
    my, by = ay + 12, 652 + j(14)                    # the arithmetic, the small memory above it
    p.logic(14, bus + 12, bx - 8, ay - 12, 5, 8)
    p.logic(bx, bus + 12, end, my - 12, 5, 8, tone=0.27)

    # Big memory: two columns of four macros, stacked in mirrored pairs that share a channel.
    mid = 14 + (ax - 14) * 0.5
    tall = (end - ay) / 4
    p.moat(9, ay - 6, ax + 6, end + 5, 0.55)
    for k in range(4):
        lo, hi = ay + k * tall + (7 if k == 2 else 2), ay + (k + 1) * tall - (7 if k == 1 else 2)
        for u, v in ((14, mid - 4), (mid + 4, ax)):
            p.bank(u, lo, v, hi, 5, 13, 1, tone=0.40 + 0.015 * j(2), film=BRONZE + 0.004 * j(3), foot="low" if k % 2 else "high", split=0.5 + 0.0 * k)

    # Spine: drivers, two rails with the light between them, drivers.
    p.moat(ax + 6, ay - 6, bx - 5, end + 5, 1.0)
    for k, y in enumerate(range(ay + 2, end - 9, 14)):
        for u, v in ((ax + 9, ax + 24), (bx - 24, bx - 9)):
            p.put(u, y, v, y + 9, tone=0.40, film=STEEL, rough=0.28, high=0.6, emit=0.04)
            if k % 2 == 0:
                p.block(u, y, v, y + 9, 5, 12, 1.5)
    p.put(ax + 32, ay, bx - 32, end, emit=3.4)
    for u in (ax + 27, bx - 32):
        p.bar(u, ay - 4, u + 5, end, 5, 15)

    # Small memory and its tags.
    cut = end - 88
    p.moat(bx - 5, by - 6, end + 5, end + 5, 0.55)
    rows = np.linspace(by, end, 3)
    for k in range(2):
        p.bank(bx, rows[k] + 2, cut - 4, rows[k + 1] - 2, 5, 13, -1, tone=0.36, film=BRONZE - 0.035, foot="low" if k else "high", split=0.42)
    rows = np.linspace(by, end, 6)
    for k in range(5):
        p.bank(cut + 4, rows[k] + 2, end, rows[k + 1] - 3, 5, 11, -1, tone=0.30, film=GRAPHITE + 0.02, heat=0.6)

    p.matrix(bx, my, end, by - 14, 9, 5, 5, 12)

    # Register files stand in ranks against the edges of the logic, never loose in the middle of it.
    def rank(x, y, w, h, nx, ny, film, tone):
        p.moat(x - 6, y - 6, x + nx * (w + 5) + 1, y + ny * (h + 5) + 1, 0.45)
        for a in range(nx):
            for b in range(ny):
                p.bank(x + a * (w + 5), y + b * (h + 5), x + a * (w + 5) + w, y + b * (h + 5) + h, 5, 12, 1, tone=tone, film=film, foot="low" if b % 2 else "high")
    style = int(r.integers(0, 4))
    if style == 0:
        rank(20, bus + 18, 104, 58, 2, 2, GRAPHITE + 0.02, 0.34)
        rank(ax - 150, ay - 82, 62, 58, 3, 1, STEEL - 0.03, 0.30)
        rank(end - 84, bus + 18, 78, 46, 1, 4, BRONZE - 0.03, 0.34)
    elif style == 1:
        rank(20, ay - 84, 88, 60, 4, 1, BRONZE - 0.02, 0.34)
        rank(ax - 118, bus + 18, 82, 50, 2, 1, GRAPHITE + 0.02, 0.32)
        rank(bx + 6, bus + 18, 70, 72, 4, 1, GRAPHITE + 0.03, 0.34)
    elif style == 2:
        rank(20, bus + 18, 70, 92, 3, 1, STEEL - 0.02, 0.30)
        rank(ax - 96, bus + 60, 100, 38, 1, 4, BRONZE - 0.03, 0.34)
        rank(end - 122, my - 84, 116, 56, 1, 1, GRAPHITE + 0.02, 0.33)
    else:
        rank(20, bus + 18, 130, 70, 1, 3, GRAPHITE + 0.03, 0.34)
        rank(ax - 180, ay - 70, 56, 48, 4, 1, BRONZE - 0.02, 0.32)
        rank(end - 170, bus + 18, 80, 60, 2, 2, STEEL - 0.03, 0.31)

    # The bus: two broad rails, thin lines between them, broken by repeaters. Light stands in the gaps.
    p.moat(0, 8, T, bus + 6, 1.5)
    p.bar(0, 16, T, 28, 5, 16, tone=0.55)
    p.bar(0, 94, T, 108, 5, 16, tone=0.55)
    for k, y in enumerate((40, 51, 62, 73)):
        x = 0
        while x < T:
            n = int(r.integers(150, 420))
            p.bar(x, y, min(T, x + n), y + 5, 5, 11, tone=0.40, rough=0.28)
            x += n + int(r.integers(6, 30))
    for x in range(70 + j(20), T - 60, 172):
        p.put(x, 34, x + 30, 88, tone=0.24, film=STEEL, rough=0.3, high=0.4, metal=0, emit=0.05)
        p.block(x, 34, x + 30, 88, 5, 15, 2)
        p.put(x + 6, 40, x + 24, 82, tone=0.16, film=BRONZE, high=0.2)
    return p


def die_maps(count=8):
    """The atlas of cell plans, 4 x 2 tiles, drawn once and kept on disk with the relief that belongs to it."""
    paths = [os.path.join(MAPS, f"cell_{k}.png") for k in ("form", "light")]
    relief = os.path.join(MAPS, "cell_relief.npz")
    if not all(os.path.exists(p) for p in paths + [relief]):
        plans = [cell_plan(100 + i) for i in range(count)]
        tiles = [p.maps() for p in plans]
        for k in (0, 1):
            save_png(paths[k], np.vstack([np.hstack([tiles[row * 4 + c][k] for c in range(4)]) for row in range(count // 4)]))
        np.savez(relief, **{f"b{i}": np.array(p.blocks, np.float32) for i, p in enumerate(plans)})
    with np.load(relief) as f:
        return [f[f"b{i}"] for i in range(count)], paths


# ----------------------------------------------------------------------------------------- strips and laminate
SW, SH, BH = 1125, 205, 300     # one length of a wide channel or of the rim in microns, and their widths


def spine_plan(seed):
    """A length of the wide channel between two blocks of 64 cells: buses down the middle, queues and repeaters beside them."""
    p = Plan(seed, SW, SH)
    r = p.r
    p.moat(0, 0, SW, SH, 0)
    p.logic(0, 4, SW, 46, tone=0.22)
    p.logic(0, 159, SW, 201, tone=0.22)
    x = int(r.integers(10, 60))
    while x < SW - 130:
        w = int(r.choice([60, 90, 120]))
        for y in (6, 161):
            if r.random() < 0.7:
                p.moat(x - 4, y - 2, x + w + 4, y + 40, 0)
                p.bank(x, y, x + w, y + 38, 0, 9, tone=0.36, film=GRAPHITE + 0.03 * r.random())
        x += w + int(r.integers(14, 80))
    return p


def border_plan(seed):
    """The rim of the die from its sawn edge inwards: scribe line, seal ring, bond pads with probe marks, their drivers, a supply rail."""
    p = Plan(seed, SW, BH)
    r = p.r
    p.put(0, 0, SW, BH, tone=0.10, film=GRAPHITE, rough=0.45, high=0.0)
    for x in range(int(r.integers(0, 200)), SW, 260):          # what the saw left of the test structures
        for k in range(int(r.integers(2, 6))):
            p.put(x + k * 16, 6, x + k * 16 + 10, 20, tone=0.45, film=STEEL, high=0.5)
    pitch = 112.5
    for k in range(10):
        x = int(k * pitch) + 18
        p.put(x - 5, 83, x + 80, 168, tone=0.20, film=STEEL, rough=0.3, high=0.5)
        p.put(x, 88, x + 75, 163, tone=0.78, metal=1, rough=0.34, high=0.2)
        cx, cy, n = x + 37 + int(r.integers(-10, 11)), 122 + int(r.integers(-8, 9)), int(r.integers(16, 26))
        p.put(cx - 4, cy - n, cx + 5, cy + n, tone=0.42, rough=0.55, high=0.0)
        p.put(cx - 6, cy + n - 3, cx + 7, cy + n + 4, tone=0.95, rough=0.4, high=0.9)
        for u in range(x - 8, x + 84, 7):                      # the driver under each pad: long fingers
            p.put(u, 176, u + 4, 232, tone=0.44, film=STEEL + 0.05, rough=0.3, high=0.6)
        p.put(x - 12, 200, x + 86, 205, tone=0.6, metal=1, high=0.9)
    p.logic(0, 238, SW, 262, tone=0.26)
    return p


def strip_maps():
    """Spine and border lengths stacked in one atlas, eight rows of 300 pixels, SW wide."""
    path = os.path.join(MAPS, "strips.png")
    if not os.path.exists(path):
        rows = []
        for p in [spine_plan(300 + i) for i in range(4)] + [border_plan(400 + i) for i in range(4)]:
            a = np.dstack([p.high, p.film, p.rough, p.tone])
            rows.append(np.pad(a, ((0, 300 - a.shape[0]), (0, 0), (0, 0)), mode="edge"))
        save_png(path, np.vstack(rows))
        metal = [np.pad(p.metal, ((0, 300 - p.metal.shape[0]), (0, 0)), mode="edge") for p in [spine_plan(300 + i) for i in range(4)] + [border_plan(400 + i) for i in range(4)]]
        m = np.vstack(metal)
        save_png(path.replace("strips", "strips_metal"), np.dstack([m, m, m]))
    return path


def laminate_map():
    """The package's top layer: fine traces fanning out of the silicon to their vias, copper pours, test pads."""
    path = os.path.join(MAPS, "laminate.png")
    if os.path.exists(path):
        return path
    W, H = 4000, 3360                                          # 80 pixels per millimetre
    rng = np.random.default_rng(7)
    a = np.zeros((H, W), np.float32)
    used = np.zeros((H, W), bool)
    K = 80
    px = lambda x, y: (int(round((x + 25) * K)), int(round((y + 21) * K)))

    def dot(x, y, r, v, hole=0.0):
        x, y = int(x), int(y)
        yy, xx = np.ogrid[-r - 1:r + 2, -r - 1:r + 2]
        d = np.sqrt(xx * xx + yy * yy)
        if r + 2 < x < W - r - 3 and r + 2 < y < H - r - 3:
            q = a[y - r - 1:y + r + 2, x - r - 1:x + r + 2]
            q[d <= r + 0.4] = v
            if hole:
                q[d <= r * hole] = 0.12

    def run(pts, r=1, v=0.75):
        for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
            n = int(max(abs(x1 - x0), abs(y1 - y0))) + 1
            xs, ys = np.linspace(x0, x1, n).round().astype(int), np.linspace(y0, y1, n).round().astype(int)
            for o in range(-r, r + 1):
                for q in range(-r, r + 1):
                    a[np.clip(ys + o, 0, H - 1), np.clip(xs + q, 0, W - 1)] = v

    # Fan-out: bundles leave each side of the die, step sideways at 45 degrees, and end in rows of vias.
    for side, half, depth in (("n", 17.6, 11.4), ("s", 17.6, 11.4), ("e", 8.6, 6.2), ("w", 8.6, 6.2)):
        t = -half
        while t < half - 0.4:
            lanes = int(rng.integers(6, 17))
            pitch = 0.0875
            wide = lanes * pitch
            if t + wide > half:
                break
            mid = (t + wide / 2) / half
            first, slide = 0.9 + 1.2 * rng.random(), mid * (1.0 + 3.4 * abs(mid)) * (depth / 11.4)
            stop = first + abs(slide) + 1.0 + (depth - first - abs(slide) - 1.6) * (0.25 + 0.75 * rng.random())
            for k in range(lanes):
                u = t + (k + 0.5) * pitch
                lead = (k if slide < 0 else lanes - 1 - k) * pitch * 0.414
                end = stop + (k % 3) * 0.26
                path_ = [(u, 0.0), (u, first + lead), (u + slide, first + lead + abs(slide)), (u + slide, end)]
                pts = []
                for q, d in path_:
                    x, y = {"n": (q, 9 + d), "s": (q, -9 - d), "e": (18 + d, q), "w": (-18 - d, q)}[side]
                    pts.append(px(x, y))
                run(pts)
                dot(*pts[-1], 6, 0.95, 0.42)
            t += wide + float(rng.choice([0.14, 0.2, 0.45]))
    used |= blur((a > 0).astype(np.float32), 7) > 0.004
    # Ground pour wherever nothing runs, with stitching vias on a regular grid.
    pour = ~used
    a[pour] = 0.45
    for y in range(40, H, 62):
        for x in range(40, W, 62):
            if pour[max(0, y - 9):y + 10, max(0, x - 9):x + 10].all():
                dot(x, y, 5, 0.85, 0.42)
    # Bare gold: the pin-one triangle, two fiducials, a row of test pads, each in its own opening in the mask.
    metal = np.zeros((H, W), np.float32)
    yy, xx = np.mgrid[:H, :W]
    x, y = px(-19.6, 15.5)
    metal[(xx - x > -44) & (yy - y < 44) & (yy - y > xx - x)] = 1
    pads = [(19.4, 15.4, 0.42), (-19.4, -15.4, 0.42)] + [(9.5 + 0.9 * i, -15.6, 0.24) for i in range(8)] + [(-15.6 + 0.9 * i, 15.6, 0.24) for i in range(5)]
    for x, y, r in pads:
        (cx, cy), r = px(x, y), r * K
        d = np.hypot(xx[cy - 80:cy + 80, cx - 80:cx + 80] - cx, yy[cy - 80:cy + 80, cx - 80:cx + 80] - cy)
        a[cy - 80:cy + 80, cx - 80:cx + 80][d < r + 9] = 0.0
        metal[cy - 80:cy + 80, cx - 80:cx + 80][d < r] = 1
    # Resin that bled out of the underfill leaves the mask a little glossier around the silicon.
    ex, ey = np.maximum(np.abs(xx / K - 25) - 18.3, 0), np.maximum(np.abs(yy / K - 21) - 9.3, 0)
    bleed = np.clip(1.6 - np.hypot(ex, ey) + 0.7 * (cloud(rng, H, W, 120) - 0.5), 0, 1)
    grain = np.clip(0.25 + 0.6 * cloud(rng, H, W, 90) - 0.25 * bleed, 0, 1)
    save_png(path, np.dstack([a, metal, grain]))
    return path


# ------------------------------------------------------------------------------------------------ materials

def _math(n, l, op, a, b, clamp=False):
    m = n.new("ShaderNodeMath")
    m.operation, m.use_clamp = op, clamp
    for i, v in enumerate((a, b)):
        if isinstance(v, (int, float)):
            m.inputs[i].default_value = v
        elif v is not None:
            l.new(v, m.inputs[i])
    return m.outputs[0]


def _image(n, l, path, uv):
    t = n.new("ShaderNodeTexImage")
    t.image = bpy.data.images.load(path, check_existing=True)
    t.image.colorspace_settings.name = "Non-Color"
    t.image.alpha_mode = "CHANNEL_PACKED"
    t.extension = "EXTEND"
    l.new(uv, t.inputs["Vector"])
    s = n.new("ShaderNodeSeparateColor")
    l.new(t.outputs["Color"], s.inputs[0])
    return s.outputs[0], s.outputs[1], s.outputs[2], t.outputs["Alpha"]


def _tint(n, l, value, dark, light):
    x = n.new("ShaderNodeMix")
    x.data_type = "RGBA"
    x.inputs["A"].default_value, x.inputs["B"].default_value = (*dark, 1), (*light, 1)
    l.new(value, x.inputs["Factor"])
    return x.outputs["Result"]


def _own(n, name):
    """A number carried by the object itself."""
    t = n.new("ShaderNodeAttribute")
    t.attribute_type, t.attribute_name = "OBJECT", name
    return t.outputs["Fac"]


def layered(n, l, b, high, film, rough, tone, metal, drift=None, relief=0.55):
    """Silicon under oxide: dark reflective layers coloured by the thickness of a film, and bare metal on top."""
    setp(b, metal=1, film_ior=1.46, spec=0.5, coat=0.22, coat_rough=0.06)
    base = _tint(n, l, tone, (0.004, 0.004, 0.0042), (0.74, 0.72, 0.69))
    l.new(base, b.inputs["Base Color"])
    nm = _math(n, l, "MULTIPLY", film, FILM_NM)
    if drift is not None:                                       # the oxide is a few per cent thicker here and there
        nm = _math(n, l, "MULTIPLY", nm, _math(n, l, "ADD", drift, 1.0))
    l.new(_math(n, l, "MULTIPLY", nm, _math(n, l, "SUBTRACT", 1.0, metal)), b.inputs["Thin Film Thickness"])
    l.new(rough, b.inputs["Roughness"])
    _bump(n, l, b, high, relief, 3e-5)


def cell_skin(paths):
    """The silicon of one cell. Light comes from the channels, word lines and wires drawn in its map; bare metal covers it."""
    def build(n, l, b, m):
        uv = n.new("ShaderNodeUVMap").outputs[0]
        high, film, rough, tone = _image(n, l, paths[0], uv)
        light, soft, metal, cover = _image(n, l, paths[1], uv)
        layered(n, l, b, high, film, rough, tone, metal, _own(n, "drift"))
        info = n.new("ShaderNodeObjectInfo")
        linear = lambda v: _math(n, l, "MULTIPLY", _math(n, l, "POWER", v, 2.2), HOT)
        e = _math(n, l, "ADD", linear(light), _math(n, l, "MULTIPLY", linear(soft), 0.35))
        e = _math(n, l, "MULTIPLY", e, _math(n, l, "SUBTRACT", 1.0, cover))
        l.new(_math(n, l, "MULTIPLY", e, info.outputs["Alpha"]), b.inputs["Emission Strength"])
        hot = n.new("ShaderNodeGamma")                          # the hottest lines lean towards yellow, as glowing things do
        l.new(info.outputs["Color"], hot.inputs[0])
        l.new(_math(n, l, "SUBTRACT", 1.0, _math(n, l, "MULTIPLY", light, 0.38)), hot.inputs[1])
        l.new(hot.outputs[0], b.inputs["Emission Color"])
        m.cycles.emission_sampling = "NONE"
    return material("die_cell", build)


def spill_skin():
    """The light a cell throws sideways. Four walls that no camera sees, standing on the cell's rim, brightest at the foot."""
    def build(n, l, b, m):
        uv, sep = n.new("ShaderNodeUVMap"), n.new("ShaderNodeSeparateXYZ")
        l.new(uv.outputs[0], sep.inputs[0])
        info, path, geo = n.new("ShaderNodeObjectInfo"), n.new("ShaderNodeLightPath"), n.new("ShaderNodeNewGeometry")
        up = _math(n, l, "SUBTRACT", 1.0, sep.outputs[1])
        fall = _math(n, l, "ADD", _math(n, l, "MULTIPLY", _math(n, l, "POWER", up, 6.0), 2.4), _math(n, l, "MULTIPLY", up, 0.22))
        # A cell is far too small to light a capacitor by rights. Things further off than its neighbours get more than their
        # share, but only beside the silicon, which lies below the cell's foot. In the polish of the silicon itself that would
        # be a row of orange smears under every lit cell.
        reach = _math(n, l, "MULTIPLY", _math(n, l, "SUBTRACT", path.outputs["Ray Length"], 1.2 * MM), 1 / (2.0 * MM), True)
        way, goal, local, height = (n.new("ShaderNode" + t) for t in ("VectorMath", "VectorMath", "VectorTransform", "SeparateXYZ"))
        way.operation = "SCALE"
        l.new(geo.outputs["Incoming"], way.inputs[0])
        l.new(path.outputs["Ray Length"], way.inputs["Scale"])
        l.new(geo.outputs["Position"], goal.inputs[0])
        l.new(way.outputs[0], goal.inputs[1])
        local.vector_type, local.convert_from, local.convert_to = "POINT", "WORLD", "OBJECT"
        l.new(goal.outputs[0], local.inputs[0])
        l.new(local.outputs[0], height.inputs[0])
        reach = _math(n, l, "MULTIPLY", reach, _math(n, l, "LESS_THAN", height.outputs[2], -0.05 * MM))
        fall = _math(n, l, "ADD", fall, _math(n, l, "MULTIPLY", reach, SPILL_FAR))
        direct = _math(n, l, "MAXIMUM", path.outputs["Is Camera Ray"], path.outputs["Is Transmission Ray"])
        seen = _math(n, l, "MULTIPLY", _math(n, l, "SUBTRACT", 1.0, direct), _math(n, l, "SUBTRACT", 1.0, geo.outputs["Backfacing"]))
        e = n.new("ShaderNodeEmission")
        l.new(info.outputs["Color"], e.inputs[0])
        l.new(_math(n, l, "MULTIPLY", _math(n, l, "MULTIPLY", _math(n, l, "MULTIPLY", fall, seen), info.outputs["Alpha"]), SPILL), e.inputs[1])
        clear, add = n.new("ShaderNodeBsdfTransparent"), n.new("ShaderNodeAddShader")
        l.new(e.outputs[0], add.inputs[0])
        l.new(clear.outputs[0], add.inputs[1])
        l.new(add.outputs[0], next(x for x in n if x.type == "OUTPUT_MATERIAL").inputs["Surface"])
        n.remove(b)
        m.cycles.emission_sampling = "FRONT"
    return material("die_spill", build)


SPILL, SPILL_FAR, SPILL_TALL = 1.0, 11.0, 0.6 * MM


def strip_skin():
    def build(n, l, b, m):
        uv = n.new("ShaderNodeUVMap").outputs[0]
        path = strip_maps()
        high, film, rough, tone = _image(n, l, path, uv)
        metal = _image(n, l, path.replace("strips", "strips_metal"), uv)[0]
        layered(n, l, b, high, film, rough, tone, metal)
    return material("die_strip", build)


def rail_metal():
    """Thick top metal: the straps and buses that run over the whole die."""
    def build(n, l, b, m):
        setp(b, base=(0.50, 0.46, 0.41), metal=1, rough=0.26)
        wear(n, l, b, 0.27, 0.08, 14)
    return material("die_rail", build)


def silicon():
    """Sawn silicon: dark grey metal sheen with faint vertical saw marks."""
    def build(n, l, b, m):
        setp(b, base=(0.27, 0.275, 0.285), metal=1, rough=0.48)
        wear(n, l, b, 0.48, 0.1, 10)
        _bump(n, l, b, _noise(n, l, _coords(n, l, (900, 900, 14)), 1, 3), 0.25, 0.0004)
    return material("die_silicon", build)


def underfill():
    def build(n, l, b, m):
        setp(b, base=(0.010, 0.0105, 0.012), rough=0.30, spec=0.5)
        v = wear(n, l, b, 0.32, 0.1, 9)
        _bump(n, l, b, _noise(n, l, v, 60, 4), 0.12, 0.002)
    return material("die_underfill", build)


def laminate():
    """Dark solder mask over fine copper, bare gold where it is open."""
    def build(n, l, b, m):
        c = n.new("ShaderNodeTexCoord")
        trace, gold, grain, _ = _image(n, l, laminate_map(), c.outputs["Generated"])
        mask = _tint(n, l, trace, (0.0065, 0.0078, 0.0074), (0.021, 0.0235, 0.021))
        mix = n.new("ShaderNodeMix")
        mix.data_type = "RGBA"
        l.new(gold, mix.inputs["Factor"])
        l.new(mask, mix.inputs["A"])
        mix.inputs["B"].default_value = (0.46, 0.42, 0.35, 1)
        l.new(mix.outputs["Result"], b.inputs["Base Color"])
        l.new(gold, b.inputs["Metallic"])
        l.new(_math(n, l, "ADD", 0.24, _math(n, l, "MULTIPLY", grain, 0.30)), b.inputs["Roughness"])
        setp(b, spec=0.5, coat=0.20, coat_rough=0.14)
        _bump(n, l, b, trace, 0.5, 0.00018)
    return material("die_laminate", build)


def laminate_edge():
    """The cut side of the package: thin copper and resin layers."""
    def build(n, l, b, m):
        setp(b, base=(0.016, 0.017, 0.014), rough=0.6, spec=0.35)
        c, s = n.new("ShaderNodeTexCoord"), n.new("ShaderNodeSeparateXYZ")
        l.new(c.outputs["Object"], s.inputs[0])
        w = _math(n, l, "FRACT", _math(n, l, "MULTIPLY", s.outputs[2], 620.0), None)
        l.new(_tint(n, l, _math(n, l, "GREATER_THAN", w, 0.72), (0.012, 0.014, 0.011), (0.075, 0.052, 0.032)), b.inputs["Base Color"])
    return material("die_laminate_edge", build)


def frame_metal():
    """The stiffener: nickel-plated steel, fine satin grain."""
    def build(n, l, b, m):
        setp(b, base=(0.15, 0.15, 0.152), metal=1, rough=0.40)
        wear(n, l, b, 0.41, 0.07, 7)
        _bump(n, l, b, _noise(n, l, _coords(n, l, (6, 900, 900)), 1, 3), 0.10, 0.0004)
    return material("die_frame", build)


# ------------------------------------------------------------------------------------------------- geometry
PITCH, CELL, RIM = 1.125, 1.045, 0.30           # millimetres: 32 x 16 pitches are 36 x 18, the rim of pads lies outside them
SLIM = 0.94                                     # cells beside the wide channels, between blocks of 64, are this much narrower
UM = MM / 1000


def slabs(name, blocks, mats, uv=None, extra=()):
    """Boxes with chamfered tops, no undersides, in one mesh. blocks: (x0, y0, x1, y1, z0, z1, chamfer) in Blender units.
    uv(x, y) gives texture coordinates from positions. extra: more (four corners, four uvs, material index) quads."""
    b = np.asarray(blocks, np.float64).reshape(-1, 7)
    vs, fs, at = [], [], 0
    for soft in (True, False):                                  # the tiniest parts come without a chamfer
        x0, y0, x1, y1, z0, z1, c = b[(b[:, 6] > 0) == soft].T
        if not len(x0):
            continue
        c = np.minimum(c, np.minimum(x1 - x0, y1 - y0) * 0.4)
        ring = lambda i, z: np.stack([np.stack([x0 + i, y0 + i, z], 1), np.stack([x1 - i, y0 + i, z], 1), np.stack([x1 - i, y1 - i, z], 1), np.stack([x0 + i, y1 - i, z], 1)], 1)
        side = lambda k: [(k + i, k + (i + 1) % 4, k + 4 + (i + 1) % 4, k + 4 + i) for i in range(4)]
        if soft:
            v, f = np.concatenate([ring(0 * c, z0), ring(0 * c, z1 - c), ring(c, z1)], 1), side(0) + side(4) + [(8, 9, 10, 11)]
        else:
            v, f = np.concatenate([ring(0 * c, z0), ring(0 * c, z1)], 1), side(0) + [(4, 5, 6, 7)]
        fs.append((np.array(f)[None] + (np.arange(len(v)) * v.shape[1])[:, None, None]).reshape(-1, 4) + at)
        vs.append(v.reshape(-1, 3))
        at += len(vs[-1])
    v, faces = np.vstack(vs), np.vstack(fs)
    tex = np.stack(uv(v[:, 0], v[:, 1]), 1)[faces.ravel()] if uv else None
    slot = np.zeros(len(faces), np.int32)
    if extra:
        at = len(v)
        v = np.vstack([v] + [np.array(q[0], np.float64) for q in extra])
        faces = np.vstack([faces, np.arange(at, at + 4 * len(extra)).reshape(-1, 4)])
        tex = np.vstack([tex] + [np.array(q[1], np.float64) for q in extra])
        slot = np.concatenate([slot, np.array([q[2] for q in extra], np.int32)])
    me = bpy.data.meshes.new(name)
    me.vertices.add(len(v))
    me.vertices.foreach_set("co", v.astype(np.float32).ravel())
    me.loops.add(faces.size)
    me.loops.foreach_set("vertex_index", faces.astype(np.int32).ravel())
    me.polygons.add(len(faces))
    me.polygons.foreach_set("loop_start", np.arange(0, faces.size, 4, dtype=np.int32))
    me.polygons.foreach_set("material_index", slot)
    if tex is not None:
        me.uv_layers.new(name="UVMap").uv.foreach_set("vector", tex.astype(np.float32).ravel())
    for m in mats:
        me.materials.append(m)
    me.update(calc_edges=True)
    me.shade_flat()
    return me


def cell_mesh(relief, tile, flip_x, flip_y, mats):
    """One cell, mirrored like its neighbours are on a real die. Centre at the origin, foot at z = 0."""
    k = CELL * MM / T, CELL * MM / T
    blocks = [(0, 0, T, T, 0, 5, 3)] + relief.tolist()
    out = []
    for x0, y0, x1, y1, z0, z1, c in blocks:
        x0, x1 = (T - x1, T - x0) if flip_x else (x0, x1)
        y0, y1 = (T - y1, T - y0) if flip_y else (y0, y1)
        out.append(((x0 - T / 2) * k[0], (y0 - T / 2) * k[1], (x1 - T / 2) * k[0], (y1 - T / 2) * k[1], z0 * UM, z1 * UM, c * UM))
    col, row = tile % 4, tile // 4

    def uv(x, y):
        u, v = x / (CELL * MM) + 0.5, y / (CELL * MM) + 0.5
        u, v = (1 - u) if flip_x else u, (1 - v) if flip_y else v
        e = 0.6 / T
        return (col + np.clip(u, e, 1 - e)) / 4, (row + np.clip(v, e, 1 - e)) / 2
    w, h, t = CELL * MM / 2, CELL * MM / 2, SPILL_TALL
    corner = [(-w, -h), (w, -h), (w, h), (-w, h)]
    walls = []
    for i in range(4):
        (ax, ay), (bx, by) = corner[i], corner[(i + 1) % 4]
        walls.append((((ax, ay, 5 * UM), (bx, by, 5 * UM), (bx, by, t), (ax, ay, t)), ((0, 0), (1, 0), (1, 1), (0, 1)), 1))
    return slabs(f"cell_{tile}_{flip_x:d}{flip_y:d}", out, mats, uv, walls)


def slot(k, n):
    """Where the k-th of n cells sits along one axis: centre in millimetres from the middle of the die, and its scale."""
    x = (k + 0.5 - n / 2) * PITCH
    side = 1 if k % 8 == 0 and k else -1 if k % 8 == 7 and k < n - 1 else 0
    return x + side * CELL * (1 - SLIM) / 2, SLIM if side else 1.0


def fillet_mesh(mat):
    """Underfill: the epoxy that crept out from under the silicon and set, a little uneven, wider where it was dispensed."""
    r = random.Random(5)
    a, b = 18 + RIM, 9 + RIM
    rim = []
    for (cx, cy), start, (ex, ey), n in (((a, b), 0, (-a, b), 130), ((-a, b), 90, (-a, -b), 70), ((-a, -b), 180, (a, -b), 130), ((a, -b), 270, (a, b), 70)):
        for i in range(12):
            t = math.radians(start + 90 * i / 12)
            rim.append((cx, cy, math.cos(t), math.sin(t)))
        t = math.radians(start + 90)
        for i in range(n):
            u = i / n
            rim.append((cx + (ex - cx) * u, cy + (ey - cy) * u, math.cos(t), math.sin(t)))
    n = len(rim)
    waves = [(r.randrange(1, 5), r.random() * 6.28, 0.045) for _ in range(4)] + [(r.randrange(20, 60), r.random() * 6.28, 0.006) for _ in range(6)]
    steps = 12
    bm = bmesh.new()
    grid = []
    for i, (x, y, nx, ny) in enumerate(rim):
        w = 0.66 + sum(k * math.sin(f * 2 * math.pi * i / n + p) for f, p, k in waves) + 0.26 * max(0, -ny) ** 2
        top = 0.63 + 0.35 * (w - 0.66) * 0.4
        row = []
        for j in range(steps + 1):
            u = j / steps
            row.append(bm.verts.new(((x + nx * w * u) * MM, (y + ny * w * u) * MM, (1.5 + top * (1 - u) ** 2.1 + 0.035 * (1 - u ** 6)) * MM)))
        grid.append(row)
    for i in range(n):
        for j in range(steps):
            bm.faces.new((grid[i][j], grid[i][j + 1], grid[(i + 1) % n][j + 1], grid[(i + 1) % n][j]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    me = _finish(bm, "underfill", True, 180)
    me.materials.append(mat)
    return me


def _bevelled(bm, centre, size, bevel, seg, slot):
    old = set(bm.faces)
    vs = bmesh.ops.create_cube(bm, size=1)["verts"]
    for v in vs:
        v.co = Vector([v.co[i] * size[i] + centre[i] for i in range(3)])
    if bevel:
        bmesh.ops.bevel(bm, geom=list({e for v in vs for e in v.link_edges}), offset=bevel, segments=seg, profile=0.5, affect="EDGES")
    for f in bm.faces:
        if f not in old:
            f.material_index = slot


def mlcc_mesh(length, width, height, body):
    """A ceramic capacitor soldered to its pads: body, plated ends, solder that climbed up them. Long side along Y."""
    bm = bmesh.new()
    L, W, H, e = length * MM, width * MM, height * MM, length * 0.24 * MM
    lift = 0.02 * MM
    _bevelled(bm, (0, 0, H / 2 + lift), (W, L * 0.94, H), 0.03 * MM, 2, 0)
    for s in (-1, 1):
        _bevelled(bm, (0, s * (L / 2 - e / 2), H / 2 + lift), (W + 0.03 * MM, e, H + 0.03 * MM), 0.055 * MM, 3, 1)
        _bevelled(bm, (0, s * (L / 2 + 0.01 * MM), 0.006 * MM), (W + 0.16 * MM, e + 0.34 * MM, 0.012 * MM), 0, 1, 1)
        rows = []
        for i in range(7):                                      # solder fillet
            t = i / 6
            y, z = L / 2 + 0.17 * MM * t, H * 0.62 * (1 - t) ** 2.0 + 0.012 * MM
            w = W / 2 * (0.96 + 0.10 * t)
            rows.append([bm.verts.new((x, s * y, z)) for x in (-w, -w * 0.5, 0, w * 0.5, w)])
        foot = [[bm.verts.new((sx * W / 2 * (0.96 + 0.10 * i / 6), s * (L / 2 + 0.17 * MM * i / 6), 0.0)) for i in range(7)] for sx in (-1, 1)]
        for a, b in zip(rows, rows[1:]):
            for i in range(4):
                bm.faces.new((a[i], a[i + 1], b[i + 1], b[i]) if s < 0 else (a[i], b[i], b[i + 1], a[i + 1])).material_index = 1
        for k, i0 in ((0, 0), (1, 4)):
            for i in range(6):
                q = (rows[i][i0], rows[i + 1][i0], foot[k][i + 1], foot[k][i])
                bm.faces.new(q).material_index = 1
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    me = _finish(bm, "mlcc", True, 45)
    me.materials.append(body)
    me.materials.append(metal("solder"))
    return me


def balls_mesh():
    """Solder balls under the rim of the package."""
    prof = np.array([(0.21, 0.0), (0.29, 0.07), (0.32, 0.17), (0.29, 0.28), (0.21, 0.36)]) * MM
    n = 12
    ang = np.arange(n) * 2 * math.pi / n
    one = np.array([(r * math.cos(a), r * math.sin(a), z) for r, z in prof for a in ang])
    quads = np.array([(i * n + k, i * n + (k + 1) % n, (i + 1) * n + (k + 1) % n, (i + 1) * n + k) for i in range(4) for k in range(n)])
    at = [(x, y) for x in range(-24, 25) for y in range(-20, 21) if abs(x) > 22 or abs(y) > 18]
    v = np.concatenate([one + np.array((x * MM, y * MM, 0)) for x, y in at])
    f = np.concatenate([quads + i * len(one) for i in range(len(at))])
    me = bpy.data.meshes.new("balls")
    me.from_pydata(v.tolist(), [], f.tolist())
    me.shade_smooth()
    me.materials.append(metal("solder"))
    return me


def rails_mesh():
    """Supply straps in every channel between cells, wide buses in the channels between blocks of 64, rings round the rim."""
    out, X, Y = [], 18.02, 9.02
    add = lambda x0, y0, x1, y1, z0, z1, c=1.5: out.append((x0 * MM, y0 * MM, x1 * MM, y1 * MM, z0 * UM, z1 * UM, c * UM))
    runs = lambda n: [((k + 1 - n / 2) * PITCH + o, w) for k in range(n - 1) for o, w in (((-0.042, 0.018), (-0.014, 0.018), (0.014, 0.018), (0.042, 0.018)) if k % 8 == 7 else ((-0.016, 0.021), (0.016, 0.021)))]
    upright, level = runs(32), runs(16)
    for m, w in upright:
        add(m - w / 2, -Y, m + w / 2, Y, 0, 6)
    for m, w in level:
        add(-X, m - w / 2, X, m + w / 2, 8, 14)
    for i, (m, w) in enumerate(upright):                       # vias where a strap crosses its own supply
        for k, (q, h) in enumerate(level):
            if (i + k) % 2 == 0:
                add(m - 0.007, q - 0.007, m + 0.007, q + 0.007, 5, 9, 0)
    for d, w in ((0.030, 0.008), (0.044, 0.008), (0.058, 0.010), (0.276, 0.010), (0.291, 0.012)):
        a, b = 18 + RIM - d, 9 + RIM - d
        for s in (-1, 1):
            y0, y1 = sorted((s * b, s * (b - w)))
            add(-a, y0, a, y1, 0, 7)
            x0, x1 = sorted((s * a, s * (a - w)))
            add(x0, -b, x1, b, 0, 7)
    return slabs("rails", out, [rail_metal()])


def strips_mesh():
    """The rim and the wide channels, as flat lengths cut from the strip atlas."""
    r = random.Random(3)
    quads = []

    def lay(origin, along, across, length, width, first):
        s, k = 0.0, 0
        while s < length - 1e-6:
            n = min(SW / 1000, length - s)
            row = first + r.randrange(4)
            v0, v1 = row * 300 / 2400 + 0.0003, (row * 300 + width * 1000) / 2400 - 0.0003
            p = [(origin[0] + along[0] * t + across[0] * w, origin[1] + along[1] * t + across[1] * w) for t, w in ((s, 0), (s + n, 0), (s + n, width), (s, width))]
            q, uv = [(x * MM, y * MM, 1 * UM) for x, y in p], [(0, v0), (n * 1000 / SW, v0), (n * 1000 / SW, v1), (0, v1)]
            if along[0] * across[1] - along[1] * across[0] < 0:
                q, uv = q[::-1], uv[::-1]
            quads.append((q, uv, 0))
            s += n

    B, S, X, Y = BH / 1000, SH / 1000, 18 + RIM, 9 + RIM
    lay((-X, -Y), (1, 0), (0, 1), 2 * X, B, 4)
    lay((-X, Y), (1, 0), (0, -1), 2 * X, B, 4)
    lay((-X, -Y + B), (0, 1), (1, 0), 2 * (Y - B), B, 4)
    lay((X, -Y + B), (0, 1), (-1, 0), 2 * (Y - B), B, 4)
    lay((-X + B, -S / 2), (1, 0), (0, 1), 2 * (X - B), S, 0)
    for m in (-8 * PITCH, 0, 8 * PITCH):
        for y0 in (-Y + B, S / 2):
            lay((m - S / 2, y0), (0, 1), (1, 0), Y - B - S / 2, S, 0)
    e = 1e-6
    return slabs("strips", [(0, 0, e, e, -e, 0, 0)], [strip_skin()], lambda x, y: (x * 0, y * 0), quads)


def route(word, n=10):
    """Ten different experts for a word, well spread over the die. Always the same ten for the same word."""
    r = random.Random("illatio:" + word)
    ids = [r.randrange(512)]
    where = lambda i: (i % 32, i // 32)
    while len(ids) < n:
        best = max((r.randrange(512) for _ in range(9)), key=lambda i: min(math.dist(where(i), where(k)) for k in ids))
        if best not in ids:
            ids.append(best)
    return ids


ORANGE, AWAKE = (1.0, 0.145, 0.0098), (1.0, 0.83, 0.64)


def light_up(cells, ids, power, color=ORANGE):
    """Sets these cells to a colour and power and every other cell to sleep."""
    ids = set(ids)
    for i, o in enumerate(cells):
        o.color = (*color, power if i in ids else 0.0)


def build(col, parent=None):
    root = pivot("die", col, parent)
    top = 2.3 * MM
    reliefs, paths = die_maps()

    # The package.
    lam = prism("laminate", rounded(50 * MM, 42 * MM, 0.7 * MM), 1.15 * MM, laminate(), (0, 0, 0.925 * MM), bevel=0.05 * MM, col=col, parent=root)
    lam.data.materials.append(laminate_edge())
    for f in lam.data.polygons:
        f.material_index = 0 if f.normal.z > 0.9 else 1
    put(bpy.data.objects.new("balls", balls_mesh()), col, root)
    prism("glue", rounded(48.6 * MM, 40.6 * MM, 1.8 * MM), 0.06 * MM, rubber(), (0, 0, 1.53 * MM), bevel=0, holes=[rounded(42.5 * MM, 34.5 * MM, 1.6 * MM)], col=col, parent=root)
    frame = prism("stiffener", rounded(49.2 * MM, 41.2 * MM, 2.2 * MM, 12), 0.6 * MM, frame_metal(), (0, 0, 1.86 * MM), bevel=0.06 * MM, holes=[rounded(42 * MM, 34 * MM, 1.7 * MM, 12)], col=col, parent=root)

    # The silicon, its rim, rails and cells.
    box("silicon", ((36 + 2 * RIM) * MM, (18 + 2 * RIM) * MM, 0.8 * MM), silicon(), (0, 0, 1.9 * MM), bevel=0.012 * MM, col=col, parent=root)
    put(bpy.data.objects.new("underfill", fillet_mesh(underfill())), col, root)
    put(bpy.data.objects.new("die_strips", strips_mesh()), col, root, (0, 0, top))
    put(bpy.data.objects.new("die_rails", rails_mesh()), col, root, (0, 0, top))
    mats = [cell_skin(paths), spill_skin()]
    meshes = {}
    rnd = random.Random(11)
    waves = [(rnd.uniform(0.1, 0.42), rnd.uniform(-0.4, 0.4), rnd.random() * 6.28) for _ in range(4)]
    cells = []
    for i in range(512):
        c, r = i % 32, i // 32
        tile, fx, fy = (c * 3 + r * 5 + (c // 8) + (r // 8) * 2) % 8, c % 2 == 1, r % 2 == 0
        key = (tile, fx, fy)
        if key not in meshes:
            meshes[key] = cell_mesh(reliefs[tile], tile, fx, fy, mats)
        (x, sx), (y, sy) = slot(c, 32), slot(15 - r, 16)
        o = put(bpy.data.objects.new(f"expert_{i:03d}", meshes[key]), col, root, (x * MM, y * MM, top), None, (sx, sy, 1))
        o.color = (*ORANGE, 0.0)
        o["drift"] = 0.045 * sum(math.sin(a * c + b * r + p) for a, b, p in waves) / 2 + rnd.uniform(-0.025, 0.025)
        cells.append(o)

    # Ceramic capacitors in tidy rows round the silicon.
    tan, grey = ceramic((0.115, 0.082, 0.058)), ceramic((0.075, 0.070, 0.066))
    big, small = mlcc_mesh(1.0, 0.5, 0.5, tan), mlcc_mesh(0.6, 0.3, 0.3, grey)
    parts = []
    for s in (-1, 1):
        for g in range(4):
            mid = (g - 1.5) * 8 * PITCH
            parts += [(big, mid + (k - 3) * 1.125, s * 11.8, 0) for k in range(7)]
            parts += [(small, mid + (k - 4.5) * 0.75, s * 13.4, 0) for k in range(10)]
        for g in (-1, 1):
            parts += [(big, s * 20.05, g * 4.5 + (k - 2.5) * 1.125, 90) for k in range(6)]
    for mesh, x, y, turn in parts:
        put(bpy.data.objects.new("mlcc", mesh), col, root, (x * MM, y * MM, 1.5 * MM), (0, 0, turn + rnd.uniform(-1.2, 1.2)))

    # Plain laser marking: a lot code on the frame, a part code and its square code on the laminate.
    mark, faint = ink((0.20, 0.20, 0.195)), ink((0.10, 0.105, 0.10))
    text("F7K41-A1  2451  0386", 1.15 * MM, mark, (-23.0 * MM, -4.0 * MM, 2.16 * MM), (0, 0, 90), lift=0.002 * MM, col=col, parent=root)
    text("512C 32X16", 0.95 * MM, faint, (15.6 * MM, 15.9 * MM, 1.502 * MM), lift=0.002 * MM, col=col, parent=root)
    code = [(i, j) for i in range(14) for j in range(14) if i == 0 or j == 0 or (i == 13 and j % 2 == 0) or (j == 13 and i % 2 == 0) or (0 < i < 13 and 0 < j < 13 and rnd.random() < 0.48)]
    k = 0.13 * MM
    put(bpy.data.objects.new("code", slabs("code", [(i * k, j * k, (i + 0.96) * k, (j + 0.96) * k, 0, 2 * UM, 0) for i, j in code], [faint])), col, root, (-19.9 * MM, -13.6 * MM, 1.5 * MM))
    return dict(root=root, cells=cells, frame=frame)


# ------------------------------------------------------------------------------------------------ look-dev

def macro_camera(yaw=43, up=27, dist=0.86, lens=65, target=(-0.075, 0.02, 0.023), fstop=2.8, focus=(0.0, -0.02, 0.023)):
    a, e = math.radians(yaw), math.radians(up)
    look = Vector((math.cos(a) * math.cos(e), math.sin(a) * math.cos(e), -math.sin(e)))
    at = Vector(target) - look * dist
    return camera(at, target, lens, fstop, (Vector(focus) - at).dot(look))


def macro_light(strength=1.0):
    """Light for the macro: a soft card low behind the die that slides over its mirror, a thin rim from the left, a weak top light."""
    c = Vector((0, 0, 0.023))
    out = []
    out.append(area("sweep", c + Vector((1.25, 1.10, 0.95)), c + Vector((0.06, 0.03, 0)), 0.9, 9 * strength, (1.0, 0.95, 0.88), size_y=0.7))
    out.append(area("edge", c + Vector((-1.5, 1.2, 0.35)), c, 0.25, 5 * strength, (0.82, 0.90, 1.0), size_y=1.6))
    out.append(area("top", c + Vector((-0.6, -0.7, 1.9)), c, 1.2, 2.2 * strength, (1, 0.97, 0.93)))
    return out


if __name__ == "__main__":
    args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else ["dark"]
    opt = dict(a.split("=") for a in args if "=" in a)
    want = [a for a in args if "=" not in a]
    res = tuple(int(v) for v in opt.get("res", "1280x720").split("x"))
    spp, tag = int(opt.get("spp", 48)), opt.get("tag", "t")
    reset()
    t0 = time.time()
    d = build(collection("die"))
    print(f"STATS built in {time.time() - t0:.1f}s", flush=True)
    world((0.006, 0.0065, 0.007), 0.6)
    box("bench", (6, 6, 0.02), plastic(0.012, 0.45), (0, 0, -0.01), bevel=0)
    macro_light()
    cam = macro_camera()
    for w in want:
        if w == "stats":
            stats()
            continue
        state = w.split("_")[0]
        light_up(d["cells"], {"dark": [], "ten": route("hardware"), "all": range(512)}[state], {"dark": 0, "ten": 3.0, "all": 0.8}[state], AWAKE if state == "all" else ORANGE)
        shoot(f"{HOME}/test/{tag}_{w}.png", res, spp)
