# The film on the home page

A desk at night, the PC on it opened up, morning. The home page scrubs through it as you scroll. Everything in it is
modelled in Python here and path-traced in Blender: no downloaded models, no photographs, no generated video.

| file        | what it makes                                                                                |
| ----------- | -------------------------------------------------------------------------------------------- |
| `kit.py`    | units, materials, small parts (screws, fans, chips), look-dev light, one render at a time    |
| `room.py`   | the desk, the wall, the window and the light from night to morning                           |
| `case.py`   | the PC case, its glass, fans and cables                                                      |
| `board.py`  | the motherboard, CPU cooler, four RAM sticks and the SSD                                     |
| `card.py`   | the graphics card, in layers                                                                 |
| `die.py`    | the processor package and its 512 cells                                                      |
| `film.py`   | puts them together, moves them and the camera, renders frames and measures them for the page |
| `encode.sh` | turns frames into the clips and stills in `src/assets/film/`                                 |

One Blender unit is 10 cm. A frame depends only on its leg and its place in it, so any frame can be drawn on its own.

## Rendering it again

You need Blender 5.3, ffmpeg with x264, and this repository's `node_modules` (fonts and sharp). Frames go to
`FILM_WORK`, by default a folder called `film-work` next to the repository. A wide frame takes about ten seconds on an
M6; the first render on a machine spends some minutes compiling Blender's GPU kernels.

```bash
blender -b --factory-startup -P film/film.py -- look desk:0 card:0.56 places:1      # a few single frames
blender -b --factory-startup -P film/film.py -- render in                           # up to the chip
blender -b --factory-startup -P film/film.py -- render out                          # away from it
blender -b --factory-startup -P film/film.py -- chip                                # the chip asleep, awake and chosen
blender -b --factory-startup -P film/film.py -- measure                             # where things are in the frame
film/encode.sh ../film-work/frames/desk desk
```

Add `--phone` to each for the upright cut, and give `encode.sh` `frames/phone phone`. `render` skips frames that are
already on disk. `--grey` draws quick unlit blocking instead, which is enough for judging movement.

The length of each leg lives in two places that must agree: `LEGS` in `film.py` and in `src/lib/legs.ts`. The words on
the page and the ten experts they light are the same too: `route` in `film.py` repeats `src/scripts/router.ts`.
