// The film behind the home page, in viewport heights of scroll per leg. How many frames a leg has is decided in
// film/film.py. SCROLL there repeats the last two weights, because daybreak runs across both legs.
// `poster` stands in until the leg's clip has arrived: its first frame, unless the copy on it names what comes later.
// `calm` is the one frame for the whole leg when the visitor has asked for less motion.
export const LEGS = [
  { name: 'desk', weight: 1.2, poster: 'desk', calm: 'desk' }, // a desk at night, a PC on it
  { name: 'open', weight: 1.3, poster: 'open', calm: 'card' }, // the glass comes off
  { name: 'card', weight: 2.25, poster: 'card', calm: 'stack' }, // the graphics card slides out, comes apart, hangs there, down to the bare chip
  { name: 'chip', weight: 3.4, poster: 'chip', calm: 'chip' }, // a still: the page itself lights the chip's 512 cells
  { name: 'places', weight: 1.9, poster: 'three', calm: 'three' }, // graphics memory, RAM and the SSD, side by side
  { name: 'home', weight: 2.3, poster: 'home', calm: 'back' }, // everything flies home, first light
  { name: 'morning', weight: 2.1, poster: 'end', calm: 'end' }, // the same desk in daylight
] as const;
export type Leg = (typeof LEGS)[number]['name'];

export const TRACK = LEGS.reduce((sum, leg) => sum + leg.weight, 0);
export const weightOf = (name: Leg) => LEGS.find((leg) => leg.name === name)!.weight;

/** Where a leg starts, in viewport heights from the top of the film. */
export const startOf = (name: Leg) =>
  LEGS.slice(
    0,
    LEGS.findIndex((leg) => leg.name === name),
  ).reduce((sum, leg) => sum + leg.weight, 0);

/**
 * What the light on the chip does, in viewport heights from the start of its leg. All 512 cells come on and stay on for a
 * while, then it is dark, then the sentence is routed word by word. The first word gets the time it takes to read why.
 */
export const LIGHT = {
  rise: 0.2,
  full: 0.45,
  fade: 0.9,
  dark: 1.05,
  words: [1.2, 1.7, 1.83, 1.96, 2.09, 2.22, 2.35],
};

/** A data-sc-window for copy that is on screen from one point of the film to another (viewport heights), with its fades. */
export function between(from: number, to: number, fadeIn = 0.22, fadeOut = 0.22): string {
  const share = (x: number) => (x / (to - from)).toFixed(4);
  return `${(from / TRACK).toFixed(5)} ${(to / TRACK).toFixed(5)} ${share(fadeIn)} ${share(fadeOut)}`;
}
