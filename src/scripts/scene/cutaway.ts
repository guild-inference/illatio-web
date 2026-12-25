// Solid blocks hide each other, and a picture captioned "ten of 512" has to show ten. So anything that stands between
// the reader and a working expert dissolves, decided per sight line by comparing the silhouettes of the blocks on
// screen. To show a whole trace the block opens like a section drawing: sleeping experts stay only in the floor and the
// two far walls, and everything that was touched hangs in the open.
import { EDGE_LAYERS, SLAB, SLAB_GAP, type Pose } from './camera';

const EXPERTS = 512;
/** Half the width of a working block, and of a sleeping one once the lattice is open. */
export const FULL = 0.46;
const ASLEEP = 0.3;

export interface Stand {
  /** Centre x, y, z and half width of every block. */
  at: Float32Array;
  /** 0 solid .. 1 dissolved. */
  gone: Float32Array;
  /** Distance from the camera. */
  depth: Float32Array;
  /** 0 asleep .. 1 awake with all the others. */
  awake: Float32Array;
}

const smooth = (a: number, b: number, x: number) => {
  const t = Math.min(1, Math.max(0, (x - a) / (b - a)));
  return t * t * (3 - 2 * t);
};
/** Light rises from the plate, the expert that is always on: the lowest layer wakes first and sleeps last. */
const rise = (layer: number, dense: number) =>
  smooth(0, 1, dense * 1.75 - (0.75 * (7 - layer)) / 7);
/** How many experts look awake at that point: whole layers, counted from half way. */
export const awakeAt = (dense: number) =>
  [0, 1, 2, 3, 4, 5, 6, 7].filter((layer) => rise(layer, dense) > 0.5).length * 64;
/** Heat counts as a trace from the first word on; more words only deepen it. */
const traced = (heat: number) => smooth(0, 0.34, heat);

export function createStand(): Stand {
  return {
    at: new Float32Array(EXPERTS * 4),
    gone: new Float32Array(EXPERTS),
    depth: new Float32Array(EXPERTS),
    awake: new Float32Array(EXPERTS),
  };
}

// Per block: centre on screen, then its three half axes on screen. Units are arbitrary but shared.
const seen = new Float32Array(EXPERTS * 8);

export function arrange(
  pose: Pose,
  cells: Float32Array,
  dense: number,
  open: number,
  stand: Stand,
): Stand {
  const { at, gone, depth, awake } = stand;
  const { yaw, pitch, dist, spread, split } = pose;
  const step = 1 + spread;
  const asleep = FULL - (FULL - ASLEEP) * smooth(0.15, 1, spread);
  // Rows of the view rotation: screen right, screen up, towards the camera.
  const cy = Math.cos(yaw);
  const sy = Math.sin(yaw);
  const cp = Math.cos(pitch);
  const sp = Math.sin(pitch);
  const right = [cy, 0, sy];
  const up = [sp * sy, cp, -sp * cy];
  const eye = [-cp * sy, sp, cp * cy];

  for (let i = 0; i < EXPERTS; i++) {
    const layer = i >> 6;
    const lit = cells[i * 2];
    const heat = traced(cells[i * 2 + 1]);
    const x = ((i & 7) - 3.5) * step;
    const y = (3.5 - layer) * step + (1 - SLAB[layer]) * split * SLAB_GAP;
    const z = (((i >> 3) & 7) - 3.5) * step;
    at[i * 4] = x;
    at[i * 4 + 1] = y;
    at[i * 4 + 2] = z;
    awake[i] = rise(layer, dense);
    at[i * 4 + 3] = asleep + (FULL - asleep) * Math.max(lit, heat, awake[i]);
    const d = Math.max(0.3, dist - eye[0] * x - eye[1] * y - eye[2] * z);
    depth[i] = d;
    gone[i] = 0;
    const px = (right[0] * x + right[2] * z) / d;
    const py = (up[0] * x + up[1] * y + up[2] * z) / d;
    seen[i * 8] = px;
    seen[i * 8 + 1] = py;
    for (let a = 0; a < 3; a++) {
      seen[i * 8 + 2 + a * 2] = ((right[a] + px * eye[a]) * FULL) / d;
      seen[i * 8 + 3 + a * 2] = ((up[a] + py * eye[a]) * FULL) / d;
    }
  }

  if (open > 0)
    for (let i = 0; i < EXPERTS; i++) {
      // How firmly this block belongs to a wall behind the trace. Walls swap smoothly as the block turns.
      const wall = Math.max(
        far(i & 7, eye[0]),
        far(EDGE_LAYERS - (i >> 6), eye[1]),
        far((i >> 3) & 7, eye[2]),
      );
      const touched = Math.max(cells[i * 2], traced(cells[i * 2 + 1]));
      gone[i] = open * (1 - wall) * (1 - touched) * (1 - awake[i]);
    }

  if (dense < 1)
    for (let i = 0; i < EXPERTS; i++) {
      const lit = cells[i * 2] * (1 - dense);
      if (lit > 0.01) clear(i, lit, cells, stand);
    }
  return stand;
}

const far = (index: number, towards: number) =>
  (towards > 0 ? index : 7 - index) === 0 ? smooth(0.01, 0.05, Math.abs(towards)) : 0;

/** Dissolves whatever covers expert i. Two cubes cover each other when their outlines overlap along all three of the
    directions those outlines have edges in, so the smallest of the three overlaps says how much is hidden. */
function clear(i: number, lit: number, cells: Float32Array, { gone, depth }: Stand) {
  const o = i * 8;
  for (let j = 0; j < EXPERTS; j++) {
    if (depth[j] > depth[i] - 0.2) continue;
    const q = j * 8;
    const dx = seen[q] - seen[o];
    const dy = seen[q + 1] - seen[o + 1];
    let cover = 1;
    for (let a = 0; a < 3 && cover > 0; a++) {
      const ex = seen[o + 2 + a * 2];
      const ey = seen[o + 3 + a * 2];
      const length = Math.hypot(ex, ey) || 1;
      const nx = -ey / length;
      const ny = ex / length;
      let own = 0;
      let other = 0;
      for (let b = 0; b < 3; b++) {
        own += Math.abs(seen[o + 2 + b * 2] * nx + seen[o + 3 + b * 2] * ny);
        other += Math.abs(seen[q + 2 + b * 2] * nx + seen[q + 3 + b * 2] * ny);
      }
      cover = Math.min(cover, (own + other - Math.abs(dx * nx + dy * ny)) / (2 * own));
    }
    if (cover > 0)
      gone[j] = Math.max(gone[j], lit * smooth(0.02, 0.16, cover) * (1 - cells[j * 2]));
  }
}
