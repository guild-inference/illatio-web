// illatio.dev: what the chip shows at every point of the page. scrollcraft plays the film and cues the copy; this file
// routes words to experts and lights them, on the chip in the film and in the 2D field that stands in for it.
import { LIGHT, startOf, weightOf } from '../lib/legs';
import { mountChip, type Chip } from './chip';
import { reduceMotion } from './engine';
import { EXPERTS, normalize, paint, route } from './router';
import { legAt, onMove, plain } from './stage';

const find = <T extends HTMLElement = HTMLElement>(selector: string) =>
  document.querySelector<T>(selector)!;
const all = (selector: string) => [...document.querySelectorAll<HTMLElement>(selector)];
const smooth = (from: number, to: number, x: number) => {
  const t = Math.min(1, Math.max(0, (x - from) / (to - from)));
  return t * t * (3 - 2 * t);
};

const poster = find('[data-poster]');
const film = find('[data-film]');
const peak = find('[data-peak]');
const input = find<HTMLInputElement>('#route-word');
const result = find('#route-result');
const nowOut = find('[data-now]');
const touchedOut = find('[data-touched]');
const strip = find('[data-trace]');
const traceOut = find('[data-trace-count]');
const tokens = all('[data-token]');
const fields = {
  peak: all('#peak-field > i'),
  tiers: all('.tier .field > i'),
  trace: all('#trace-field > i'),
};

/* -------------------------------------------------------------------- words -- */
const routes = tokens.map((t) => route(t.textContent ?? ''));
const EVERYONE = Array.from({ length: EXPERTS }, (_, i) => i);
const addHeat = (heat: Map<number, number>, experts: number[]) => {
  for (const e of experts) heat.set(e, (heat.get(e) ?? 0) + 1);
};

// Every expert the words on this page reached, the visitor's own included.
const trail = new Map<number, number>();
const seen = new Set<string>();
function remember(word: string) {
  const w = normalize(word);
  if (!w || seen.has(w)) return;
  seen.add(w);
  addHeat(trail, route(w));
  traceOut.textContent = String(trail.size);
  paint(fields.trace, [], trail);
}

/* --------------------------------------------------------------------- chip -- */
// Every expert lights up, all of them go dark, then the sentence is routed word by word and leaves a trace. The last word
// stays lit: its ten are the ones the closing beat, and then the Guild section, talk about.
const LENGTH = weightOf('chip');
let chip: Chip | null = null;
let shown = '';

/** How far the reader is through the chip's leg of the film, in viewport heights. */
function chipAt(): number {
  if (plain.matches) return LENGTH; // The ordinary page shows the finished sentence.
  const [leg, p] = legAt();
  return leg === 'chip' ? p * LENGTH : startOf(leg) < startOf('chip') ? 0 : LENGTH;
}

function readChip() {
  const at = chipAt();
  const typed = at < LIGHT.dark ? '' : normalize(input.value); // Before that the field to type in is not there yet.
  const step = LIGHT.words.filter((start) => start <= at).length - 1; // -1 until the first word
  const dense = at < (LIGHT.fade + LIGHT.dark) / 2;
  // The light rises through the chip, holds, and drains again.
  const level = smooth(LIGHT.rise, LIGHT.full, at) * (1 - smooth(LIGHT.fade, LIGHT.dark, at));
  const rows = Math.round(level * 16);
  chip?.zoom(at / LENGTH);
  const key = `${step}|${typed}|${rows}|${dense}`;
  if (key === shown) return;
  shown = key;
  peak.setAttribute('data-sc-verify-state', key);

  const heat = new Map<number, number>();
  for (let i = 0; i <= step; i++) {
    addHeat(heat, routes[i]);
    remember(tokens[i].textContent ?? '');
  }
  const on = typed ? route(typed) : (routes[step] ?? []);
  tokens.forEach((t, i) => {
    t.classList.toggle('is-past', i < step || (i === step && !!typed));
    t.classList.toggle('is-now', i === step && !typed); // Orange is the word whose cells are lit.
  });
  peak.classList.toggle('is-dense', dense);
  chip?.light({ rows, on, heat });
  paint(fields.peak, dense ? EVERYONE : on, dense ? undefined : heat);
  paint(fields.tiers, on.length ? on : routes[routes.length - 1], heat);
  // The numbers are always the experts you can see coloured, the word you typed included.
  nowOut.textContent = String(on.length);
  touchedOut.textContent = String(new Set([...heat.keys(), ...on]).size);
}

let typing = 0;
input.addEventListener('input', () => {
  readChip();
  // The sentence is read out by screen readers, so it waits until the word is finished.
  clearTimeout(typing);
  typing = window.setTimeout(() => {
    const typed = normalize(input.value);
    if (typed) strip.hidden = false; // From now on there is a trace of the visitor's own at the end of the page.
    result.textContent = typed
      ? `By hash, “${typed}” goes to experts ${route(typed).join(', ')}, plus the shared expert.`
      : '';
  }, 600);
});
// A word joins the trace once it is finished: when the field is left, or when the reader moves on.
input.addEventListener('change', () => remember(input.value));
onMove(() => {
  if (legAt()[0] !== 'chip') remember(input.value);
});
find('[data-try]').addEventListener('submit', (e) => {
  e.preventDefault();
  remember(input.value);
  if (matchMedia('(pointer: coarse)').matches) input.blur(); // Puts the keyboard away.
});

/* -------------------------------------------------------------------- start -- */
/** The 2D field takes over: with reduced motion, without WebGL, or when the chip's pictures cannot be loaded. */
function flat() {
  chip = null;
  poster.classList.remove('is-lit');
  shown = '';
  readChip();
}
if (!reduceMotion) chip = mountChip(find<HTMLCanvasElement>('[data-chip]'), film, flat);
poster.classList.toggle('is-lit', chip !== null);
onMove(readChip);
plain.addEventListener('change', readChip);
readChip();
