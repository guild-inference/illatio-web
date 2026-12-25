#!/bin/bash
# Turns rendered frames into the clips and stills the home page scrubs through.
#   film/encode.sh <frames dir> <desk|phone> [out dir]
# Every clip has a keyframe every few frames and no B-frames, so a seek decodes almost nothing. Stills are cut from the
# finished clip, not from the render, so a still and the frame that replaces it are the same picture.
set -euo pipefail
frames=$1 cut=$2 out=${3:-$(dirname "$0")/../src/assets/film}
mkdir -p "$out"
[ "$cut" = desk ] && { gop=8 crf=21; } || { gop=5 crf=24; }

clip() { # name run first last
  ffmpeg -v error -y -framerate 30 -start_number "$3" -i "$frames/$2_%04d.png" -frames:v $(($4 - $3 + 1)) \
    -vf "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p" -an -c:v libx264 -profile:v high -preset slow -crf $crf \
    -g $gop -keyint_min $gop -sc_threshold 0 -bf 0 -x264-params "aq-mode=3:aq-strength=0.9:deblock=-1,-1" \
    -color_primaries bt709 -color_trc bt709 -colorspace bt709 -movflags +faststart "$out/$1-$cut.mp4"
  still "$out/$1-$cut.mp4" 0 "$1-$cut"
}
still() { # clip frame name
  ffmpeg -v error -i "$1" -vf "select=eq(n\,$2)" -frames:v 1 -f image2pipe -c:v png - |
    node -e "require('sharp')(require('fs').readFileSync(0)).webp({ quality: 80, smartSubsample: true }).toFile('$out/$3.webp')"
}
# Legs, as frame numbers: see LEGS in film.py.
clip desk in 0 72 &
clip open in 72 150 &
clip card in 150 246 &
clip places out 0 114 &
clip home out 114 210 &
clip morning out 210 276 &
wait
# Single frames for reduced motion and for the page without JavaScript.
still "$frames/in_0204.png" 0 "stack-$cut"
still "$frames/out_0097.png" 0 "three-$cut"
still "$frames/out_0276.png" 0 "end-$cut"
ls -l "$out" | awk -v c="-$cut" '$9 ~ c {printf "%-22s %6.0f KB\n", $9, $5 / 1024}'
