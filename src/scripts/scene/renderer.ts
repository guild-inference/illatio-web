// Draws the block with hand-written WebGL2: one shadow pass, the solid blocks, then the ones dissolving in front of a
// lit expert. Three draw calls a frame on the dark ground, one more for the shadow on paper. No textures, models or
// anything else is loaded; a frame depends only on the picture it is given.
import { SLAB_GAP, multiply, projectionMatrix, viewMatrix, type Mat4, type Shot } from './camera';
import { FULL, arrange, createStand } from './cutaway';
import { BLOCK_FS, BLOCK_VS, PAPER_FS, PAPER_VS, SHADE_FS } from './shaders';

export interface Picture extends Shot {
  /** Per expert: lit now, then heat. Both 0..1. */
  cells: Float32Array;
  /** 0..1, every expert awake. */
  dense: number;
  /** 0..1, opened up to show everything that was touched. */
  open: number;
  /** 0 on the dark ground, 1 on paper. */
  paper: number;
  /** Opacity of the whole block. */
  alpha: number;
}

export interface Renderer {
  resize: (width: number, height: number, ratio: number) => void;
  render: (picture: Picture) => void;
}

const EXPERTS = 512;
const PLATE = EXPERTS;
const FLOATS = 8;
const STRIDE = FLOATS * 4;
const MAX_LIGHTS = 20;
const SHADOW_SIZE = 1024;
/** Cells of the light volume, with a margin of two around the lattice and room for the slabs to part. */
const ROOM = [12, 16, 12] as const;
/** Where the key light hangs, in camera space. */
const KEY = [-7, 11, 7] as const;

type Uniforms = Record<string, WebGLUniformLocation | null>;

export function createRenderer(canvas: HTMLCanvasElement): Renderer | null {
  // Without a real GPU the block would be a slideshow. Then there is no renderer, and the 2D field stays.
  const gl = canvas.getContext('webgl2', {
    antialias: true,
    alpha: true,
    failIfMajorPerformanceCaveat: true,
  });
  if (!gl) return null;
  // Some browsers hand out a software renderer all the same. Chrome and Safari mask the plain name.
  let name = String(gl.getParameter(gl.RENDERER));
  if (/^webkit/i.test(name)) {
    const info = gl.getExtension('WEBGL_debug_renderer_info');
    if (info) name = String(gl.getParameter(info.UNMASKED_RENDERER_WEBGL));
  }
  if (/swiftshader|llvmpipe|software|basic render/i.test(name)) return null;

  function program(vertex: string, fragment: string): { id: WebGLProgram; u: Uniforms } | null {
    const id = gl!.createProgram();
    for (const [type, source] of [
      [gl!.VERTEX_SHADER, vertex],
      [gl!.FRAGMENT_SHADER, fragment],
    ] as const) {
      const shader = gl!.createShader(type)!;
      gl!.shaderSource(shader, source);
      gl!.compileShader(shader);
      gl!.attachShader(id, shader);
    }
    gl!.linkProgram(id);
    if (!gl!.getProgramParameter(id, gl!.LINK_STATUS)) return null;
    const u: Uniforms = {};
    for (let i = gl!.getProgramParameter(id, gl!.ACTIVE_UNIFORMS) - 1; i >= 0; i--) {
      const { name } = gl!.getActiveUniform(id, i)!;
      u[name.replace('[0]', '')] = gl!.getUniformLocation(id, name);
    }
    return { id, u };
  }
  const block = program(BLOCK_VS, BLOCK_FS);
  const shade = program(BLOCK_VS, SHADE_FS);
  const paper = program(PAPER_VS, PAPER_FS);
  if (!block || !shade || !paper) return null;

  const indices = chamferedCube();
  const bare = gl.createVertexArray();
  const blocks = gl.createVertexArray();
  gl.bindVertexArray(blocks);
  gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, indices, gl.STATIC_DRAW);
  const instances = new Float32Array((EXPERTS + 1) * FLOATS);
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER, instances.byteLength, gl.DYNAMIC_DRAW);
  for (const slot of [0, 1]) {
    gl.enableVertexAttribArray(slot);
    gl.vertexAttribDivisor(slot, 1);
  }

  function texture(unit: number, target: number) {
    gl!.activeTexture(gl!.TEXTURE0 + unit);
    const id = gl!.createTexture();
    gl!.bindTexture(target, id);
    for (const wrap of [gl!.TEXTURE_WRAP_S, gl!.TEXTURE_WRAP_T, gl!.TEXTURE_WRAP_R])
      gl!.texParameteri(target, wrap, gl!.CLAMP_TO_EDGE);
    for (const filter of [gl!.TEXTURE_MIN_FILTER, gl!.TEXTURE_MAG_FILTER])
      gl!.texParameteri(target, filter, gl!.LINEAR);
    return id;
  }
  const shadowMap = texture(0, gl.TEXTURE_2D);
  gl.texStorage2D(gl.TEXTURE_2D, 1, gl.DEPTH_COMPONENT24, SHADOW_SIZE, SHADOW_SIZE);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_COMPARE_MODE, gl.COMPARE_REF_TO_TEXTURE);
  const shadowFrame = gl.createFramebuffer();
  gl.bindFramebuffer(gl.FRAMEBUFFER, shadowFrame);
  gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.DEPTH_ATTACHMENT, gl.TEXTURE_2D, shadowMap, 0);
  gl.drawBuffers([gl.NONE]);
  texture(1, gl.TEXTURE_3D);
  gl.texStorage3D(gl.TEXTURE_3D, 1, gl.RGBA8, ...ROOM);
  gl.pixelStorei(gl.UNPACK_ALIGNMENT, 1);

  gl.useProgram(block.id);
  gl.uniform1i(block.u.uShadow, 0);
  gl.uniform1i(block.u.uRoom, 1);
  gl.uniform1f(block.u.uShade, 0);
  gl.useProgram(shade.id);
  gl.uniform1f(shade.u.uShade, 1);
  gl.clearColor(0, 0, 0, 0);
  gl.enable(gl.CULL_FACE);
  gl.polygonOffset(1.5, 2);
  gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);

  const stand = createStand();
  const room = new Float32Array(ROOM[0] * ROOM[1] * ROOM[2] * 4);
  const roomBytes = new Uint8Array(room.length);
  const lights = new Float32Array(MAX_LIGHTS * 4);
  let width = 1;
  let height = 1;

  /** Draws `count` blocks from the instance buffer, starting at `from`. */
  function draw(from: number, count: number) {
    if (!count) return;
    for (const slot of [0, 1])
      gl!.vertexAttribPointer(slot, 4, gl!.FLOAT, false, STRIDE, from * STRIDE + slot * 16);
    gl!.drawElementsInstanced(gl!.TRIANGLES, indices.length, gl!.UNSIGNED_BYTE, 0, count);
  }

  /** Adds one block to the volume the shader reads bounced light and occlusion from. */
  function fillRoom(i: number, step: number, lit: number, heat: number, dense: number) {
    const { at, gone } = stand;
    const x = Math.round(at[i * 4] / step + 5.5);
    const z = Math.round(at[i * 4 + 2] / step + 5.5);
    const y = at[i * 4 + 1] / step + 7.5;
    const low = Math.floor(y);
    const solid = Math.min(1, ((2 * at[i * 4 + 3]) / step) ** 2 * 1.35) * (1 - gone[i]);
    for (const [row, share] of [
      [low, 1 - (y - low)],
      [low + 1, y - low],
    ]) {
      const o = (x + ROOM[0] * (row + ROOM[1] * z)) * 4;
      room[o] += lit * share;
      room[o + 1] += heat * share;
      room[o + 2] += dense * share;
      room[o + 3] += solid * share;
    }
  }

  return {
    resize(w, h, ratio) {
      width = w;
      height = h;
      canvas.width = Math.round(w * ratio);
      canvas.height = Math.round(h * ratio);
    },

    render(s) {
      const step = 1 + s.spread;
      const view = viewMatrix(s);
      /** A direction given in camera space, in the block's own space. */
      const local = (x: number, y: number, z: number) =>
        [0, 4, 8].map((c) => view[c] * x + view[c + 1] * y + view[c + 2] * z);
      const { at, gone, depth } = arrange(s, s.cells, s.dense, s.open, stand);

      // Solid blocks first, then the plate, then the dissolving ones from back to front so they blend correctly.
      const fading: number[] = [];
      const lit: number[] = [];
      let solid = 0;
      room.fill(0);
      const put = (slot: number, i: number) => {
        const o = slot * FLOATS;
        for (let k = 0; k < 4; k++) instances[o + k] = at[i * 4 + k];
        instances[o + 4] = s.cells[i * 2];
        instances[o + 5] = s.cells[i * 2 + 1];
        instances[o + 6] = i;
        instances[o + 7] = gone[i];
      };
      for (let i = 0; i < EXPERTS; i++) {
        fillRoom(i, step, s.cells[i * 2], s.cells[i * 2 + 1], s.dense);
        if (s.cells[i * 2] > 0.01) lit.push(i);
        if (gone[i] < 0.004) put(solid++, i);
        else if (gone[i] < 0.996) fading.push(i);
      }
      const edge = 3.5 * step + FULL;
      const drop = edge + s.split * SLAB_GAP;
      const hair = Math.max(0.018, 0.75 / s.scale);
      const floor = -drop - 0.1 - hair;
      instances.set([0, floor, 0, 0, 0, 0, PLATE, 0], solid++ * FLOATS);
      fading.sort((a, b) => depth[b] - depth[a]);
      fading.forEach((i, k) => put(solid + k, i));
      for (let i = 0; i < room.length; i++) roomBytes[i] = Math.min(255, room[i] * 255);
      lit.sort((a, b) => s.cells[b * 2] - s.cells[a * 2]);
      lit.length = Math.min(lit.length, MAX_LIGHTS);
      lit.forEach((i, k) => {
        lights.set(at.subarray(i * 4, i * 4 + 3), k * 4);
        lights[k * 4 + 3] = s.cells[i * 2];
      });

      // The shadow camera looks from the key light and is fitted to the block.
      const key = local(...KEY);
      const length = Math.hypot(...key);
      const sun = key.map((x) => x / length);
      const reach = Math.hypot(edge, edge, drop) + 0.3;
      const f = 1 / reach;
      const fromKey: Mat4 = multiply(
        new Float32Array([f, 0, 0, 0, 0, f, 0, 0, 0, 0, -f, 0, 0, 0, -1, 1]),
        viewMatrix({
          ...s,
          yaw: Math.atan2(-sun[0], sun[2]),
          pitch: Math.asin(sun[1]),
          dist: reach,
        }),
      );
      const camera = multiply(projectionMatrix(s, width, height), view);
      const alpha = s.alpha * (1 - s.dim);

      gl.bufferSubData(gl.ARRAY_BUFFER, 0, instances, 0, (solid + fading.length) * FLOATS);
      gl.texSubImage3D(gl.TEXTURE_3D, 0, 0, 0, 0, ...ROOM, gl.RGBA, gl.UNSIGNED_BYTE, roomBytes);

      gl.disable(gl.BLEND);
      gl.enable(gl.DEPTH_TEST);
      gl.enable(gl.POLYGON_OFFSET_FILL);
      gl.bindFramebuffer(gl.FRAMEBUFFER, shadowFrame);
      gl.viewport(0, 0, SHADOW_SIZE, SHADOW_SIZE);
      gl.clear(gl.DEPTH_BUFFER_BIT);
      gl.useProgram(shade.id);
      gl.uniformMatrix4fv(shade.u.uVP, false, fromKey);
      gl.uniform4f(shade.u.uBase, edge + 0.08, hair, floor, hair);
      draw(0, solid + fading.length);
      gl.disable(gl.POLYGON_OFFSET_FILL);

      gl.bindFramebuffer(gl.FRAMEBUFFER, null);
      gl.viewport(0, 0, canvas.width, canvas.height);
      gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
      if (s.paper > 0) {
        const long = (-2 * drop) / sun[1];
        gl.disable(gl.DEPTH_TEST);
        gl.disable(gl.CULL_FACE);
        gl.useProgram(paper.id);
        gl.uniformMatrix4fv(paper.u.uVP, false, camera);
        gl.uniform4f(paper.u.uBase, edge + 0.08, hair, floor, hair);
        gl.uniform2f(paper.u.uSun, sun[0] * long, sun[2] * long);
        gl.uniform1f(paper.u.uAlpha, alpha * s.paper);
        gl.bindVertexArray(bare); // Four corners made in the shader; no attributes.
        gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
        gl.bindVertexArray(blocks);
        gl.enable(gl.DEPTH_TEST);
        gl.enable(gl.CULL_FACE);
      }

      const { u } = block;
      gl.useProgram(block.id);
      gl.uniformMatrix4fv(u.uVP, false, camera);
      gl.uniformMatrix4fv(u.uSM, false, fromKey);
      gl.uniformMatrix4fv(u.uV, false, view);
      gl.uniform3fv(u.uEye, local(0, 0, s.dist));
      gl.uniform4f(u.uBase, edge + 0.08, hair, floor, hair);
      gl.uniform4fv(u.uL, lights);
      gl.uniform1i(u.uN, lit.length);
      gl.uniform1f(u.uStep, step);
      gl.uniform1f(u.uDense, s.dense);
      gl.uniform1f(u.uPaper, s.paper);
      gl.uniform1f(u.uAlpha, alpha);
      draw(0, solid);
      if (fading.length) {
        gl.enable(gl.BLEND);
        gl.depthMask(false);
        draw(solid, fading.length);
        gl.depthMask(true);
      }
    },
  };
}

/** Index list for the cube the vertex shader builds: 6 faces, 12 chamfers and 8 corners, 44 triangles. */
function chamferedCube(): Uint8Array {
  const out: number[] = [];
  const place = (id: number) =>
    [0, 1, 2].map((b) => (((id >> b) & 1) * 2 - 1) * (b === id >> 3 ? 1 : 0.9));
  const triangle = (a: number, b: number, c: number) => {
    const [p, q, r] = [a, b, c].map(place);
    const [ux, uy, uz] = q.map((x, i) => x - p[i]);
    const [vx, vy, vz] = r.map((x, i) => x - p[i]);
    const outward =
      p[0] * (uy * vz - uz * vy) + p[1] * (uz * vx - ux * vz) + p[2] * (ux * vy - uy * vx) > 0;
    out.push(a, ...(outward ? [b, c] : [c, b]));
  };
  const quad = (a: number, b: number, c: number, d: number) => {
    triangle(a, b, c);
    triangle(a, c, d);
  };
  for (let axis = 0; axis < 3; axis++) {
    const u = 1 << ((axis + 1) % 3);
    const w = 1 << ((axis + 2) % 3);
    const own = axis * 8;
    const next = ((axis + 1) % 3) * 8;
    for (const s of [0, 1 << axis]) {
      quad(own + s, own + s + u, own + s + u + w, own + s + w);
      for (const t of [0, u]) quad(own + s + t, own + s + t + w, next + s + t + w, next + s + t);
    }
  }
  for (let corner = 0; corner < 8; corner++) triangle(corner, corner + 8, corner + 16);
  return new Uint8Array(out);
}
