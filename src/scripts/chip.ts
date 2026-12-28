// The chip in the film is a still. Its 512 cells are lit here, so that a word typed on the page can light its own ten.
//
// Two path-traced pictures of the same frame are enough: every cell asleep, and every cell lit. The shader works out where
// each pixel lies on the silicon, asks how much light reaches it from the cells around it, and mixes the pictures by that
// much. Everything a lit cell does to its surroundings is therefore the renderer's own work.
import geometry from '../assets/film/geometry.json';
import { FRAME, PORTRAIT, still, type Cut } from '../lib/film';
import { inFine, plain } from './stage';

const COLS = 32;
const ROWS = 16;
const CELLS = COLS * ROWS;
/** How strongly a cell glows when an earlier word used it once, twice, or more often. The same as TRACE in film.py. */
const TRACE = [0, 0.07, 0.1, 0.13];

export interface Light {
  /** Rows lit, counted from the near edge: 16 is a dense model using everything. */
  rows: number;
  /** The experts the current word goes to. */
  on: number[];
  /** Experts earlier words used, and how often. */
  heat: Map<number, number>;
}
export interface Chip {
  light(next: Light): void;
  /** The camera breathes in and out again while the chip is on screen. p is 0..1 through its leg. */
  zoom(p: number): void;
}

const VERTEX = `
attribute vec2 at;
varying vec2 uv;
void main() {
  uv = vec2(at.x + 1.0, 1.0 - at.y) * 0.5;
  gl_Position = vec4(at, 0.0, 1.0);
}`;

const FRAGMENT = `
precision highp float;
varying vec2 uv;
uniform sampler2D asleep, lit, cells;
uniform mat3 toCells;
uniform float all;
void main() {
  vec3 q = toCells * vec3(uv, 1.0);
  vec2 at = q.xy / q.z;
  // Away from the silicon there is only what all the cells together send there.
  vec2 off = max(abs(at - vec2(16.0, 8.0)) - vec2(16.0, 8.0), 0.0);
  float light = all * min(1.0, length(off) * 2.0);
  if (max(off.x, off.y) < 1.0) {
    // The cells are as sharp as the picture is at that place: the camera focuses on a line across the silicon.
    float soft = 0.03 + 0.013 * abs(0.66 * (at.x - 16.0) + 0.62 * (8.0 - at.y));
    vec2 cell = floor(at);
    float near = 0.0;
    for (int j = -1; j <= 1; j++) for (int i = -1; i <= 1; i++) {
      vec2 id = cell + vec2(float(i), float(j));
      if (id.x < 0.0 || id.y < 0.0 || id.x >= 32.0 || id.y >= 16.0) continue;
      vec2 from = abs(at - id - 0.5) - 0.5;
      float reach = max(0.0, 1.0 - length(max(from, 0.0)));
      near += texture2D(cells, (id + 0.5) / vec2(32.0, 16.0)).r
        * mix(0.16 * reach * reach, 1.0, 1.0 - smoothstep(-soft, soft, max(from.x, from.y)));
    }
    light = max(light, min(near, 1.0));
  }
  // Light adds up in linear space. One lit cell among sleeping ones is a deeper orange than in the picture of all 512,
  // where every cell is also lit by its neighbours.
  vec3 base = pow(texture2D(asleep, uv).rgb, vec3(2.2));
  vec3 glow = max(pow(texture2D(lit, uv).rgb, vec3(2.2)) * mix(vec3(1.0, 0.8, 0.56), vec3(1.0), all) - base, 0.0);
  gl_FragColor = vec4(pow(base + glow * light, vec3(1.0 / 2.2)), 1.0);
}`;

/** The projective map that takes the frame (0..1, y down) to cell coordinates, from where the silicon's corners are. */
function frameToCells(corners: number[][]): Float32Array {
  // Unit square to quad (Heckbert), then inverted by its adjugate.
  const [[x0, y0], [x1, y1], [x2, y2], [x3, y3]] = corners;
  const [dx1, dx2, sx] = [x1 - x2, x3 - x2, x0 - x1 + x2 - x3];
  const [dy1, dy2, sy] = [y1 - y2, y3 - y2, y0 - y1 + y2 - y3];
  const d = dx1 * dy2 - dx2 * dy1;
  const g = (sx * dy2 - dx2 * sy) / d;
  const h = (dx1 * sy - sx * dy1) / d;
  const [a, b, c] = [x1 - x0 + g * x1, x3 - x0 + h * x3, x0];
  const [k, e, f] = [y1 - y0 + g * y1, y3 - y0 + h * y3, y0];
  const m = [
    [(e - f * h) * COLS, (c * h - b) * COLS, (b * f - c * e) * COLS],
    [(f * g - k) * ROWS, (a - c * g) * ROWS, (c * k - a * f) * ROWS],
    [k * h - e * g, b * g - a * h, a * e - b * k],
  ];
  return new Float32Array([0, 1, 2].flatMap((col) => m.map((row) => row[col])));
}

/** A picture, decoded away from the main thread. */
async function picture(name: string, cut: Cut, fine: boolean): Promise<ImageBitmap> {
  const response = await fetch(still(name, cut, fine));
  if (!response.ok) throw new Error(`${name}: ${response.status}`);
  return createImageBitmap(await response.blob(), { colorSpaceConversion: 'none' });
}
const nextFrame = () => new Promise(requestAnimationFrame);

/** Mounts the light on the chip's leg of the film. Returns null when there is no WebGL; calls lost() if it fails later. */
export function mountChip(
  canvas: HTMLCanvasElement,
  film: HTMLElement,
  lost: () => void,
): Chip | null {
  const context = canvas.getContext('webgl', { alpha: false, antialias: false, depth: false });
  if (!context) return null;
  const gl = context;
  const leg = canvas.closest<HTMLElement>('[data-leg]')!;
  const upright = matchMedia(PORTRAIT);
  const now = new Float32Array(CELLS);
  const goal = new Float32Array(CELLS);
  const texels = new Uint8Array(CELLS);
  let toCells: WebGLUniformLocation | null = null;
  let all: WebGLUniformLocation | null = null;
  let cut = '';
  let ready = false;
  let dead = false;
  let frame = 0;
  let last = 0;

  function setUp() {
    const program = gl.createProgram()!;
    for (const [type, source] of [
      [gl.VERTEX_SHADER, VERTEX],
      [gl.FRAGMENT_SHADER, FRAGMENT],
    ] as const) {
      const shader = gl.createShader(type)!;
      gl.shaderSource(shader, source);
      gl.compileShader(shader);
      gl.attachShader(program, shader);
    }
    gl.linkProgram(program);
    gl.useProgram(program);
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
    const at = gl.getAttribLocation(program, 'at');
    gl.enableVertexAttribArray(at);
    gl.vertexAttribPointer(at, 2, gl.FLOAT, false, 0, 0);
    ['cells', 'asleep', 'lit'].forEach((name, unit) => {
      gl.uniform1i(gl.getUniformLocation(program, name), unit);
      gl.activeTexture(gl.TEXTURE0 + unit);
      gl.bindTexture(gl.TEXTURE_2D, gl.createTexture());
      const filter = unit ? gl.LINEAR : gl.NEAREST;
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, filter);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, filter);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    });
    toCells = gl.getUniformLocation(program, 'toCells');
    all = gl.getUniformLocation(program, 'all');
  }

  async function load() {
    const wanted = upright.matches ? 'phone' : 'desk';
    if (plain.matches || cut === wanted) return;
    cut = wanted;
    ready = false;
    leg.toggleAttribute('data-lit', false); // The still of the new cut stands in.
    try {
      const fine = inFine() && gl.getParameter(gl.MAX_TEXTURE_SIZE) >= FRAME[wanted].fine[0];
      const pictures = await Promise.all(
        ['chip', 'chip-lit'].map((name) => picture(name, wanted, fine)),
      );
      // One picture per frame: handing one over takes a few milliseconds.
      for (const [i, image] of pictures.entries()) {
        await nextFrame();
        if (cut !== wanted || dead) return;
        if (!i) {
          canvas.width = image.width;
          canvas.height = image.height;
          gl.viewport(0, 0, canvas.width, canvas.height);
        }
        gl.activeTexture(gl.TEXTURE1 + i);
        gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, image);
        image.close();
      }
      gl.uniformMatrix3fv(toCells, false, frameToCells(geometry[wanted].corners));
      // A picture that is too large for the GPU is refused without a word, and the chip would stay black.
      if (gl.getError()) throw new Error('This GPU cannot hold the pictures.');
      ready = true;
      wake();
    } catch {
      if (cut === wanted) fail();
    }
  }

  function fail() {
    if (dead) return;
    dead = true;
    cancelAnimationFrame(frame);
    lost();
  }

  /** Eases every cell towards its goal and stops as soon as all of them are there. */
  function draw(time: number) {
    frame = 0;
    if (!ready || dead) return;
    const step = 1 - Math.exp(-Math.max(0, Math.min(time - last, 50)) / 70);
    last = time;
    let moving = false;
    let sum = 0;
    for (let i = 0; i < CELLS; i++) {
      const gap = goal[i] - now[i];
      now[i] = Math.abs(gap) < 0.004 ? goal[i] : now[i] + gap * step;
      moving ||= now[i] !== goal[i];
      sum += now[i];
      texels[i] = Math.round(now[i] * 255);
    }
    gl.uniform1f(all, sum / CELLS);
    gl.activeTexture(gl.TEXTURE0);
    const { LUMINANCE, TEXTURE_2D, UNSIGNED_BYTE } = gl;
    gl.texImage2D(TEXTURE_2D, 0, LUMINANCE, COLS, ROWS, 0, LUMINANCE, UNSIGNED_BYTE, texels);
    gl.drawArrays(gl.TRIANGLES, 0, 3);
    leg.toggleAttribute('data-lit', true);
    if (moving) frame = requestAnimationFrame(draw);
  }
  function wake() {
    if (frame || !ready) return;
    last = performance.now();
    frame = requestAnimationFrame(draw);
  }

  setUp();
  canvas.addEventListener('webglcontextlost', fail);
  // The pictures are fetched when the film is one leg away, and never by someone who only reads the first screen.
  const near = () => {
    if (plain.matches || Number(film.style.getPropertyValue('--sc-seg')) < 1) return;
    watch.disconnect();
    load();
    for (const shape of [upright, plain]) shape.addEventListener('change', load);
  };
  const watch = new MutationObserver(near);
  watch.observe(film, { attributeFilter: ['style'] });

  return {
    light({ rows, on, heat }) {
      for (let i = 0; i < CELLS; i++)
        goal[i] =
          i >= (ROWS - rows) * COLS ? 1 : TRACE[Math.min(heat.get(i) ?? 0, TRACE.length - 1)];
      for (const i of on) goal[i] = 1;
      wake();
    },
    zoom(p) {
      leg.style.setProperty('--zoom', (1 + 0.05 * Math.sin(Math.PI * p) ** 2).toFixed(4));
    },
  };
}
