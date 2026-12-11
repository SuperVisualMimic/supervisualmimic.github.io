#!/usr/bin/env bash
# Render every frame of the opening in both framings.
#   render_all.sh BLENDER G1_SCENE.blend VISOR_DIR SKILLS_DIR OUT_DIR
set -uo pipefail
BLENDER=$1; SCENE=$2; VISOR=$3; SKILLS=$4; OUT=$5
HERE=$(dirname "$(realpath "$0")")
mkdir -p "$OUT"; rm -f "$OUT/render.done"
for framing in wide tall; do
  "$BLENDER" -b "$SCENE" --python "$HERE/render_opening.py" -- "$SKILLS" "$OUT" --visor "$VISOR" --framing $framing --samples 128 > "$OUT/render-$framing.log" 2>&1
  echo "$framing exit $? frames $(ls "$OUT/$framing" 2>/dev/null | wc -l)" >> "$OUT/render.status"
done
touch "$OUT/render.done"
