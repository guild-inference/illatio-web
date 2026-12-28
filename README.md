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
npm run test:e2e             # real Chromium, desktop/390px/320px, axe, keyboard, the film
npm run preview
```

`npm run format` writes formatting; `npm run format:check` verifies it.

## Architecture

Astro generates complete HTML for each route. All copy, links and controls are in the HTML, and the copy reads without JavaScript; a control that needs a script is hidden without one. Scroll behaviour comes from the vendored scrollcraft engine (`src/vendor/scrollcraft/`, unmodified) plus the page scripts in `src/scripts/` and each page's own `<script>`. There is no SPA router, React runtime, account system, analytics, or backend to operate. Reduced motion keeps every state and drops the movement.

Each property has its own page structure, set in Archivo (display) and Geist (text):

| Property           | Structure                                                                          | The one interaction                                                                                                  |
| ------------------ | ---------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------- |
| `illatio.dev`      | One film behind the whole page, scrubbed by the scroll, graphite and signal orange | Scroll through a PC being opened, or type a word, to see it routed to 10 of Qwen3.8's 512 experts on the chip itself |
| `labs.illatio.dev` | Chaptered paper with a margin folio, paper and ultramarine                         | One precision dial (16, 8, 4, 1.58 bits) redraws every plate on the page                                             |

The routing on the home page hashes each word to choose experts; it shows the 10-of-512 ratio and is labelled as not a trained router. Labs plates are computed in the browser from seeded sample data and labelled as such.

### The film on the home page

A desk at night with a PC on it. Scrolling takes the machine apart down to the bare chip, shows the three places Guild can put experts, puts everything back and lets the morning in. It was modelled in Python and path-traced in Blender for this page; the scripts and how to render it again are in [`film/`](film/README.md). No stock models, no photographs, no generated video, and no new dependency.

- scrollcraft's worldflight mode plays it: one fixed stage, one clip per leg, copy cued over it. `src/lib/legs.ts` holds how much scroll each leg owns. There is no second scroll system.
- There are two cuts, wide and upright. The shape of the window chooses (`PORTRAIT` in `src/lib/film.ts`).
- Every clip comes in two sizes. The fine one has all the pixels of the render, 3840 by 2160 or 1440 by 2560 upright, as 10-bit HEVC. The light one is 1920 by 1080 or 810 by 1440, as H.264, which plays everywhere. `src/scripts/stage.ts` gives the fine one to windows that have the pixels for it, on machines that decode it in hardware. With data saving, on a slow line, or after a clip that would not play, the light one follows.
- The clip on screen is fetched first, by itself. The others follow, each when its leg is near.
- The chip is a still. `src/scripts/chip.ts` lights its 512 cells with one WebGL triangle and two path-traced pictures of the same frame (every cell asleep, every cell lit), so a typed word lights its own ten. It draws only while a cell is changing.
- `src/assets/film/geometry.json` says where the silicon and the three parts are in each cut. It is measured by `film/film.py`, never by eye.
- Fallbacks: with reduced motion the stills cross-fade and the 2D field stands in for the chip; without WebGL only the chip falls back; without JavaScript, or in a window too short for copy over a picture (`PLAIN` in `src/lib/film.ts`), `home-flat.css` turns the page into ordinary sections with stills and the 2D field.

What a visitor loads, everything included:

| Window         | Before scrolling | By the end of the page |
| -------------- | ---------------- | ---------------------- |
| Wide, 4K       | 9.0 MB           | 43.1 MB                |
| Wide, light    | 3.6 MB           | 15.5 MB                |
| Upright, fine  | 3.7 MB           | 17.9 MB                |
| Upright, light | 2.1 MB           | 9.4 MB                 |

The film weighs 87 MB in the repository.

Production links preserve the six-domain hierarchy. Previews use real paths and cross-link to the sibling preview. `PUBLIC_DEPLOYMENT=production` enables canonical production navigation; default development links use ports 4173/4174. `PUBLIC_GUILD_URL` overrides the other repository's preview origin.

## Content

- Illatio introduces the ecosystem and its current development status.
- Labs presents research interests and the v0 plan for Apprentice, Journeyman and Magistrate. Every status is a TODO until the owner supplies it; there are no results yet.
- The weight explorer is an explicitly labeled ideal storage calculation, not a model specification or memory-fit claim.
- `cloud.illatio.dev` is folded into one section of illatio.dev: Illatio, a hosted version of Guild, is parked. The Worker answers every `cloud.illatio.dev` path with a 301 to `https://illatio.dev/#illatio`.

Deployment commands, current access findings, and nested-domain TLS requirements: [DEPLOYMENT.md](DEPLOYMENT.md). CI builds and tests every PR; successful `main` runs publish the Pages preview without custom-domain changes.
