#!/usr/bin/env bash
# Record one rollout of the seed-2 visual policy for each of the benchmark's
# sixteen obstacle types, with ../course_sequence/capture.py.
#   capture_skills.sh WORKSPACE OUT_DIR
# A held-out clip that runs straight at the obstacle is used where the test set
# has the type, a training clip for the three types it lacks. A skill is tried
# with further seeds and clips until the robot crosses its obstacle and finishes.
set -uo pipefail
W=$(realpath "$1"); OUT=$(realpath "$2"); HERE=$(dirname "$(realpath "$0")")
CHECKPOINT=$W/supermimic/logs/SuperMimic-Terrain-G1/2026-11-27_11-51-57/snapshots/100000
DATA=$W/data/php_stage6_single_split
mkdir -p "$OUT/skills"
cd "$W/supermimic"
SKILLS="dash_vault cat_vault speed_vault hurdle low_step high_step low_climb_58 low_climb_76 low_climb_94 high_climb_58 high_climb_76 high_climb_94 high_roll_134 low_roll_78 low_roll_90 jump_35"
for skill in $SKILLS; do
  [ -f "$OUT/skills/$skill.npz" ] && { echo "$skill: kept"; continue; }
  # straight runs first, then the rest; held-out clips before training clips
  clips=$( { ls "$DATA"/test/${skill}__*forward*.npz "$DATA"/test/${skill}__*.npz "$DATA"/train/${skill}__*forward*.npz "$DATA"/train/${skill}__*.npz 2>/dev/null; } | awk '!seen[$0]++' | head -4)
  done=0
  for clip in $clips; do
    for seed in 7 13 21; do
      log=$OUT/skills/$skill.log
      WANDB_MODE=disabled MUJOCO_GL=disable .venv/bin/python "$HERE/../course_sequence/capture.py" "$CHECKPOINT" "$clip" "$OUT/skills/$skill.try.npz" --seed $seed > "$log" 2>&1
      line=$(grep '^{"clip"' "$log" | tail -1)
      ok=$(python3 -c "import json,sys; d=json.loads(sys.argv[1]) if sys.argv[1] else {}; s=d.get('scores',{}); print(int(bool(s) and s.get('crossed')==s.get('obstacles') and s.get('obstacles',0)>=1 and bool(s.get('finished')) and not s.get('lost')))" "$line" 2>/dev/null)
      echo "$skill $(basename "$clip") seed $seed -> ${ok:-0} $(echo "$line" | cut -c1-150)"
      if [ "${ok:-0}" = "1" ]; then mv "$OUT/skills/$skill.try.npz" "$OUT/skills/$skill.npz"; done=1; break 2; fi
    done
  done
  [ $done = 1 ] || echo "$skill: NO CLEAN ROLLOUT"
  rm -f "$OUT/skills/$skill.try.npz"
done
ls "$OUT/skills"/*.npz 2>/dev/null | wc -l
touch "$OUT/skills/capture.done"
