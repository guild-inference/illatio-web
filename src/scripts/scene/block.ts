// The one block of 512 experts. It owns a single canvas, moves it to whichever part of the page is on screen,
// eases towards the state it is given, and draws only while something is changing. At rest it costs nothing.
import type { Shot } from './camera';
import { createPace } from './pace';
import { createRenderer } from './renderer';
import { timeline, type Key } from './timeline';

const EXPERTS = 512;
/** Antialiasing keeps four samples of every pixel, so a very large window gets a slightly coarser block. */
const MAX_PIXELS = 6e6;

export interface BlockState {
  /** Experts lit by the current word. */
  on: number[];
  /** How many earlier words reached each expert. */
  heat: Map<number, number>;
  /** 0..1, every expert awake. */
  dense: number;
  /** 0..1, opened up to show everything that was touched. */
  open: number;
}

/** A stretch of the page the block lives in. */
export interface Leg {
  host: HTMLElement;
  /** Scroll position within the leg, in CSS px, from scrollcraft's published progress. */
  position: () => number;
  /** Camera shots, rebuilt whenever the layout changes. */
  keys: () => Key[];
  state: () => BlockState;
  /** Elements whose size decides the shots. */
  watch: HTMLElement[];
  /** 0 on the dark ground, 1 on paper. */
  paper: number;
  /** Called after each drawn frame, for copy that follows the block. */
  after?: (shot: Shot) => void;
}

export interface Block {
  /** Something the block depends on changed: draw until it settles again. */
  wake: () => void;
}

const approach = (from: number, to: number, dt: number, tau: number) => {
  const next = to + (from - to) * Math.exp(-dt / tau);
  return Math.abs(next - to) < 0.002 ? to : next;
};

export function mountBlock(legs: Leg[], onLost: () => void): Block | null {
  const canvas = document.createElement('canvas');
  const renderer = createRenderer(canvas);
  if (!renderer) return null;
  canvas.setAttribute('aria-hidden', 'true');

  const shots = legs.map(() => null as ((at: number) => Shot) | null);
  const near = legs.map(() => false);
  const cells = new Float32Array(EXPERTS * 2);
  const shown = new Float32Array(EXPERTS * 2);
  let active = -1;
  let width = 0;
  let height = 0;
  let drawnFor = 0;
  let at = 0;
  let dense = 0;
  let open = 0;
  let snap = true;
  let raf = 0;
  let last = 0;
  let born = 0;
  let dead = false;
  const pace = createPace();
  const lean = { x: 0, y: 0, tx: 0, ty: 0 };

  function size() {
    const host = legs[active].host;
    width = host.clientWidth;
    height = host.clientHeight;
    drawnFor = devicePixelRatio || 1;
    const fits = Math.sqrt(MAX_PIXELS / Math.max(1, width * height));
    renderer!.resize(width, height, Math.min(drawnFor, pace.ratio, fits));
  }

  function measure() {
    legs.forEach((leg, i) => (shots[i] = timeline(leg.keys())));
    if (active >= 0) size();
    wake();
  }

  function enter(i: number) {
    active = i;
    legs[i].host.append(canvas);
    size();
    snap = true;
    wake();
  }

  /** Eases every expert towards its target. Returns true while any of them is still moving. */
  function easeCells({ on, heat }: BlockState, dt: number): boolean {
    let moving = false;
    const lit = new Set(on);
    for (let i = 0; i < EXPERTS; i++) {
      const wantOn = lit.has(i) ? 1 : 0;
      const wantHeat = Math.min(heat.get(i) ?? 0, 3) / 3;
      if (snap) {
        cells[i * 2] = wantOn;
        cells[i * 2 + 1] = wantHeat;
        continue;
      }
      if (cells[i * 2] !== wantOn) {
        cells[i * 2] = approach(cells[i * 2], wantOn, dt, wantOn ? 70 : 130);
        moving = true;
      }
      if (cells[i * 2 + 1] !== wantHeat) {
        cells[i * 2 + 1] = approach(cells[i * 2 + 1], wantHeat, dt, 180);
        moving = true;
      }
    }
    if (canvas.dataset.lit !== String(lit.size)) canvas.dataset.lit = String(lit.size);
    return moving;
  }

  function frame(now: number) {
    raf = 0;
    if (active < 0 || dead) return;
    const dt = last ? Math.min(now - last, 64) : 16;
    // Sharper or coarser: the window may also have moved to a display with other pixels.
    if ((last && pace.tick(dt)) || drawnFor !== (devicePixelRatio || 1)) size();
    last = now;

    const leg = legs[active];
    const shotAt = shots[active];
    if (!shotAt) return;
    const state = leg.state();
    const target = leg.position();
    if (snap) at = target;
    else at = Math.abs(target - at) < 0.3 ? target : approach(at, target, dt, 90);
    let moving = at !== target;
    if (easeCells(state, dt)) moving = true;
    dense = snap ? state.dense : approach(dense, state.dense, dt, 60);
    open = snap ? state.open : approach(open, state.open, dt, 60);
    if (dense !== state.dense || open !== state.open) moving = true;
    lean.x = approach(lean.x, lean.tx, dt, 160);
    lean.y = approach(lean.y, lean.ty, dt, 160);
    if (lean.x !== lean.tx || lean.y !== lean.ty) moving = true;

    // The block arrives once, on the first screen: it closes up while its lights come on.
    if (!born) born = active === 0 && target < height * 0.5 ? now : -1;
    const age = born < 0 ? 1 : Math.min(1, (now - born) / 1400);
    if (age < 1) moving = true;
    const settle = 1 - (1 - age) ** 4;

    const shot = shotAt(at);
    shot.yaw += lean.x * 0.07 - (1 - settle) * 0.5;
    shot.pitch += lean.y * 0.045;
    shot.spread += (1 - settle) * 0.45;
    const glow = Math.min(1, Math.max(0, age * 2.2 - 0.9));
    if (glow < 1) for (let i = 0; i < cells.length; i++) shown[i] = cells[i] * glow;
    renderer!.render({
      ...shot,
      cells: glow < 1 ? shown : cells,
      dense,
      open,
      paper: leg.paper,
      alpha: Math.min(1, age * 2.5),
    });
    leg.after?.(shot);
    snap = false;
    if (moving) raf = requestAnimationFrame(frame);
    else {
      last = 0;
      pace.rest();
    }
  }

  function wake() {
    if (!raf && active >= 0 && !dead && !document.hidden) raf = requestAnimationFrame(frame);
  }

  const seen = new IntersectionObserver(
    (entries) => {
      for (const e of entries) near[legs.findIndex((l) => l.host === e.target)] = e.isIntersecting;
      const next = near.indexOf(true);
      if (next < 0) {
        active = -1;
        cancelAnimationFrame(raf);
        raf = 0;
        last = 0;
      } else if (next !== active) enter(next);
    },
    { rootMargin: '10% 0px' },
  );
  const sized = new ResizeObserver(measure);
  // scrollcraft writes each act's progress to its style attribute; that write is what wakes the block.
  const scrolled = new MutationObserver(wake);
  for (const { host, watch } of legs) {
    seen.observe(host);
    for (const el of [host, ...watch]) sized.observe(el);
    scrolled.observe(host.closest<HTMLElement>('[data-sc-act]') ?? host, {
      attributeFilter: ['style'],
    });
  }
  document.fonts?.ready.then(measure);
  document.addEventListener('visibilitychange', wake);
  if (matchMedia('(hover: hover) and (pointer: fine)').matches)
    addEventListener(
      'pointermove',
      (e) => {
        lean.tx = (e.clientX / innerWidth) * 2 - 1;
        lean.ty = (e.clientY / innerHeight) * 2 - 1;
        wake();
      },
      { passive: true },
    );
  canvas.addEventListener('webglcontextlost', () => {
    dead = true;
    canvas.remove();
    seen.disconnect();
    sized.disconnect();
    scrolled.disconnect();
    onLost();
  });
  return { wake };
}
