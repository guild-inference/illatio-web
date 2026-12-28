"""The illatio film: puts the parts together, moves them, and renders the legs the page scrolls through.

  Blender -b --factory-startup -P film.py -- look card:0.56 places:1     finished frames of single moments, u = 0..1 in a leg
  Blender -b --factory-startup -P film.py -- render in|out                every frame up to the chip, or away from it
  Blender -b --factory-startup -P film.py -- share                        the picture for links to the site
  add --phone for the portrait cut, --scale 0.5 for a quick look, --grey for fast workbench blocking
  render ... --every 2 --from 1 --until 99                               only every second frame of the first hundred

render skips frames that are already on disk, so it can be stopped and started again at any time; --fresh redraws them.

A frame depends only on (leg, u). Nothing is keyframed, so any frame can be rendered on its own, in any order.
"""
import importlib
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from kit import *  # noqa: E402,F403

# ------------------------------------------------------------------------------------------- timing
SIZE = {False: (3840, 2160), True: (1440, 2560)}            # the page crops the phone cut a little on taller screens
# How long each leg runs on the film's own clock. The page gives every leg its own share of the scroll: src/lib/legs.ts.
# encode.sh has the legs as frame numbers.
LEGS = {
    "desk": 1.2,     # the room at night, a slow move in
    "open": 1.3,     # the glass comes off, the machine stands open
    "card": 2.05,    # the graphics card slides out, comes apart, hangs there for a moment, and the camera dives to the chip
    "places": 1.9,   # back out: graphics memory, RAM and the SSD, side by side
    "home": 2.0,     # everything flies home, the camera retreats, first light
    "morning": 1.4,  # the sun moves across the desk
}
STARTS = {"desk": 0.0, "open": LEGS["desk"], "card": LEGS["desk"] + LEGS["open"], "places": 0.0, "home": LEGS["places"], "morning": LEGS["places"] + LEGS["home"]}


HANG = (1.0, 0.45)   # when the card has come apart, and how long it then hangs there, on the clock of its own leg


def frames(leg):
    return int(round(LEGS[leg] * 60))


def moving(u):
    """How far the parts are in the card's leg, 0..1. They stand still while the card hangs in the open."""
    at, rest = HANG
    t = u * LEGS["card"]
    return (min(t, at) + max(0.0, t - at - rest)) / (LEGS["card"] - rest)


# --------------------------------------------------------------------------------------------- maths

def ease(a, b, x):
    x = min(1.0, max(0.0, (x - a) / (b - a)))
    return x * x * x * (x * (6 * x - 15) + 10)


def mix(a, b, t):
    if isinstance(a, (tuple, list, Vector)):
        return Vector([p + (q - p) * t for p, q in zip(a, b)])
    return a + (b - a) * t


class Track:
    """Values at positions 0..1, joined by a curve that never overshoots. A key marked still=True has no speed."""

    def __init__(self, *keys):
        self.x = [k[0] for k in keys]
        self.v = [list(k[1]) if isinstance(k[1], (tuple, list, Vector)) else [k[1]] for k in keys]
        self.scalar = not isinstance(keys[0][1], (tuple, list, Vector))
        still = [len(k) > 2 and k[2] for k in keys]
        n, d = len(keys), len(self.v[0])
        slope = [[(self.v[i + 1][c] - self.v[i][c]) / (self.x[i + 1] - self.x[i]) for c in range(d)] for i in range(n - 1)]
        self.m = []
        for i in range(n):
            row = []
            for c in range(d):
                if still[i] or n == 1:
                    row.append(0.0)
                elif i in (0, n - 1):
                    row.append(slope[0 if i == 0 else -1][c])
                else:
                    a, b = slope[i - 1][c], slope[i][c]
                    row.append(0.0 if a * b <= 0 else 2 * a * b / (a + b))
            self.m.append(row)

    def __call__(self, t):
        x = self.x
        t = min(x[-1], max(x[0], t))
        i = 0
        while i < len(x) - 2 and t > x[i + 1]:
            i += 1
        if len(x) == 1:
            out = self.v[0]
        else:
            h = x[i + 1] - x[i]
            u = (t - x[i]) / h
            a, b, c, d = 2 * u**3 - 3 * u**2 + 1, u**3 - 2 * u**2 + u, -2 * u**3 + 3 * u**2, u**3 - u**2
            out = [a * p + b * h * mp + c * q + d * h * mq for p, mp, q, mq in zip(self.v[i], self.m[i], self.v[i + 1], self.m[i + 1])]
        return out[0] if self.scalar else Vector(out)


# Daybreak runs across two legs, so it has a clock of its own: viewport heights of scroll since the parts began to fly
# home. The curve is bent so that the wall brightens evenly. On a straight line the night goes out like a lamp.
SCROLL = {"home": 2.3, "morning": 2.1}
DAY = Track((1.0, 0.0, True), (1.32, 0.17), (1.6, 0.40), (1.85, 0.448), (2.1, 0.492), (2.35, 0.533), (2.6, 0.576), (2.85, 0.625),
            (3.1, 0.681), (3.35, 0.745), (3.6, 0.815), (3.85, 0.875), (4.4, 0.97, True))
LAMPS_OUT = (1.0, 2.1)                                      # and where on that clock the lamps of the night go down


# --------------------------------------------------------------------------------------------- set
PC_AT, PC_TURN = Vector((2.9, 1.0, 0.0)), -52.0             # its front to the person at the desk, its glass side to us
MACRO = Vector((-0.66, -0.62, 1.0)).normalized()            # from the chip to the camera, in the chip's own frame
SWEEP = Vector((-MACRO.x, -MACRO.y, MACRO.z)) * 1.6 + Vector((0.34, 0.30, 0))   # so the silicon mirrors this light
KEY, RIM, STRIP = 16, 12, 36
POWER = {"chip": 1.6, "gpu": 6.0, "ram": 6.0, "ssd": 5.0}  # how bright a chosen cell is, in each part
TRACE = [0.0, 0.07, 0.10, 0.13]                             # and one on the chip that earlier words used; the same as in chip.ts
EMBERS = [0.0, 0.032, 0.048, 0.064]                         # the same, in the memory it lives in
GRID = (32 * 1.125 * MM, 16 * 1.125 * MM, 2.3 * MM)         # the field of cells on the silicon, and its height over the package
S = {}                                                      # every pivot the film moves, by name


def load(name):
    return importlib.import_module(name).build(collection(name))


def build():
    reset()
    S["room"] = load("room")
    S["rig"] = pivot("pc", None, None, PC_AT, (0, 0, PC_TURN))
    c, b, k, d = (load(n) for n in ("case", "board", "card", "die"))
    c["root"].parent = S["rig"]
    b["root"].parent = c["board_anchor"]
    S["carrier"] = pivot("carrier", None, c["root"])
    k["root"].parent = S["carrier"]
    if "die_anchor" not in k:
        k["die_anchor"] = pivot("die_anchor", None, k["board"], (0.05, 0.06, 0.008))
    d["root"].parent = k["die_anchor"]
    S.update(case=c, board=b, card=k, die=d)
    dress(S["room"])
    mirror(S["room"])
    S["lamps"] = lamps(S["rig"], k["die_anchor"])
    # Enough for a clean picture after denoising, and not a bounce more: there are five hundred of them.
    cycles = bpy.context.scene.cycles
    cycles.max_bounces, cycles.diffuse_bounces, cycles.glossy_bounces, cycles.transmission_bounces = 6, 3, 3, 6
    bpy.context.view_layer.update()
    slot = c["root"].matrix_world.inverted() @ b["pcie"].matrix_world.translation
    S["card_home"] = Vector((-0.55, slot.y - 0.60, slot.z))   # edge connector in the slot, fans down, bracket at the rear
    S["rotors"] = {r: tuple(r.rotation_euler) for part in (c, b, k) for r in part.get("rotors", [])}
    S["home"] = {p: p.matrix_basis.copy() for p in [c["glass"], *b["sticks"], b["ssd"], b["ssd_cover"], k["front"], k["sink"], k["board"], k["back"], *([k["bracket"]] if "bracket" in k else [])]}
    return S


# The words on the page, routed the way src/scripts/router.ts does it. The film shows the ten of the last one.
def route(word):
    h = 0x811C9DC5
    for ch in word:
        h = ((h ^ ord(ch)) * 0x01000193) & 0xFFFFFFFF
    picked = []
    while len(picked) < 10:
        h = (h + 0x6D2B79F5) & 0xFFFFFFFF
        t = ((h ^ (h >> 15)) * (1 | h)) & 0xFFFFFFFF
        t = ((t + (((t ^ (t >> 7)) * (61 | t)) & 0xFFFFFFFF)) & 0xFFFFFFFF) ^ t
        i = ((t ^ (t >> 14)) & 0xFFFFFFFF) * 512 >> 32
        if i not in picked:
            picked.append(i)
    return sorted(picked)


SENTENCE = ["make", "more", "of", "the", "hardware", "we", "have"]
ORANGE, AWAKE = (1.0, 0.145, 0.0098), (1.0, 0.80, 0.58)


def dress(room):
    """The desk without its monitor: that side of the frame belongs to the page's copy."""
    for name in ("monitor", "keyboard", "mouse"):
        for o in room[name].children_recursive if name in room else ():
            o.hide_render = True
    for name, at, turn in (("mug", (6.15, 0.35, 0), -52), ("notebook", (5.0, -2.35, 0), -17)):
        if name in room:
            room[name].location, room[name].rotation_euler = at, (0, 0, math.radians(turn))


def mirror(room):
    """What the glass mirrors of the window. The light that stands for the sky is one flat rectangle, and a polished pane
    shows exactly that; so the pane sees this instead: a soft sky, bright over the roofs across the street."""
    r = importlib.import_module("room")
    (y0, y1), (z0, z1) = r.WIN_Y, r.WIN_Z
    w, h = 256, 256
    v, u = np.mgrid[0:h, 0:w] / (h - 1.0)
    roof = 0.20 + 0.05 * np.sin(u * 9.0) + 0.07 * (np.abs(u - 0.34) < 0.09) + 0.04 * (np.abs(u - 0.78) < 0.05)
    sky = np.clip((v - roof) / 0.05, 0, 1) * (0.16 + 0.84 * np.exp(-((v - roof).clip(0)) * 2.6))
    edge = np.clip(np.minimum(u, 1 - u) / 0.05, 0, 1) * np.clip(np.minimum(v, 1 - v) / 0.05, 0, 1)
    a = (sky * edge).astype(np.float32)
    img = bpy.data.images.new("sky_in_the_glass", w, h, float_buffer=True)
    img.pixels.foreach_set(np.dstack([a, a, a, np.ones_like(a)]).ravel())

    def build(n, l, b, m):
        t, uv, e = n.new("ShaderNodeTexImage"), n.new("ShaderNodeTexCoord"), n.new("ShaderNodeEmission")
        t.image, t.extension = img, "EXTEND"
        mul = n.new("ShaderNodeMix")
        mul.data_type, mul.blend_type = "RGBA", "MULTIPLY"
        mul.inputs["Factor"].default_value = 1
        l.new(uv.outputs["UV"], t.inputs["Vector"])
        l.new(t.outputs["Color"], mul.inputs["A"])
        l.new(mul.outputs["Result"], e.inputs["Color"])
        l.new(e.outputs[0], next(x for x in n if x.type == "OUTPUT_MATERIAL").inputs["Surface"])
        S["pane"] = (mul.inputs["B"], e.inputs["Strength"])
    x = r.WALL_X - 0.8                                        # behind the light, which does not hide it
    o = r.mesh_object("sky_mirror", [(x, y0, z0), (x, y1, z0), (x, y1, z1), (x, y0, z1)], [(0, 1, 2, 3)], material("sky_mirror", build), None, room["root"],
                      uv=lambda c: ((c.y - y0) / (y1 - y0), (c.z - z0) / (z1 - z0)))
    o.visible_camera = o.visible_diffuse = o.visible_shadow = o.visible_volume_scatter = False
    # The same light once more, but not to be seen in a mirror. Cycles counts what a pane mirrors as transmission, not as
    # gloss, so both are switched off.
    sky = room["lights"]["sky"]
    quiet = put(bpy.data.objects.new("sky_quiet", sky.data.copy()), None, sky.parent)
    quiet.matrix_basis = sky.matrix_basis.copy()
    quiet.visible_glossy = quiet.visible_transmission = False
    S["pane"] = (*S["pane"], o, quiet)


def lamps(rig, chip):
    """Lights only the crew knows about: a soft key and a thin rim for the parts that hang in the open, the ember, and
    for the macro of the chip a card that slides over its mirror, a thin edge and a weak top light."""
    def add(name, kind, at, aim_at, color, parent=rig, **values):
        d = bpy.data.lights.new("film_" + name, kind)
        d.color = color
        for k, v in values.items():
            setattr(d, k, v)
        o = put(bpy.data.objects.new("film_" + name, d), None, parent, at)
        o.rotation_euler = (Vector(aim_at) - Vector(at)).to_track_quat("-Z", "Y").to_euler()
        o.visible_camera = False
        o.light_linking.receiver_collection = machine
        return o
    # They light the machine and the desk under it, never the wall: that is where the copy stands.
    machine = bpy.data.collections.new("lit by the crew")
    for name in ("case", "board", "card", "die"):
        machine.children.link(bpy.data.collections[name])
    for o in S["room"]["desk"].children_recursive if "desk" in S["room"] else ():
        machine.objects.link(o)
    return {
        "key": add("key", "AREA", (-4.2, -6.0, 7.4), (0, -3.4, 1.9), (1.0, 0.93, 0.85), shape="RECTANGLE", size=3.6, size_y=2.4, spread=math.radians(70)),
        "rim": add("rim", "AREA", (4.6, -1.2, 5.6), (0, -3.2, 1.8), (0.80, 0.89, 1.0), shape="RECTANGLE", size=0.8, size_y=4.2, spread=math.radians(90)),
        "wood": add("wood", "AREA", (8.5, -4.2, 5.0), (2.2, 0, 2.2), (1.0, 0.78, 0.56), shape="RECTANGLE", size=1.6, size_y=2.6),
        "sweep": add("sweep", "AREA", SWEEP, (0.02, 0.02, 0.023), (1.0, 0.93, 0.84), chip, shape="RECTANGLE", size=0.5, size_y=0.5),
        "edge": add("edge", "AREA", (-1.36, 0.79, 0.30), (0, 0, 0.023), (0.82, 0.90, 1.0), chip, shape="RECTANGLE", size=0.12, size_y=1.4),
        "top": add("top", "AREA", (-0.57, -0.48, 1.43), (0, 0, 0.023), (1.0, 0.97, 0.93), chip, size=0.9),
        "ember": add("ember", "AREA", (-0.45, -0.1, 1.9), (-0.45, -0.1, 0.0), (1.0, 0.30, 0.055), shape="RECTANGLE", size=1.5, size_y=0.7),
    }


def light_cells(on, heat, leg, u, three):
    """The ten experts of the page's last word: on the chip while we leave it, then in the memory they live in."""
    seen = 1 - ease(0.02, 0.3, u) if leg == "places" else 0.0
    for i, o in enumerate(S["die"].get("cells", [])):
        o.color = (*ORANGE, POWER["chip"] * seen * (1.0 if i in on else TRACE[min(heat.get(i, 0), 3)]))
    there = three if leg in ("places", "home") else 0.0
    cells = {**S["card"].get("cells", {}), **S["board"].get("cells", {})}
    for i, o in cells.items():
        part = "gpu" if i < 64 else "ram" if i < 256 else "ssd"
        o.color = (*ORANGE, POWER[part] * ease(0.35, 1.0, there) * (1.0 if i in on else EMBERS[min(heat.get(i, 0), 3)]))


def local(x, y, z):
    """A point given in the PC's own frame (x to its front, -y out of the glass side, z up), in the room."""
    return S["rig"].matrix_world @ Vector((x, y, z))


def shift(p, x=0.0, y=0.0, z=0.0):
    p.matrix_basis = Matrix.Translation((x, y, z)) @ S["home"][p]


def float_to(p, at, turn, t, lift):
    """Moves a part that belongs to the motherboard out along the board's normal, then to a pose given in the PC's frame."""
    home = S["home"][p]
    to_pc = S["case"]["root"].matrix_world.inverted() @ p.parent.matrix_world
    goal = to_pc.inverted() @ (Matrix.Translation(at) @ Euler([math.radians(a) for a in turn]).to_matrix().to_4x4())
    out, go = ease(0, 0.45, t), ease(0.22, 1, t)
    a = home.translation + Vector((0, 0, lift * out))
    q = home.to_quaternion().slerp(goal.to_quaternion(), go)
    p.matrix_basis = Matrix.Translation(a.lerp(goal.translation, go)) @ q.to_matrix().to_4x4()


# ------------------------------------------------------------------------------------------- staging
PANE = 0.00030                                              # how strongly the glass mirrors the window
LIFT = 14.0 if "--phone" in sys.argv else 8.5              # how far up the glass goes: just out of the picture
# Where things hang when the machine is open, in the PC's frame.
CARD_OUT, CARD_TURN = Vector((-0.35, -3.7, 1.45)), (12.0, 0.0, -38.0)
BOARD_OUT, BOARD_TURN = Vector((-0.1, -3.9, 1.25)), (38.0, 0.0, -20.0)
STICKS_AT, STICKS_STEP, STICKS_TURN = Vector((0.45, -3.6, 2.5)), Vector((0.04, 0.3, 0.33)), (0.0, -18.0, -112.0)
SSD_AT, SSD_TURN = Vector((-1.0, -4.9, 2.75)), (66.0, 0.0, -14.0)


def carrier(at, turn):
    S["carrier"].location = at
    S["carrier"].rotation_euler = [math.radians(a) for a in turn]


def light(leg, u, clock, open_, hang):
    """The room's own light, the strip inside the case, and the crew's lights. hang: how far the parts are in the open."""
    day, night = DAY(clock), 1 - ease(*LAMPS_OUT, clock)
    room, lamp = S["room"], S["lamps"]
    if "set_time" in room:
        room["set_time"](day)
        # The moon draws the same window on the wall as the first sun will, so the last shot rhymes with the first.
        moon = room["lights"]["moon"]
        moon.data.energy = 0.30 * night
        moon.rotation_euler = importlib.import_module("room").heading(33.5, 6.2).to_track_quat("-Z", "Y").to_euler()
        moon.data.angle = math.radians(1.7)
        room["lights"]["sky"].data.energy *= 1 + 1.3 * night
        room["lights"]["lamp"].data.energy = 46 * night
        # In the dark nobody notices what the glass mirrors. As the day comes the plain light gives way to the soft sky.
        tint, strength, pane, quiet = S["pane"]
        sky = room["lights"]["sky"].data
        daylight, soft = sky.energy, ease(0.03, 0.30, day)
        tint.default_value = (*mix(tuple(sky.color), (1.0, 0.92, 0.82), 0.7), 1)
        strength.default_value = PANE * daylight * max(soft, 1e-4)
        quiet.data.energy, quiet.data.color = daylight * soft, sky.color
        sky.energy = daylight * (1.0 - soft)
        room["lights"]["lamp"].data.color = (1.0, 0.76, 0.54)
    near = {"card": ease(0.7, 1.0, u), "places": 1 - ease(0.0, 0.3, u)}.get(leg, 0.0)
    apart = {"places": ease(0.3, 0.8, u), "home": 1 - ease(0.0, 0.4, u)}.get(leg, 0.0)
    closed = 1 - ease(0.2, 1.0, open_)
    inside = (1 - closed) * (1 - near)                      # once the glass is off, enough light to tell black parts apart
    strip = next((n for m in S["case"]["strip"].data.materials for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None) if "strip" in S["case"] else None
    if strip:
        strip.inputs["Emission Strength"].default_value = (96 + 4 * ease(0.1, 0.9, open_) + STRIP * inside) * (0.25 + 0.75 * night)
    lamp["key"].data.energy = (38 * (1 - closed) + KEY * inside + 82 * hang - 42 * apart) * night * (1 - 0.85 * near)
    lamp["rim"].data.energy = (14 + 26 * closed + RIM * inside + 96 * hang) * night * (1 - 0.85 * near)
    lamp["wood"].data.energy = (30 + 24 * closed) * night
    for name, power in (("sweep", 0.85), ("edge", 1.1), ("top", 0.35)):
        lamp[name].data.energy = power * near
    # Something is awake in there: at night before the machine is opened, and again once it runs in the morning.
    # In full sunlight it would throw a patch on the desk like a heater, so it steps back.
    running = ease(0.35, 0.8, day) * (1 - 0.45 * ease(0.55, 0.9, day)) if leg in ("home", "morning") else 0.0
    lamp["ember"].data.energy = 17.0 * (1 - ease(0.3, 1.0, open_)) * night if leg in ("desk", "open") else 0.045 * daylight * running
    # A lamp that goes out altogether upsets how Cycles shares its samples between the others: from one frame to the next
    # the whole room is a third brighter. So no lamp ever does.
    for o in (*lamp.values(), *room["lights"].values(), S["pane"][3]):
        o.data.energy = max(o.data.energy, 1e-3)


def stage(leg, u):
    """Puts every part where it belongs at that moment."""
    scroll, u = u, moving(u) if leg == "card" else u
    open_ = {"desk": 0.0, "open": ease(0.02, 0.62, u), "home": 1 - ease(0.46, 0.9, u), "morning": 0.0}.get(leg, 1.0)
    out = {"card": ease(0.0, 0.46, u), "places": 1.0, "home": 1 - ease(0.1, 0.56, u)}.get(leg, 0.0)
    apart = {"card": u, "places": 1.0, "home": 1.0}.get(leg, 0.0)
    three = {"places": ease(0.08, 0.72, u), "home": 1 - ease(0.0, 0.36, u)}.get(leg, 0.0)
    clock = {"home": u * SCROLL["home"], "morning": SCROLL["home"] + u * SCROLL["morning"]}.get(leg, 0.0)

    c, b, k = S["case"], S["board"], S["card"]
    # The glass comes off its pins, then rises out of the picture.
    shift(c["glass"], y=-0.42 * ease(0, 0.3, open_), z=LIFT * ease(0.16, 1, open_))
    # The card: straight out of its slot first, then it turns its cooler up.
    pulled, turned = ease(0, 0.62, out), ease(0.34, 1, out)
    at = S["card_home"].copy()
    at.y += (CARD_OUT.y - at.y) * pulled
    at.x += (CARD_OUT.x - at.x) * turned
    at.z += (CARD_OUT.z - at.z) * turned
    turn = Vector((180, 0, 0)).lerp(Vector(CARD_TURN), turned)
    settle = ease(0.1, 0.8, three)
    carrier(at.lerp(BOARD_OUT, settle), turn.lerp(Vector(BOARD_TURN), settle))
    if leg == "home":
        lid, fins, plate = (1 - ease(*w, u) for w in ((0.06, 0.40), (0.02, 0.34), (0.0, 0.26)))
        dive = 0.0
    else:
        lid, fins, plate = (ease(*w, apart) for w in ((0.30, 0.56), (0.36, 0.62), (0.40, 0.62)))
        dive = {"card": ease(0.66, 1.0, u), "places": 1.0}.get(leg, 0.0)
    gone = three                                            # the cooler leaves the picture so the memory can be seen
    shift(k["back"], z=-0.5 * plate * (1 - gone))
    shift(k["sink"], z=0.85 * fins + 1.0 * dive + 4.2 * gone)
    shift(k["front"], z=1.75 * lid + 1.3 * dive + 4.6 * gone)
    # Memory and drive come out along the board's normal, then turn their chips to us.
    for i, p in enumerate(b["sticks"]):
        w = 0.07 * i
        float_to(p, STICKS_AT + STICKS_STEP * i, STICKS_TURN, ease(w, 0.79 + w, three), 1.5)
    float_to(b["ssd_cover"], SSD_AT + Vector((0.4, 0.8, 5.2)), SSD_TURN, three, 1.2)
    float_to(b["ssd"], SSD_AT, SSD_TURN, ease(0.1, 1, three), 0.8)
    for p in (k["sink"], k["front"], c["glass"]):           # far out of the picture: keep their shadows out of it as well
        far = p.location.z - S["home"][p].translation.z > (4.5 if p is not c["glass"] else LIFT * 0.97)
        for o in p.children_recursive:
            o.hide_render = far
    # The fans turn with the scroll while the machine is whole, and stand still while it is open.
    v, w = min(u, 0.6), max(0.0, STARTS[leg] + scroll * LEGS[leg] - STARTS["home"] - 0.8 * LEGS["home"])
    turns = {"desk": u * LEGS["desk"], "open": LEGS["desk"] + LEGS["open"] * (v - v * v / 1.2), "home": w * w, "morning": w - 0.25 if w > 0.5 else w * w}.get(leg, 0.0)
    for r, rest in S["rotors"].items():
        r.rotation_euler = (rest[0], rest[1], rest[2] + math.radians(560) * turns)
    light(leg, u, clock, open_, max(ease(0.1, 0.7, out), three))
    heat = {}
    for w in SENTENCE:
        for i in route(w):
            heat[i] = heat.get(i, 0) + 1
    light_cells(set(route(SENTENCE[-1])), heat, leg, u, three)
    bpy.context.view_layer.update()


def aim_camera(shot):
    at, to, lens, sharp, depth = shot
    distance = (sharp - at).dot((to - at).normalized())
    camera(at, to, lens, depth / distance, distance)


def aim(points, away, lens, box, size):
    """A camera that looks along -away and holds all the points inside box = (left, top, right, bottom) of the frame."""
    w, h = size
    back = away.normalized()
    right = Vector((0, 0, 1)).cross(back).normalized()
    up = back.cross(right)
    fx = lens / 36 * (max(w, h) / w)                                          # Blender fits the sensor to the longer side
    fy = lens / 36 * (max(w, h) / h)
    middle = sum(points, Vector()) / len(points)
    x, y, d = 0.0, 0.0, 1.0
    for _ in range(60):                                                       # nudge until the box is filled
        at = middle + back * d + right * x + up * y
        seen = []
        for q in points:
            r = q - at
            z = -r.dot(back)
            seen.append((0.5 + fx * r.dot(right) / z, 0.5 - fy * r.dot(up) / z))
        lo, hi = [min(p[i] for p in seen) for i in (0, 1)], [max(p[i] for p in seen) for i in (0, 1)]
        grow = max((hi[0] - lo[0]) / (box[2] - box[0]), (hi[1] - lo[1]) / (box[3] - box[1]))
        d *= grow ** 0.8
        x += ((lo[0] + hi[0]) / 2 - (box[0] + box[2]) / 2) * d / fx * 0.8
        y -= ((lo[1] + hi[1]) / 2 - (box[1] + box[3]) / 2) * d / fy * 0.8
    return at, at - back * d, lens


def open_card():
    """The corners of the space the card takes up when it hangs in the open, taken apart."""
    return [local(CARD_OUT.x + i, CARD_OUT.y + j, CARD_OUT.z + k) for i in (-1.35, 1.35) for j in (-0.9, 0.9) for k in (-0.75, 2.35)]


def cameras(phone=False):
    """leg -> function(u) -> (position, target, lens, point in focus, depth). One path runs up to the chip and one away from
    it, so speed never jumps. depth is the f-stop times the distance: held still, the background stays equally soft."""
    stage("places", 0.0)
    m = S["card"]["die_anchor"].matrix_world
    x, y, n = (m.to_3x3().col[i].normalized() for i in range(3))
    silicon = [m @ Vector((i * GRID[0] / 2, j * GRID[1] / 2, GRID[2])) for i in (-1, 1) for j in (-1, 1)]
    if phone:                                                                 # the copy has the top of the frame
        tower = [local(i * 2.25, j * 1.1, k) for i in (-1, 1) for j in (-1, 1) for k in (0, 4.7)]
        layers = open_card()
        parts = [local(i, -3.6, k) for i in (-1.5, 1.35) for k in (0.55, 3.75)]
        turned = lambda x, y, z: local(x, y, z) - local(0, 0, 0)  # noqa: E731
        wide = aim(tower, Vector((-3.4, -16, 4.0)), 40, (0.13, 0.42, 0.93, 0.80), SIZE[True])
        near = aim(tower, Vector((-3.7, -14, 3.6)), 40, (0.07, 0.40, 0.96, 0.84), SIZE[True])
        front = aim(tower, turned(-0.4, -10, 1.6), 40, (0.0, 0.37, 1.0, 0.92), SIZE[True])
        stack = aim(layers, turned(-1.0, -10, 2.6), 42, (0.05, 0.34, 0.95, 0.92), SIZE[True])
        macro = aim(silicon, n * MACRO.z + y * MACRO.y + x * MACRO.x, 70, (0.05, 0.31, 0.95, 0.60), SIZE[True])
        three = aim(parts, turned(-0.5, -10, 1.8), 42, (0.06, 0.52, 0.95, 0.95), SIZE[True])
        rest = aim(tower, Vector((-3.4, -16, 4.0)), 40, (0.17, 0.51, 0.93, 0.86), SIZE[True])       # lower: the last copy is longer
    else:
        wide = (Vector((-3.7, -15.2, 4.5)), Vector((0.35, 0.8, 1.85)), 42)
        near = (Vector((-4.0, -12.2, 3.9)), Vector((0.75, 0.8, 2.05)), 42)
        front = (local(-1.4, -10.2, 3.3), local(-1.6, 0, 2.4), 45)
        stack = (local(-2.2, -12.2, 4.9), local(-1.55, -3.6, 2.35), 45)
        macro = aim(silicon, n * MACRO.z + y * MACRO.y + x * MACRO.x, 70, (0.385, 0.09, 0.945, 0.91), SIZE[False])
        three = (local(-1.9, -12.6, 4.5), local(-1.5, -3.2, 2.42), 45)
        rest = wide
    # While the card hangs in the open, and while the copy beside the three parts is read, the camera creeps closer. A film
    # that stops dead under a moving wheel feels stuck.
    drift = lambda shot: (shot[0].lerp(shot[1], 0.045), *shot[1:])  # noqa: E731
    pc, inside, hung = local(0, -0.6, 2.4), local(-0.4, 0.3, 2.6), local(CARD_OUT.x, CARD_OUT.y, CARD_OUT.z + 0.6)
    wide, near, front, stack, macro, three, rest = (
        (*shot, sharp, depth) for shot, sharp, depth in (
            (wide, pc, 20.0), (near, pc, 15.0), (front, inside, 10.0), (stack, hung, 4.0), (macro, m.translation, 2.2), (three, local(0, -3.6, 2.2), 4.2), (rest, pc, 20.0)))
    d, o, c = LEGS["desk"], LEGS["open"], LEGS["card"]
    p, h, g = LEGS["places"], LEGS["home"], LEGS["morning"]
    runs = {
        "in": [(0, wide, True), (d, near), (d + o * 0.9, front), (d + o + 0.74, stack), (d + o + sum(HANG), drift(stack)), (d + o + c, macro, True)],
        "out": [(0, macro, True), (p * 0.3, stack), (p * 0.7, three), (p, drift(three)), (p + h, rest), (p + h + g, rest)],
    }
    tracks = {}
    for name, keys in runs.items():
        tracks[name] = [Track(*[(t, float(v[i]) if i in (2, 4) else v[i], *still) for t, v, *still in keys]) for i in range(5)]
    starts = {"desk": ("in", 0), "open": ("in", d), "card": ("in", d + o), "places": ("out", 0), "home": ("out", p), "morning": ("out", p + h)}
    return {leg: (lambda u, run=tracks[r], at=at, w=LEGS[leg]: tuple(t(at + u * w) for t in run)) for leg, (r, at) in starts.items()}


# ------------------------------------------------------------------------------------------- output

RUNS = {"in": ("desk", "open", "card"), "out": ("places", "home", "morning")}


def grey_render():
    s = bpy.context.scene
    s.render.engine = "BLENDER_WORKBENCH"
    s.display.shading.light = "STUDIO"
    s.display.shading.color_type = "MATERIAL"
    s.display.shading.show_cavity = True
    s.display.shading.show_shadows = True
    for m in bpy.data.materials:
        b = next((n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None) if m.use_nodes else None
        if b:
            m.diffuse_color = (*[min(1, v * 2.2 + 0.06) for v in b.inputs["Base Color"].default_value[:3]], 1)


def shot_list(run):
    """(leg, u) of every frame of a run. The last frame of a leg is the first of the next, so it is drawn once."""
    out = []
    for leg in RUNS[run]:
        n = frames(leg)
        out += [(leg, i / n) for i in range(n)]
    return [*out, (RUNS[run][-1], 1.0)]


def draw(cams, leg, u, path, size, samples):
    stage(leg, u)
    aim_camera(cams[leg](u))
    if "--grey" in sys.argv:
        s = bpy.context.scene
        s.render.resolution_x, s.render.resolution_y = size
        s.render.filepath = path
        bpy.ops.render.render(write_still=True)
    else:
        shoot(path, size, samples)


def on_frame(point):
    """Where a point of the room lands in the current camera's frame: 0..1 from the left, 0..1 from the top."""
    from bpy_extras.object_utils import world_to_camera_view
    v = world_to_camera_view(bpy.context.scene, bpy.context.scene.camera, point)
    return [round(v.x, 5), round(1 - v.y, 5)]


def chip(cams, cut, size, samples):
    """The two pictures the page lights the chip with (src/scripts/chip.ts): every cell asleep, and every cell lit."""
    aim_camera(cams["places"](0.0))
    for name, power in (("chip", 0.0), ("chip-lit", POWER["chip"])):
        stage("places", 0.0)
        for o in S["die"]["cells"]:
            o.color = (*ORANGE, power)
        shoot(f"{WORK}/chip/{name}-{cut}.png", size, samples)


def share(size, samples):
    """The picture beside a link to the site: the card in the open on the right, the left free for the words of share.mjs."""
    stage("card", 0.56)
    at, to, lens = aim(open_card(), local(-2.2, -12.2, 4.9) - local(-1.55, -3.6, 2.35), 45, (0.505, 0.03, 0.975, 0.965), size)
    aim_camera((at, to, lens, local(CARD_OUT.x, CARD_OUT.y, CARD_OUT.z + 0.6), 4.0))
    shoot(f"{WORK}/share.png", size, samples)


def measure(cams, cut, size):
    """Writes what the page has to know about the pictures: the corners of the silicon, and where the three parts are."""
    s = bpy.context.scene
    s.render.resolution_x, s.render.resolution_y = size
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src", "assets", "film", "geometry.json")
    data = json.load(open(path)) if os.path.exists(path) else {}
    stage("places", 0.0)
    aim_camera(cams["places"](0.0))
    bpy.context.view_layer.update()
    m = S["card"]["die_anchor"].matrix_world
    corners = [on_frame(m @ Vector((x * GRID[0] / 2, y * GRID[1] / 2, GRID[2]))) for x, y in ((-1, 1), (1, 1), (1, -1), (-1, -1))]
    stage("places", 0.85)
    aim_camera(cams["places"](0.85))
    bpy.context.view_layer.update()
    parts = {"System RAM": S["board"]["sticks"], "Mapped files": [S["board"]["ssd"]]}
    marks = {}
    for name, pivots in parts.items():
        meshes = [o for p in pivots for o in p.children_recursive if o.type == "MESH"]
        spots = []
        for o in meshes:
            points = np.empty(len(o.data.vertices) * 3, np.float32)
            o.data.vertices.foreach_get("co", points)
            points = points.reshape(-1, 3)
            spots += [on_frame(o.matrix_world @ Vector(q)) for q in points[:: max(1, len(points) // 3000)]]
        marks[name] = min(spots, key=lambda q: 0.9 * q[0] + q[1])   # the name stands on the part's upper left end
    # The first of the memory chips beside the processor; in the upright cut the last, because the drive hangs over the first.
    chip, x, y = ("memory_7", 4, 3) if cut == "phone" else ("memory_0", -3.5, 4.5)
    marks["GPU memory"] = on_frame(bpy.data.objects[chip].matrix_world @ Vector((x * MM, y * MM, 1.1 * MM)))
    data[cut] = {"corners": corners, "parts": marks}
    json.dump(data, open(path, "w"), indent=2)
    print("NOTE", cut, json.dumps(data[cut]), flush=True)


if __name__ == "__main__":
    args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    phone, grey = "--phone" in args, "--grey" in args
    option = lambda name, default: type(default)(args[args.index(name) + 1]) if name in args else default  # noqa: E731
    build()
    if grey:
        grey_render()
    cams = cameras(phone)
    cut = ("phone" if phone else "desk") + ("_grey" if grey else "")
    w, h = SIZE[phone]
    k = option("--scale", 1.0)
    size = (int(w * k) // 2 * 2, int(h * k) // 2 * 2)
    if "chip" in args:
        chip(cams, "phone" if phone else "desk", size, option("--samples", 192))
    if "share" in args:
        share((int(2400 * k), int(1260 * k)), option("--samples", 192))
    if "measure" in args:
        measure(cams, "phone" if phone else "desk", size)
    if "time" in args:                                                        # what a frame costs, and what of that is samples
        stage("card", 0.55)
        aim_camera(cams["card"](0.55))
        for n in (1, 1, 16, 64):
            shoot(f"{WORK}/look/time.png", size, n)
    if "look" in args:
        for a in (a for a in args if ":" in a):
            leg, u = a.split(":")
            draw(cams, leg, float(u), f"{WORK}/look/{cut}_{leg}_{float(u):.2f}.png", size, option("--samples", 96))
    if "render" in args:
        run = args[args.index("render") + 1]
        step, first, last = option("--every", 1), option("--from", 0), option("--until", 10_000)
        for i, (leg, u) in list(enumerate(shot_list(run)))[first : last + 1 : step]:
            path = f"{WORK}/frames/{cut}/{run}_{i:04d}.png"
            if "--fresh" in args or not os.path.exists(path):
                draw(cams, leg, u, path, size, option("--samples", 32))
