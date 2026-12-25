// Fewer pixels when a device cannot keep up, but only if fewer pixels help. A phone in low power mode holds every page
// at 30 frames a second, and a blurred block would not make it any faster.
const FRAMES = 30;
const TOO_SLOW = 22;
const STEP = 0.5;

export interface Pace {
  /** Device pixels per CSS pixel to draw at, before the display's own limit. */
  ratio: number;
  /** Feed it every frame's duration. Returns true when the ratio changed. */
  tick: (ms: number) => boolean;
  /** The block came to rest: what follows is not one continuous run. */
  rest: () => void;
}

export function createPace(): Pace {
  let sum = 0;
  let count = 0;
  let before = 0;
  let settled = false;
  const pace: Pace = {
    ratio: 2,
    tick(ms) {
      if (settled) return false;
      sum += ms;
      if (++count < FRAMES) return false;
      const average = sum / count;
      sum = 0;
      count = 0;
      if (before) {
        const helped = average < before * 0.85;
        before = 0;
        if (helped) return false;
        settled = true;
        pace.ratio += STEP;
        return true;
      }
      if (average < TOO_SLOW || pace.ratio <= 1) return false;
      before = average;
      pace.ratio -= STEP;
      return true;
    },
    rest() {
      sum = 0;
      count = 0;
    },
  };
  return pace;
}
