#!/usr/bin/env bash
# Render every frame of the transfer sequence, each simulator with its own
# interpreter and environment, as the paper figure's rebuild.sh sets them up.
#   render_all.sh WORKSPACE OUT_DIR
# Run plan.py first. Frames that exist are kept; delete them to render again.
set -euo pipefail
W=$(realpath "$1")
OUT=$(realpath "$2")
HERE=$(dirname "$(realpath "$0")")
# Isaac Sim asks for its licence when it starts and stops without an answer.
# Accept it yourself beforehand (OMNI_KIT_ACCEPT_EULA in your environment).
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1
for layout in wide tall; do
  "$W/.sim-envs/reference/bin/python" "$HERE/render.py" mujoco "$layout" "$W" "$OUT" || true
  PYTHONPATH="$W/.sim-envs/genesis-rgb:$W/supermimic/src" "$W/.sim-envs/genesis/bin/python" "$HERE/render.py" genesis "$layout" "$W" "$OUT" || true
  LD_LIBRARY_PATH="$W/.sim-envs/isaac-libs/lib:${LD_LIBRARY_PATH:-}" "$W/.sim-envs/isaac/bin/python" "$HERE/render.py" isaac "$layout" "$W" "$OUT" || true
done
for layout in wide tall; do
  for sim in isaac mujoco genesis; do
    echo "$sim $layout: $(find "$OUT/frames/$layout/$sim" -name 'f_*.png' | wc -l) frames"
  done
done
