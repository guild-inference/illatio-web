#!/bin/bash
# Turns rendered frames into the clips and stills the home page scrubs through.
#   film/encode.sh <work dir> <desk|phone> [out dir]
# The work dir holds frames/<cut>/ and chip/, as film.py leaves them.
#
# Every clip is made twice. The fine one keeps all the pixels of the render and 10 bits a channel. It is HEVC, for machines
# that decode that in hardware. The light one is H.264 and plays everywhere. src/scripts/stage.ts chooses.
# Both have a keyframe every few frames and no B-frames, so a seek decodes almost nothing.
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
# The light clips: one step coarser and the print on the memory chips goes; the wood loses its grain even earlier.
# The fine ones cannot be told from the render on a 4K screen. Three steps coarser and the cooling fins get coloured specks.
if [ "$cut" = desk ]; then
  size=1920:1080 chip=2560:1440 gop=8 crf=24 wood=19 fine_gop=6 fine_crf=24 fine_wood=19 color=0
else # Upright, the thin blue lines on the chip turn green unless colour gets finer steps than light.
  size=810:1440 chip=1080:1920 gop=5 crf=25 wood=22 fine_gop=5 fine_crf=28 fine_wood=21 color=-6
fi
# Below 90 the fine pictures lose the grain of the desk and the circuits on the chip.
light=82 sharp=90
# The night a little more open than it was rendered; the morning stays as it is.
grade="format=gbrp16le,curves=all='0/0 0.10/0.125 0.25/0.315 0.5/0.58 0.8/0.84 1/1'"
to() { echo "scale=$1:flags=lanczos+accurate_rnd"; }
# The quick way from video back to a picture comes out two shades too dark.
exact="scale=out_range=pc:flags=accurate_rnd+full_chroma_int:sws_dither=ed"

still() { # input filter name quality
  ffmpeg -v error -i "$1" -vf "$2" -frames:v 1 -f image2pipe -c:v png -pix_fmt rgb24 - |
    node -e "require('sharp')(require('fs').readFileSync(0)).webp({ quality: $4, smartSubsample: true }).toFile('$out/$3.webp')"
}
clip() { # name run first last [quality, fine quality]
  local input=(-v error -y -framerate 30 -start_number "$3" -i "$frames/$2_%04d.png" -frames:v $(($4 - $3 + 1)))
  local colors=(-color_primaries bt709 -color_trc bt709 -colorspace bt709 -movflags +faststart)
  ffmpeg "${input[@]}" -vf "$grade,$(to $size):out_color_matrix=bt709:out_range=tv:sws_dither=ed,format=yuv420p" -an \
    -c:v libx264 -profile:v high -preset veryslow -crf "${5:-$crf}" -g $gop -keyint_min $gop -sc_threshold 0 -bf 0 \
    -x264-params "aq-mode=3:aq-strength=0.9:deblock=-1,-1" "${colors[@]}" "$out/$1-$cut.mp4" &
  # x265 keeps every core busy by itself, so these come one after the other.
  ffmpeg "${input[@]}" -vf "$grade,scale=out_color_matrix=bt709:out_range=tv,format=yuv420p10le" -an \
    -c:v libx265 -tag:v hvc1 -preset slower -crf "${6:-$fine_crf}" \
    -x265-params "keyint=$fine_gop:min-keyint=$fine_gop:scenecut=0:open-gop=0:bframes=0:aq-mode=3:deblock=-1,-1:cbqpoffs=$color:crqpoffs=$color:log-level=error" \
    "${colors[@]}" "$out/$1-$cut-fine.mp4"
}
wait_all() { for job in $(jobs -p); do wait "$job" || exit 1; done; }
# Legs, as frame numbers: see LEGS in film.py. The first and the last leg stand still for a long look, and at the usual
# quality the grain of the desk smears.
clip desk in 0 72 $wood $fine_wood
clip open in 72 150
clip card in 150 273
clip places out 0 114
clip home out 114 234
clip morning out 234 318 $wood $fine_wood
wait_all
# What stands in until a clip has arrived is cut from the finished clip, not from the render, so that nothing changes when
# the clip takes over. Two legs start with a later picture: see poster in src/lib/legs.ts.
for name in desk open card home; do still "$out/$name-$cut.mp4" $exact $name-$cut $light & done
still "$out/desk-$cut-fine.mp4" $exact desk-$cut-fine $sharp &
# The chip, which the page lights itself.
for name in chip chip-lit; do
  still "$work/chip/$name-$cut.png" "$grade,$(to $chip)" $name-$cut $light &
  still "$work/chip/$name-$cut.png" "$grade" $name-$cut-fine $sharp &
done
# Single frames, for reduced motion and for the page without JavaScript.
for picture in "stack in_0224" "three out_0097" "back out_0180" "end out_0318"; do
  still "$frames/${picture#* }.png" "$grade,$(to $size)" ${picture% *}-$cut $light &
  still "$frames/${picture#* }.png" "$grade" ${picture% *}-$cut-fine $sharp &
done
still "$frames/in_0150.png" "$grade" card-$cut-fine $sharp &
wait_all
ls -l "$out" | awk -v c="-$cut" '$9 ~ c {printf "%-24s %6.0f KB\n", $9, $5 / 1024}'
