# The film on the home page

A desk at night, the PC on it opened up, morning. The home page scrubs through it as you scroll. Everything in it is
modelled in Python here and path-traced in Blender: no downloaded models, no photographs, no generated video.

| file        | what it makes                                                                                |
| ----------- | -------------------------------------------------------------------------------------------- |
| `kit.py`    | units, materials, basic shapes, and rendering, one picture at a time                         |
| `room.py`   | the desk, the wall, the window and the light from night to morning                           |
| `case.py`   | the PC case, its glass, fans and cables                                                      |
| `board.py`  | the motherboard, CPU cooler, four RAM sticks and the SSD                                     |
| `card.py`   | the graphics card, in layers                                                                 |
| `die.py`    | the processor package and its 512 cells                                                      |
| `film.py`   | puts them together, moves them and the camera, renders frames and measures them for the page |
| `encode.sh` | turns frames into the clips and stills in `src/assets/film/`                                 |
| `share.mjs` | lays the headline over a render of its own: `public/share.jpg`, for links to the site        |

One Blender unit is 10 cm. A frame depends only on its leg and its place in it, so any frame can be drawn on its own.

## Rendering it again

You need Blender 5.3, ffmpeg with x264 and x265, and this repository's `node_modules` (fonts, sharp and Playwright's
Chromium). It was made on a Mac; other graphics cards that Blender supports are picked up too, but nobody has tried one.
Frames go to `FILM_WORK`, by default a folder called `film-work` next to the repository. The wide cut is rendered at
3840 by 2160 and the upright one at 1440 by 2560, 593 frames each, at 16 bits a channel. On an M6 the wide cut took four
and a quarter hours and fills 30 GB, the upright one two hours and 13 GB. The first render on a machine also spends some
minutes compiling Blender's GPU kernels.

```bash
blender -b --factory-startup -P film/film.py -- look desk:0 card:0.56 places:1 --scale 0.5   # a few single frames, small
blender -b --factory-startup -P film/film.py -- render in                                    # up to the chip
blender -b --factory-startup -P film/film.py -- render out                                   # away from it
blender -b --factory-startup -P film/film.py -- chip                                         # the chip asleep, and with every cell lit
blender -b --factory-startup -P film/film.py -- measure                                      # where things are in the frame
film/encode.sh ../film-work desk

blender -b --factory-startup -P film/film.py -- share                                        # the picture for links to the site
node film/share.mjs ../film-work
```

Add `--phone` to each for the upright cut, and `phone` in place of `desk`. `render` skips frames that are
already on disk; `--fresh` draws them again. `--grey` draws quick unlit blocking instead, which is enough for judging
movement.

After `measure`, run `npm run format`: it writes plain JSON. Commit the clips only when they are final: every new encode
stays in the repository's history.

Some numbers live in two places that must agree. `tests/film.test.mjs` checks them:

- How many frames a leg has: `LEGS` in `film.py`, and as frame numbers in `encode.sh`.
- How much scroll the last two legs get: `SCROLL` in `film.py` and `src/lib/legs.ts`. Daybreak runs across both.
- The sentence on the page and the ten experts each word lights: `route` and `SENTENCE` in `film.py` repeat
  `src/scripts/router.ts` and `src/pages/index.astro`. How strongly older words glow: `TRACE` in `film.py` and in
  `src/scripts/chip.ts`.
