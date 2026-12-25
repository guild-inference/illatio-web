// The camera path: one slow turn in one direction, from the headline to the Guild section, then a second short one on
// paper. The angles are not taste alone. Dissolving clears sleeping experts out of the way, but nothing can clear one
// lit expert from in front of another, so the turn was searched by ray casting for angles at which every expert of
// every word on the page can be seen. e2e/block.spec.ts repeats that check.
import type { Pose } from './camera';

/** Progress of the peak at which the first word is routed, and at which the last one is done. */
export const WORDS_START = 0.2;
export const WORDS_END = 0.8;

/** Progress within an act, the pose there, and how large the block stands in its slot (1 fills it). */
export type Shots = readonly (readonly [at: number, pose: Pose, zoom?: number])[];

const rad = (degrees: number) => (degrees * Math.PI) / 180;
const pose = (yaw: number, pitch: number, dist: number, more: Partial<Pose> = {}): Pose => ({
  yaw: rad(yaw),
  pitch: rad(pitch),
  dist,
  spread: 0.1,
  split: 0,
  dim: 0,
  ...more,
});

/** Whole, from outside, on a long lens. */
export const HERO: Shots = [
  [0, pose(-19, 20, 28)],
  [0.5, pose(-25, 20, 27)],
  [1, pose(-30, 20, 26, { spread: 0.12 })],
];

/** Closer, beside the statement. On phones the statement runs across it: dark, and barely there. */
export const QUIET = pose(-33, 18, 18, { spread: 0.16, dim: 0.12 });
export const HUSH = pose(-31.5, 18, 18, { spread: 0.16, dim: 0.62 });

/** Close enough to fill the frame while all 512 wake, then back a step so that each word's ten can be counted. */
const TURN = [
  [-40, 20],
  [-47.5, 22],
  [-50, 24],
  [-57.5, 26],
  [-65, 24],
  [-72.5, 24],
  [-80, 26],
] as const;
export const PEAK: Shots = [
  [0, pose(-35, 18, 14, { spread: 0.16 })],
  [0.1, pose(-36.5, 18.5, 16, { spread: 0.18 })],
  ...TURN.map(([yaw, pitch], word) => {
    const middle = WORDS_START + ((word + 0.5) / TURN.length) * (WORDS_END - WORDS_START);
    return [middle, pose(yaw, pitch, 22, { spread: 0.2 })] as const;
  }),
  [1, pose(-84, 25, 23, { spread: 0.18 })],
];

/** Apart in three slabs: GPU memory, system RAM, mapped files. */
export const GUILD: Shots = [
  [0.3, pose(-110, 22, 30, { split: 1 })],
  [1, pose(-119, 22, 30, { split: 1 })],
];

/** On paper: it turns to face the reader as the last section arrives. Progress runs from entering to centred. */
export const CLOSE: Shots = [
  [0.15, pose(-62, 34, 24, { spread: 0.5 }), 0.94],
  [1, pose(-32, 25, 30)],
  [1.6, pose(-25, 23, 30)],
];
