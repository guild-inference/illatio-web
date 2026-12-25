// Camera and lattice maths for the expert block. One unit is the pitch between two cells of the closed block.
// Expert i sits at x = i % 8, z = floor(i / 8) % 8, on layer floor(i / 64). Layer 0 is the top.

export interface Pose {
  yaw: number;
  pitch: number;
  /** Camera distance from the block's centre. Large is a long lens, small is strong perspective. */
  dist: number;
  /** 0 is the closed block, 1 the opened lattice. */
  spread: number;
  /** 0 is one block, 1 is three slabs: layer 0, layers 1 to 3, layers 4 to 7. */
  split: number;
  /** 0 is fully there, 1 is gone, for passages where copy runs over the block. */
  dim: number;
}

/** A pose placed on screen: where the block's centre lands and how many CSS px one unit takes there. */
export interface Shot extends Pose {
  cx: number;
  cy: number;
  scale: number;
}

export interface Box {
  x: number;
  y: number;
  w: number;
  h: number;
}

export type Mat4 = Float32Array;

/** Which slab each layer belongs to, and how far the slabs part. */
export const SLAB = [0, 1, 1, 1, 2, 2, 2, 2];
export const SLAB_GAP = 2.4;
export const EDGE_LAYERS = 7;
const HALF_CELL = 0.5;

export function multiply(a: Mat4, b: Mat4): Mat4 {
  const out = new Float32Array(16);
  for (let c = 0; c < 4; c++)
    for (let r = 0; r < 4; r++) {
      let sum = 0;
      for (let k = 0; k < 4; k++) sum += a[k * 4 + r] * b[c * 4 + k];
      out[c * 4 + r] = sum;
    }
  return out;
}

/** The block turns in front of a camera that always looks at its centre. */
export function viewMatrix({ yaw, pitch, dist }: Pose): Mat4 {
  const cy = Math.cos(yaw);
  const sy = Math.sin(yaw);
  const cp = Math.cos(pitch);
  const sp = Math.sin(pitch);
  // prettier-ignore
  return new Float32Array([
    cy, sp * sy, -cp * sy, 0,
    0, cp, sp, 0,
    sy, -sp * cy, cp * cy, 0,
    0, 0, -dist, 1,
  ]);
}

/** Off-centre projection: the vanishing point travels with the block, so it never looks stretched. */
export function projectionMatrix(shot: Shot, width: number, height: number): Mat4 {
  const focal = shot.scale * shot.dist;
  const near = 0.5;
  const far = shot.dist + 40;
  // prettier-ignore
  return new Float32Array([
    (2 * focal) / width, 0, 0, 0,
    0, (2 * focal) / height, 0, 0,
    1 - (2 * shot.cx) / width, (2 * shot.cy) / height - 1, (far + near) / (near - far), -1,
    0, 0, (2 * far * near) / (near - far), 0,
  ]);
}

/** Where a point of the block lands on screen, in CSS px. */
export function project(shot: Shot, x: number, y: number, z: number): [number, number] {
  const cy = Math.cos(shot.yaw);
  const sy = Math.sin(shot.yaw);
  const cp = Math.cos(shot.pitch);
  const sp = Math.sin(shot.pitch);
  const vx = cy * x + sy * z;
  const vy = sp * sy * x + cp * y - sp * cy * z;
  const depth = shot.dist - (-cp * sy * x + sp * y + cp * cy * z);
  const k = (shot.scale * shot.dist) / Math.max(depth, 0.5);
  return [shot.cx + vx * k, shot.cy - vy * k];
}

/** Half the block's height above and below its centre, slabs included. */
export function halfHeight(pose: Pose): number {
  return 3.5 * (1 + pose.spread) + HALF_CELL + pose.split * SLAB_GAP;
}

/** Fits a pose into a box measured from the layout, so CSS decides where the block goes. */
export function fit(pose: Pose, box: Box, zoom = 1): Shot {
  const unit: Shot = { ...pose, cx: 0, cy: 0, scale: 1 };
  const hx = 3.5 * (1 + pose.spread) + HALF_CELL;
  const hy = halfHeight(pose);
  let left = Infinity;
  let right = -Infinity;
  let top = Infinity;
  let bottom = -Infinity;
  for (let i = 0; i < 8; i++) {
    const [px, py] = project(unit, i & 1 ? hx : -hx, i & 2 ? hy : -hy, i & 4 ? hx : -hx);
    left = Math.min(left, px);
    right = Math.max(right, px);
    top = Math.min(top, py);
    bottom = Math.max(bottom, py);
  }
  const scale = zoom * Math.min(box.w / (right - left), box.h / (bottom - top));
  return {
    ...pose,
    scale,
    cx: box.x + box.w / 2 - (scale * (left + right)) / 2,
    cy: box.y + box.h / 2 - (scale * (top + bottom)) / 2,
  };
}
