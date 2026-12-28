// The film's stage: which cut a window gets, where the reader is in the film, and keeping both right when the window
// changes. The engine plays the clips and fades the copy; nothing here runs while the page is still.
import { FRAME, PLAIN, PORTRAIT, clip as clipOf } from '../lib/film';
import { LEGS, TRACK, startOf, weightOf, type Leg } from '../lib/legs';
import { reduceMotion } from './engine';

const film = document.querySelector<HTMLElement>('[data-film]')!;
const spacer = film.querySelector<HTMLElement>('[data-sc-spacer]')!;
/** Asks anew every time: while a window is changing, Safari gives a query made earlier its old answer. */
const fits = (query: string) => matchMedia(query).matches;
interface Playhead {
  el: Element;
  cur: number;
  target: number;
  primed?: boolean;
}
const engine = window.ScrollCraft as unknown as {
  instances: { layout(): void; read(): void; clips: Playhead[] }[];
};
// The engine also writes its place on <html>. Nobody reads it there, and every write restyles the whole page.
const page = document.documentElement.style;
const write = page.setProperty;
page.setProperty = (name, ...rest) => {
  if (!name.startsWith('--sc-seg')) write.call(page, name, ...rest);
};
/** Too short for copy over a picture: home-flat.css makes it an ordinary page, without the film. */
export const plain = matchMedia(PLAIN);

/* -------------------------------------------------------------- the reader -- */
/** One viewport height as the engine measures it. It sizes the spacer with it, so the spacer knows. */
const unit = () => spacer.offsetHeight / (TRACK + 1);
const start = () => film.getBoundingClientRect().top + scrollY;
const goTo = (at: number) => scrollTo({ top: start() + at * unit(), behavior: 'instant' });

/** The leg of the film on screen, and how far through it the reader is, 0..1. */
export const legAt = (): [Leg, number] => [
  LEGS[Number(film.style.getPropertyValue('--sc-seg'))]?.name ?? LEGS[0].name,
  Number(film.style.getPropertyValue('--sc-segp')),
];

/** Runs fn whenever the reader has moved through the film. */
export function onMove(fn: () => void) {
  let last = '';
  new MutationObserver(() => {
    const now = legAt().join();
    if (now === last) return;
    last = now;
    fn();
  }).observe(film, { attributeFilter: ['style'] });
}

/* --------------------------------------------------------------- the cuts -- */
interface Clip {
  video: HTMLVideoElement;
  leg: string;
  wanted: string;
  fetching: string;
  failed?: boolean;
}
const clips = [...film.querySelectorAll('video')].map((video): Clip => ({
  video,
  leg: video.closest<HTMLElement>('[data-leg]')!.dataset.leg!,
  wanted: '',
  fetching: '',
}));

/** Whether this visitor gets the film in 4K. No clip is fetched before that is known. */
let fine: boolean | null = null;
export const inFine = () => fine === true;
/** The clip on screen comes first, by itself: that is soonest, and shows how fast the line is before the others are asked for. */
let first = true;

/** 4K is for windows with the pixels to show it, on machines that decode it without effort. */
async function wants4K(): Promise<boolean> {
  const { connection: line } = navigator as Navigator & {
    connection?: { saveData?: boolean; effectiveType?: string };
  };
  if (line?.saveData || (line?.effectiveType ?? '4g') !== '4g') return false;
  const { light, fine } = FRAME[fits(PORTRAIT) ? 'phone' : 'desk'];
  // The film covers the window, so it can be wider than the window is.
  const across = Math.max(innerWidth, (innerHeight * light[0]) / light[1]) * devicePixelRatio;
  if (across < 1.2 * light[0]) return false;
  const asked = navigator.mediaCapabilities?.decodingInfo({
    type: 'file',
    video: {
      contentType: 'video/mp4; codecs="hvc1.2.4.L153.B0"',
      width: fine[0],
      height: fine[1],
      bitrate: 4e7,
      framerate: 60,
    },
  });
  const tooLate = new Promise<undefined>((done) => setTimeout(done, 1000));
  const able = await Promise.race([asked?.catch(() => undefined), tooLate]);
  return Boolean(able?.smooth && able.powerEfficient);
}

/** Puts another file into a clip. The still stands underneath until it is in. */
async function replace(clip: Clip) {
  const { video, wanted } = clip;
  if (!wanted || clip.fetching === wanted) return;
  clip.fetching = wanted;
  try {
    const response = await fetch(wanted);
    if (!response.ok || clip.wanted !== wanted) return;
    const blob = await response.blob();
    const old = video.src;
    if (clip.wanted !== wanted) return;
    video.src = URL.createObjectURL(blob);
    URL.revokeObjectURL(old);
  } catch {
    // Offline: the clip that is there keeps playing, cropped.
  } finally {
    if (clip.fetching === wanted) clip.fetching = '';
  }
}
/** Replaces a clip that arrived in the wrong shape. One in the wrong size may stay. */
function recut(clip: Clip) {
  const { videoWidth: w, videoHeight: h } = clip.video;
  if (w && h && h > w !== fits(PORTRAIT)) replace(clip);
}

/**
 * The engine offers the phone clip to every touch screen. Ours is upright, so the shape of the window decides instead.
 * It fetches nothing for an empty address.
 */
function chooseCut() {
  const none = fine === null || fits(PLAIN);
  const cut = fits(PORTRAIT) ? 'phone' : 'desk';
  const alone = first && clips.find((c) => c.leg === legAt()[0]);
  for (const clip of clips) {
    clip.wanted = none || (alone && alone !== clip) ? '' : clipOf(clip.leg, cut, inFine());
    clip.video.dataset.scSrc = clip.video.dataset.scSrcMobile = clip.wanted;
    recut(clip);
  }
}
/** Tells the engine, which looks for clips to fetch whenever it reads the scroll. */
function ask() {
  chooseCut();
  engine.instances[0]?.read();
}
function askForTheRest() {
  if (!first) return;
  first = false;
  ask();
}
/** The legs to come are fetched in the light size. */
function goLight() {
  fine = false;
  chooseCut();
}
/** What fetching a clip took says how fast the line is. A leg has up to 12 MB in 4K, so a slow one would come too late. */
function timeTheLine(address: string) {
  const [load] = performance.getEntriesByName(
    new URL(address, location.href).href,
  ) as PerformanceResourceTiming[];
  if (!load) return;
  const megabits = (load.encodedBodySize * 8) / 1000 / (load.responseEnd - load.responseStart);
  if (megabits < 20) goLight();
}
for (const clip of clips) {
  // Safari often shows nothing of a loaded clip until its second frame is due, so the still shines through: broad daylight,
  // where the night should end. If it has to report every frame, it shows every frame.
  const report = () => clip.video.requestVideoFrameCallback?.(report);
  report();
  clip.video.addEventListener('loadedmetadata', () => {
    const head = engine.instances[0]?.clips.find((c) => c.el === clip.video);
    if (head) {
      head.cur = head.target; // A clip that comes late starts where the reader is, and does not run there first.
      head.primed = false; // iOS paints nothing of a clip that has never played, so a swapped one has to start over.
    }
    if (fine) timeTheLine(clip.wanted);
    recut(clip);
    askForTheRest();
  });
  clip.video.addEventListener('error', () => {
    // The browser said that it can play this, and then it could not. The light size plays everywhere.
    if (clip.failed) return;
    clip.failed = true;
    goLight();
    askForTheRest();
    replace(clip);
  });
}
if (!reduceMotion)
  wants4K().then((yes) => {
    fine = yes;
    const [start] = legAt();
    ask();
    // Whoever is off to another leg before the first clip is in wants that one now.
    onMove(() => legAt()[0] !== start && askForTheRest());
  });

// A window narrower than the film crops its sides. On the desk it keeps the middle, which leaves the copy its wall; from
// the chip to the three parts it keeps the right, where every one of the 512 cells has to stay in the picture. With
// reduced motion home.css sets one crop per still instead.
if (!reduceMotion)
  onMove(() => {
    const [leg, p] = legAt();
    const ease = (from: number, to: number) => {
      const t = Math.min(1, Math.max(0, (p - from) / (to - from)));
      return t * t * (3 - 2 * t);
    };
    const right = {
      desk: 0,
      open: 0,
      card: ease(0.12, 0.46), // Done before the card hangs in the open: then only the camera moves.
      chip: 1,
      places: 1,
      home: 1 - ease(0.1, 0.9),
      morning: 0,
    };
    film.style.setProperty('--focus', `${(50 + 28 * right[leg]).toFixed(2)}%`);
  });

/* ------------------------------------------------------------ going there -- */
const windowOf = (copy: HTMLElement) => copy.dataset.scWindow!.split(' ').map(Number);
/** Goes to the middle of a piece of copy's time on screen. */
function show(copy: HTMLElement) {
  const [from, to, fadeIn = 0.3, fadeOut = 0.3] = windowOf(copy);
  goTo((from + (to - from) * ((fadeIn + 1 - fadeOut) / 2)) * TRACK);
}
/** Scrolls to where an element can be read. All copy lives on one fixed stage, so the browser cannot do this. */
function reveal(el: Element) {
  const copy = el.closest<HTMLElement>('[data-sc-copy]');
  if (!copy || !film.contains(copy) || !unit()) return;
  // Past the end of the film the last copy is still there, but the footer lies over it.
  const covered = scrollY > start() + TRACK * unit() + 1;
  if (covered || Number(getComputedStyle(copy).opacity) < 0.85) show(copy);
}
document.addEventListener('focusin', (e) => {
  const el = e.target as Element;
  // Only for the keyboard: whoever presses something with a mouse can see it already.
  if (el.matches(':focus-visible')) requestAnimationFrame(() => reveal(el));
});
const followHash = () => {
  const target = location.hash.length > 1 && document.getElementById(location.hash.slice(1));
  if (target) requestAnimationFrame(() => reveal(target));
};
addEventListener('hashchange', followHash);
// After a reload, or on the way back, the browser has already put the reader where they were.
addEventListener('load', () => {
  const [visit] = performance.getEntriesByType('navigation') as PerformanceNavigationTiming[];
  if (visit?.type === 'navigate' && !scrollY) followHash();
});

/* ------------------------------------------------------- when it changes -- */
// This replaces the engine's own answer to a resize, which it registers later: on small windows it changes its measure but
// not the track, so the film would jump whenever a phone's address bar comes or goes.
const touch = matchMedia('(pointer: coarse)');
const beats = [...film.querySelectorAll<HTMLElement>('.beat')];
let width = innerWidth;
let ordinary = plain.matches;
/** In the film: where on the track. It has to be known beforehand, because after a turn the old scroll means nothing. */
let place = 0;
onMove(() => {
  if (fits(PLAIN)) return;
  const [leg, p] = legAt();
  place = (startOf(leg) + p * weightOf(leg)) / TRACK;
});
/** On the ordinary page: the piece of copy across the middle of the window. */
let reading = beats[0];
const follow = () => {
  if (ordinary && fits(PLAIN))
    reading =
      beats.filter((b) => b.getBoundingClientRect().top < innerHeight / 2).pop() ?? beats[0];
};
addEventListener('scroll', follow, { passive: true });

addEventListener('resize', (event) => {
  event.stopImmediatePropagation();
  const turned = fits(PLAIN) !== ordinary;
  ordinary = fits(PLAIN);
  // The ordinary page has no spacer, and the browser keeps its place by itself.
  const at = unit() ? (scrollY - start()) / unit() : 0;
  const bar = touch.matches && innerWidth === width && Math.abs(innerHeight / unit() - 1) < 0.25;
  width = innerWidth;
  if (bar && !turned) return; // The stage is as tall as the screen without the bar, so nothing has to move.
  chooseCut();
  if (turned && ordinary) {
    // A phone was laid on its side. The ordinary page starts at the copy that was on screen.
    reading = beats.filter((b) => windowOf(b)[0] <= place).pop() ?? beats[0];
    if (reading !== beats[0]) reading.scrollIntoView({ behavior: 'instant' });
    return;
  }
  engine.instances[0]?.layout();
  if (turned && reading !== beats[0]) show(reading);
  else if (at > 0) goTo(at);
});

// The engine measures the window again when the fonts are in. By then a phone's address bar may be gone.
document.fonts.ready.then(() => {
  const at = unit() ? (scrollY - start()) / unit() : 0;
  queueMicrotask(() => {
    if (at > 0) goTo(at);
  });
});

// Whoever asks for less motion while the page is open gets the page without it, at the same place.
matchMedia('(prefers-reduced-motion: reduce)').addEventListener('change', () => location.reload());

// An on-screen keyboard has to lie over the film. If it shrank the page instead, the page would change its layout while
// somebody is typing. Browsers that never do that ignore this.
document.querySelector<HTMLMetaElement>('meta[name="viewport"]')!.content +=
  ', interactive-widget=resizes-visual';
