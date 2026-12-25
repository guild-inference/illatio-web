# Illatio web

Two public properties, built separately from Guild Core:

| Property   | Production domain  | Preview path |
| ---------- | ------------------ | ------------ |
| Illatio    | `illatio.dev`      | `/`          |
| Guild Labs | `labs.illatio.dev` | `/labs/`     |

Persistent preview: **https://guild-inference.github.io/illatio-web/**

## Develop

Node 22.12+ and npm. Dependencies are locked; fonts are self-hosted.

```bash
npm ci
npm run dev                  # http://127.0.0.1:4173
npm run lint
npm run typecheck
npm run build
npm test                     # generated links, anchors, assets
npx playwright install chromium
npm run test:e2e             # real Chromium, desktop/390px/320px, axe, keyboard, the block
npm run preview
```

`npm run format` writes formatting; `npm run format:check` verifies it.

## Architecture

Astro generates complete HTML for each route. All copy, links and controls are in the HTML and read without JavaScript. Scroll behaviour comes from the vendored scrollcraft engine (`src/vendor/scrollcraft/`, unmodified) plus one page script per property in `src/scripts/` and each page's own `<script>`. There is no SPA router, React runtime, account system, analytics, or backend to operate. Reduced motion keeps every state and drops the movement.

Each property has its own page structure, set in Archivo (display) and Geist (text):

| Property           | Structure                                                           | The one interaction                                                                                                                                                                 |
| ------------------ | ------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `illatio.dev`      | Typographic poster around one 3D object, graphite and signal orange | One block of 512 experts that scrolling moves through: scroll (or type a word) to route words to 10 of Qwen3.8's 512 experts; the close shows the visitor's trace in the same block |
| `labs.illatio.dev` | Chaptered paper with a margin folio, paper and ultramarine          | One precision dial (16, 8, 4, 1.58 bits) redraws every plate on the page                                                                                                            |

The routing on the home page hashes each word to choose experts; it shows the 10-of-512 ratio and is labelled as not a trained router. Labs plates are computed in the browser from seeded sample data and labelled as such.

### The block on the home page

The 512 experts stand as one 8 x 8 x 8 block, drawn with hand-written WebGL2. No dependency, model, image or texture is loaded: geometry, light and shadow are computed in `src/scripts/scene/`.

- `home.ts` turns scrollcraft's published progress into lit experts and camera shots. There is no second scroll system: one empty `data-sc-act="flow"` element spans the four sections the block travels through and gives them one continuous position.
- Each section holds a slot with the 2D field. CSS decides where the slot goes and the block is fitted to it (`camera.ts`), so layout stays in the stylesheet at every width.
- Solid blocks hide each other, so whatever covers a lit expert dissolves (`cutaway.ts`), and the camera path (`shots.ts`) was searched so that all ten of every word can be counted. `e2e/block.spec.ts` casts rays along the whole path to keep it that way. Run it after changing a word, a shot or the routing.
- It draws only while something changes. At rest and off screen it does nothing (`block.ts`).
- The 2D field always carries the same state. It is what shows without JavaScript, with reduced motion, without a real GPU, after a lost WebGL context, and on screens too short to pin.

Production links preserve the six-domain hierarchy. Previews use real paths and cross-link to the sibling preview. `PUBLIC_DEPLOYMENT=production` enables canonical production navigation; default development links use ports 4173/4174. `PUBLIC_GUILD_URL` overrides the other repository's preview origin.

## Content

- Illatio introduces the ecosystem and its current development status.
- Labs presents research interests and the v0 plan for Apprentice, Journeyman and Magistrate. Every status is a TODO until the owner supplies it; there are no results yet.
- The weight explorer is an explicitly labeled ideal storage calculation, not a model specification or memory-fit claim.
- `cloud.illatio.dev` is folded into one section of illatio.dev: Illatio, a hosted version of Guild, is parked. The Worker answers every `cloud.illatio.dev` path with a 301 to `https://illatio.dev/#illatio`.

Deployment commands, current access findings, and nested-domain TLS requirements: [DEPLOYMENT.md](DEPLOYMENT.md). CI builds and tests every PR; successful `main` runs publish the Pages preview without custom-domain changes.
