#!/bin/bash
# Turns rendered frames into the clips and stills the home page scrubs through.
#   film/encode.sh <work dir> <desk|phone> [out dir]
# The work dir holds frames/<cut>/ and chip/, as film.py leaves them.
#
# Every clip has a keyframe every few frames and no B-frames, so a seek decodes almost nothing.
set -euo pipefail
work=$1 cut=$2 out=${3:-$(dirname "$0")/../src/assets/film}
frames=$work/frames/$cut
mkdir -p "$out"
for run in "in 273" "out 318"; do # ffmpeg ends a clip at the first gap and calls that a success
  for i in $(seq 0 "${run#* }"); do
    f=$(printf '%s/%s_%04d.png' "$frames" "${run% *}" "$i")
    [ -s "$f" ] || { echo "missing: $f" >&2; exit 1; }
  done
done
# One step coarser and the print on the memory chips goes; the wood loses its grain even earlier.
[ "$cut" = desk ] && { gop=8 crf=24 wood=19; } || { gop=5 crf=25 wood=22; }
# The night a little more open than it was rendered; the morning stays as it is.
grade="format=gbrp16le,curves=all='0/0 0.10/0.125 0.25/0.315 0.5/0.58 0.8/0.84 1/1'"

still() { # input filter name quality
  ffmpeg -v error -i "$1" -vf "$2" -frames:v 1 -f image2pipe -c:v png -pix_fmt rgb24 - |
    node -e "require('sharp')(require('fs').readFileSync(0)).webp({ quality: $4, smartSubsample: true }).toFile('$out/$3-$cut.webp')"
}
clip() { # name run first last [quality]
  ffmpeg -v error -y -framerate 30 -start_number "$3" -i "$frames/$2_%04d.png" -frames:v $(($4 - $3 + 1)) \
    -vf "$grade,scale=out_color_matrix=bt709:out_range=tv:sws_dither=ed,format=yuv420p" -an -c:v libx264 -profile:v high \
    -preset veryslow -crf ${5:-$crf} -g $gop -keyint_min $gop -sc_threshold 0 -bf 0 \
    -x264-params "aq-mode=3:aq-strength=0.9:deblock=-1,-1" -color_primaries bt709 -color_trc bt709 -colorspace bt709 \
    -movflags +faststart "$out/$1-$cut.mp4"
}
# Legs, as frame numbers: see LEGS in film.py. The first and the last leg stand still for a long look, and at the usual
# quality the grain of the desk smears.
clip desk in 0 72 $wood &
clip open in 72 150 &
clip card in 150 273 &
clip places out 0 114 &
clip home out 114 234 &
clip morning out 234 318 $wood &
wait_all() { for job in $(jobs -p); do wait "$job" || exit 1; done; }
wait_all
# What stands in until a clip has arrived is cut from the finished clip, not from the render, so that nothing changes when
# the clip takes over. Two legs start with a later picture: see poster in src/lib/legs.ts.
for name in desk open card home; do still "$out/$name-$cut.mp4" null $name 82 & done
# The chip, which the page lights itself.
for name in chip chip-lit; do still "$work/chip/$name-$cut.png" "$grade" $name 82 & done
# Single frames for reduced motion and for the page without JavaScript.
still "$frames/in_0224.png" "$grade" stack 82 &
still "$frames/out_0097.png" "$grade" three 82 &
still "$frames/out_0180.png" "$grade" back 82 &
still "$frames/out_0318.png" "$grade" end 82 &
wait_all
ls -l "$out" | awk -v c="-$cut" '$9 ~ c {printf "%-22s %6.0f KB\n", $9, $5 / 1024}'
