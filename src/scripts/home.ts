// illatio.dev: what the block of 512 experts shows at every point of the page. scrollcraft's act progress says where
// the reader is; this file turns it into lit experts and camera shots. The 2D fields in the HTML always carry the same
// state, so they can take over at any moment: without WebGL, with reduced motion, or on a screen too short to pin.
import { actProgress, reduceMotion } from './engine';
import { EXPERTS, normalize, paint, route } from './router';
import { mountBlock, type Block, type BlockState } from './scene/block';
import { SLAB_GAP, fit, project, type Box, type Shot } from './scene/camera';
import { awakeAt } from './scene/cutaway';
import {
  CLOSE,
  GUILD,
  HERO,
  HUSH,
  PEAK,
  QUIET,
  WORDS_END,
  WORDS_START,
  type Shots,
} from './scene/shots';
import type { Key } from './scene/timeline';

const find = <T extends HTMLElement = HTMLElement>(selector: string) =>
  document.querySelector<T>(selector)!;
const all = (selector: string) => [...document.querySelectorAll<HTMLElement>(selector)];
const clamp01 = (x: number) => Math.min(1, Math.max(0, x));
const smooth = (from: number, to: number, x: number) => {
  const t = clamp01((x - from) / (to - from));
  return t * t * (3 - 2 * t);
};

const poster = find('[data-poster]');
const track = find('[data-flight-track]');
const hero = find('.hero');
const quiet = find('.quiet');
const peak = find('#sparse');
const guild = find('.guild');
const close = find('#start');
const peakStage = find('[data-peak-stage]');
const input = find<HTMLInputElement>('#route-word');
const result = find('#route-result');
const touchedOut = find('[data-touched]');
const traceOut = find('[data-trace-count]');
const tokens = all('[data-token]');
const tierItems = all('[data-tier]');
const fields = {
  hero: all('#hero-field > i'),
  peak: all('#peak-field > i'),
  tiers: all('.tiers .field > i'),
  trace: all('#trace-field > i'),
};

let block: Block | null = null;

/** Runs fn now and whenever scrollcraft publishes new progress for the act. Nothing runs while the page is still. */
function onProgress(act: HTMLElement, fn: () => void) {
  new MutationObserver(fn).observe(act, { attributeFilter: ['style'] });
  fn();
}

/* ------------------------------------------------------------------ words -- */
const HERO_WORDS = (find('h1').textContent ?? '').trim().split(/\s+/);
const heroRoutes = HERO_WORDS.map(route);
const routes = tokens.map((t) => route(t.textContent ?? ''));
const EVERYONE = Array.from({ length: EXPERTS }, (_, i) => i);
const NO_HEAT = new Map<number, number>();
const addHeat = (heat: Map<number, number>, experts: number[]) => {
  for (const e of experts) heat.set(e, (heat.get(e) ?? 0) + 1);
};

// The visitor's own trace: every expert their words reached on this page, in the order the words came.
const trail = new Map<number, number>();
const steps: number[][] = [];
const seen = new Set<string>();
function remember(word: string) {
  const w = normalize(word);
  if (!w || seen.has(w)) return;
  seen.add(w);
  steps.push(route(w));
  addHeat(trail, route(w));
  traceOut.textContent = String(trail.size);
  paint(fields.trace, [], trail);
}

let heroOn = heroRoutes[0];
function readHero() {
  const word = Math.floor(actProgress(hero) * HERO_WORDS.length);
  const on = heroRoutes[Math.min(HERO_WORDS.length - 1, word)];
  if (on === heroOn) return;
  heroOn = on;
  paint(fields.hero, heroOn);
}

/* ------------------------------------------------------------------- peak -- */
// Every expert wakes, all of them go dark, then the sentence is routed word by word and leaves a heat trace. The last
// word stays lit: its ten are the ones the closing beat, and then the Guild section, talk about.
const DENSE_END = 0.14;
const short = matchMedia('(max-height: 520px)');
/** How far the light has risen through the block, 0..1. It fills from the plate, holds, and drains back. */
const denseAt = (p: number) => smooth(0, 0.075, p) * (1 - smooth(DENSE_END - 0.02, WORDS_START, p));
let peakKey = '';
let peakOn: number[] = [];
let peakHeat = NO_HEAT;

function readPeak() {
  // Too short to pin: the section scrolls past as one still picture, so show the finished sentence.
  const p = short.matches ? WORDS_END - 0.01 : actProgress(peak);
  const word = Math.floor(((p - WORDS_START) / (WORDS_END - WORDS_START)) * tokens.length);
  const step = p < DENSE_END ? -2 : p < WORDS_START ? -1 : Math.min(tokens.length - 1, word);
  const typed = normalize(input.value);
  // In 3D the light moves through the layers and the count moves with it; the 2D field is all on or all off.
  const awake = typed || step >= 0 ? 0 : block ? awakeAt(denseAt(p)) : step === -2 ? EXPERTS : 0;
  const key = `${step}|${typed}|${awake}`;
  if (key === peakKey) return;
  peakKey = key;
  peakStage.setAttribute('data-sc-verify-state', key);

  peakHeat = new Map();
  for (let i = 0; i <= step; i++) {
    addHeat(peakHeat, routes[i]);
    remember(tokens[i].textContent ?? '');
  }
  const dense = step === -2 && !typed;
  peakOn = typed ? route(typed) : (routes[step] ?? []);
  tokens.forEach((t, i) => {
    t.classList.toggle('is-past', i < step);
    t.classList.toggle('is-now', i === step);
  });
  // The number is always the experts you can see coloured, the word you typed included.
  touchedOut.textContent = String(awake || new Set([...peakHeat.keys(), ...peakOn]).size);
  peakStage.classList.toggle('is-dense', dense);
  paint(fields.peak, dense ? EVERYONE : peakOn, dense ? undefined : peakHeat);
  paint(fields.tiers, peakOn.length ? peakOn : routes[routes.length - 1], peakHeat);
}

let typing = 0;
input.addEventListener('input', () => {
  readPeak();
  block?.wake();
  // The sentence is read out by screen readers, so it waits until the word is finished.
  clearTimeout(typing);
  typing = window.setTimeout(() => {
    const typed = normalize(input.value);
    remember(typed);
    result.textContent = typed
      ? `By hash, “${typed}” goes to experts ${route(typed)
          .sort((a, b) => a - b)
          .join(', ')}, plus the shared expert.`
      : '';
  }, 600);
});
find('[data-try]').addEventListener('submit', (e) => {
  e.preventDefault();
  remember(input.value);
  if (matchMedia('(pointer: coarse)').matches) input.blur(); // Puts the keyboard away.
});

/* ------------------------------------------------------------------ in 3D -- */
const narrow = matchMedia('(max-width: 860px)');
const slots = (...names: string[]) => names.map((name) => find(`[data-slot="${name}"]`));

/** A slot's box inside the stage it is pinned to (or inside `frame`), less a margin: nothing touches the copy. */
function slot(name: string, frame?: HTMLElement, m = narrow.matches ? 7 : 12): Box {
  const [el] = slots(name);
  const r = el.getBoundingClientRect();
  const f = (frame ?? el.closest<HTMLElement>('[data-sc-stage]')!).getBoundingClientRect();
  return { x: r.left - f.left + m, y: r.top - f.top + m, w: r.width - 2 * m, h: r.height - 2 * m };
}

let flightHeight = 0;
let guildTop = 0;
/** The Guild slot. The tier names are positioned from its corner, so this one has no margin taken off. */
let tierBox: Box = { x: 0, y: 0, w: 0, h: 0 };
/** Scroll positions between which the block is dark: the silence before every light comes on. */
let dark = [Infinity, Infinity];
const flightPosition = () => actProgress(track) * (flightHeight + innerHeight) - innerHeight;

function flightKeys(): Key[] {
  const top = track.getBoundingClientRect().top;
  const vh = innerHeight;
  const small = narrow.matches;
  flightHeight = track.offsetHeight;
  const at = (el: HTMLElement) => el.getBoundingClientRect().top - top;
  /** Scroll position at which a pinned act has reached progress p. */
  const pinned = (act: HTMLElement, p: number) => at(act) + p * (act.offsetHeight - vh);
  const keys = (act: HTMLElement, shots: Shots, box: Box) =>
    shots.map(([p, pose, zoom]) => ({ at: pinned(act, p), shot: fit(pose, box, zoom) }));

  const heroEnd = pinned(hero, 1);
  const peakStart = pinned(peak, 0);
  const peakBox = slot('peak');
  const middle = at(quiet) + quiet.offsetHeight / 2 - vh / 2;
  const behind = { x: 0, y: vh * 0.16, w: innerWidth, h: vh * 0.68 };
  // On phones the copy runs straight across the block, so it goes dark and steps back until the copy has passed.
  const statement = small
    ? [
        { at: heroEnd + vh * 0.16, shot: fit(HUSH, behind, 1.1) },
        { at: peakStart - vh * 0.42, shot: fit({ ...HUSH, yaw: QUIET.yaw }, behind, 1.3) },
      ]
    : [{ at: middle, shot: fit(QUIET, peakBox) }];
  dark = small ? [heroEnd + vh * 0.03, peakStart] : [peakStart - vh * 0.5, peakStart];
  tierBox = slot('guild', undefined, 0);
  guildTop = pinned(guild, 0);
  return [
    ...keys(hero, HERO, slot('hero')),
    ...statement,
    ...keys(peak, PEAK, peakBox),
    // Room for the tier names beside the slabs.
    ...keys(guild, GUILD, { ...slot('guild'), w: tierBox.w - (small ? 118 : 192) }),
  ];
}

function flightState(): BlockState {
  const at = flightPosition();
  const p = actProgress(peak);
  if (at < dark[1]) return { on: at < dark[0] ? heroOn : [], heat: NO_HEAT, dense: 0, open: 0 };
  const typed = normalize(input.value) !== '';
  return {
    on: peakOn,
    heat: peakHeat,
    dense: typed ? 0 : denseAt(p),
    // The sentence is over: open the block so that everything it touched can be seen, until the slabs form.
    open: typed ? 0 : smooth(WORDS_END, WORDS_END + 0.06, p) * (1 - smooth(0, 0.6, slabs)),
  };
}

let slabs = 0;
/** The tier names follow their slabs. */
function placeTiers(shot: Shot) {
  slabs = shot.split;
  const shown = smooth(0.55, 0.95, shot.split);
  if (!shown && tierItems[0]?.style.opacity === '0') return;
  const step = 1 + shot.spread;
  const edge = 3.5 * step + 0.5;
  const gap = shot.split * SLAB_GAP;
  // While the section is still sliding in, its stage has not caught up with the block yet.
  const sliding = Math.max(0, guildTop - flightPosition());
  [3.5 * step + gap, 1.5 * step, -2 * step - gap].forEach((y, i) => {
    let right = -Infinity;
    let height = 0;
    for (const [x, z] of [
      [edge, edge],
      [edge, -edge],
      [-edge, edge],
      [-edge, -edge],
    ]) {
      const [px, py] = project(shot, x, y, z);
      if (px > right) {
        right = px;
        height = py;
      }
    }
    const item = tierItems[i];
    item.style.opacity = shown.toFixed(3);
    item.style.transform = `translate3d(${(right - tierBox.x).toFixed(1)}px, ${(height - tierBox.y - sliding).toFixed(1)}px, 0)`;
  });
}

const closePosition = () => actProgress(close) * (close.offsetHeight + innerHeight);

function closeKeys(): Key[] {
  const box = slot('close', find('[data-close-view]'));
  const middle = (close.offsetHeight + innerHeight) / 2;
  return CLOSE.map(([p, pose, zoom]) => ({ at: p * middle, shot: fit(pose, box, zoom) }));
}

/** The trace writes itself again as the last section arrives, one word at a time, while the block opens. */
function closeState(): BlockState {
  const arrived = clamp01((closePosition() - innerHeight * 0.35) / (innerHeight * 0.55));
  const heat = new Map<number, number>();
  for (const step of steps.slice(0, Math.ceil(arrived * steps.length))) addHeat(heat, step);
  return { on: [], heat, dense: 0, open: smooth(0.1, 0.7, arrived) };
}

/* ------------------------------------------------------------------ start -- */
HERO_WORDS.forEach(remember);
onProgress(hero, readHero);
onProgress(peak, readPeak);
short.addEventListener('change', readPeak);

function flat() {
  block = null;
  poster.classList.remove('is-3d');
  poster.classList.add('is-flat');
  for (const item of tierItems) item.removeAttribute('style');
  readPeak();
}
if (!reduceMotion)
  block = mountBlock(
    [
      {
        host: find('[data-flight-view]'),
        position: flightPosition,
        keys: flightKeys,
        state: flightState,
        watch: [track, ...slots('hero', 'peak', 'guild')],
        paper: 0,
        after: placeTiers,
      },
      {
        host: find('[data-close-view]'),
        position: closePosition,
        keys: closeKeys,
        state: closeState,
        watch: slots('close'),
        paper: 1,
      },
    ],
    flat,
  );
if (block) {
  poster.classList.add('is-3d');
  readPeak();
} else flat();

// A link inside a pinned cue can take focus while its cue is still closed, and centring it cannot open a pinned act.
// Go to the scroll position where that cue is open instead. One frame later, so it lands after the engine's own handler.
document.addEventListener('focusin', (e) => {
  const cue = (e.target as Element).closest<HTMLElement>('[data-sc-cue]');
  const act = cue?.closest<HTMLElement>('[data-sc-act="pin"]');
  if (!cue || !act || Number(getComputedStyle(cue).opacity) > 0.85) return;
  const [from, to = 1] = (cue.dataset.scCue ?? '0').trim().split(/\s+/).map(Number);
  requestAnimationFrame(() => {
    const r = act.getBoundingClientRect();
    const p = (Math.max(from, 0) + Math.min(to, 1)) / 2;
    scrollTo({ top: r.top + scrollY + p * (r.height - innerHeight), behavior: 'instant' });
  });
});
