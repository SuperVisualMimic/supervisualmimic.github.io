# Hardware demos

Open the [local hardware section](http://127.0.0.1:8055/#hardware). The page serves the photos, clips and depth captures in `media/hardware/`. The original videos and logs in `media/real/` stay local.

The overview shows one frame from each real recording. Hover over a photo or focus it with the keyboard to play a short slow-motion excerpt. Choose **Watch full demo** or select the photo to expand it into the player. **All skills** or Escape shrinks the player back to the selected photo. The browser animates both directions using the current card position, including on the two-row mobile grid. Without JavaScript each link opens the corresponding film directly.

Each skill shows one take. A Blender setup introduces the obstacle and holds on the measured edges. The setups share the charcoal grid, lime inlays and lighting from the [course renderer](../course_sequence/stage.py).

| Skill | Selected recording | Along path | Across path | Height |
| --- | --- | ---: | ---: | ---: |
| Dash vault | Take 2, wide and side | 61.0 cm | 76.2 cm | 50.8 cm |
| Gap jump | Running take 2, wide and side | 40 cm | 70.3 cm | 40 cm |
| Box step | Running take 2, wide and side | 47.6 cm | 76.2 cm | 38.1 cm |
| Box climb | Take 3, side | 61.0 cm | 76.2 cm | 50.8 cm |

The vault and climb use the same box in the same orientation, with the 20-inch side vertical. The gap jump row gives the size of each platform. The clear distance between their facing edges is 40 cm, so their centres are 80 cm apart.

Each demo plays once. The vault, jump and step ease into half speed during the first 0.8 seconds of the approach, giving viewers time to see the obstacle in depth. The climb stays at full speed. The speed button overrides this timing for the selected demo. With reduced motion enabled, the first view pauses on the measurements.

The player shows **Rendered setup** while the dimensions are on screen and the camera moves. The source label fades as the lab comes into view. **Hardware** and **Recorded onboard depth** appear together once the recording fills the frame.

The inset stays in the upper right for every skill, with space beside the footage so the landing stays visible. On phones in portrait orientation, depth appears below the scrubber. The **Depth** switch applies across skills and leaves playback in place.

Dash vault, gap jump and box step stay on the wide camera through the landing. When both cameras cover the action, **Show side view** and **Show wide view** switch angles at the current time, even while paused. Scrubbing back before the side recording starts returns to the wide camera. At the end the player holds the final frame. **Replay demo** restarts the selected view, and the button below depth replays the other camera from the beginning of its hardware footage. Box climb has one camera.

## Camera alignment

Each shot finishes at a perspective camera fitted to the visible case corners in the opening video frame, measured at 960 × 540. The two jump platforms are parallel, with the camera fitted to their measured spacing. The mats, handles and corner hardware provide additional landmarks.

The film opens on frame 21 of the Blender flight. It moves in for 15 frames and holds the measurements for another 38 at 30 fps. The rest of the sequence runs at 60 fps. After the measurements fade, the camera pulls back and turns toward the lab viewpoint. It eases to a stop over 39 frames. The last 15 frames of this 48-frame transition dissolve into the lab, starting slightly earlier on the left where the G1 enters.

The first fully real frame is 154 (about 2.57 seconds). The running skills use extra wide-camera footage for the dissolve. That leaves all 80 frames preceding the side camera’s time zero available for the approach with depth. The crop gradually widens from the fitted Blender framing to include the landing. Box climb has no earlier footage, so it dissolves into the opening frame and plays from there.

The side clip is the time origin for depth. It corresponds to film frame 234 (3.90 seconds) for the running skills and 154 for the climb. The player loads `<skill>-side.mp4` on demand and adds the 3.90-second offset to the side camera clock. The scrubber and depth samples use the same film timeline in both views.

The dash vault keeps all 112 side-camera frames at 60 fps. Both views end at film frame 345, after the landing and the next stride. The last depth capture at 1.834 seconds is within half a sensor interval of the final camera frame.

## Rebuild

Start in the site root with Blender 5.1, Node 22, Python 3 with NumPy and Playwright, Google Chrome, FFmpeg with libx264, and cwebp. The renderer uses the local paper assets `work/parkour_pipeline/vault.npz` and `work/parkour_pipeline/figure2/recording/visor.py`. On this Mac the Blender Python distribution supplies NumPy.

### Optional simulation panorama

The [original panorama](../../media/hardware/overview.webp) is available separately. It uses `vault.bin`, `jump_35.bin`, `high_step.bin` and `low_climb_58.bin` from `work/ad/recordings/`. The station table in `render.py` defines the frame, heading and placement for each pose. The G1 mesh order comes from `web_demo/assets/meta.json`. To inspect a half-resolution preview, append `--proof` to the Blender command and skip the WebP conversion.

```sh
overview=$(mktemp -d /tmp/g1-overview.XXXXXX)
/Applications/Blender.app/Contents/MacOS/Blender --background --factory-startup \
  --python-exit-code 1 --python tools/hardware/render.py -- \
  work/parkour_pipeline/vault.npz "$overview" --panorama
cwebp -q 92 -m 6 "$overview/overview.png" -o media/hardware/overview.webp
```

### Films and hover previews

Run both Blender passes into one directory. The packer extracts the posters and hover clips from the side recordings before packaging the films. The `preview` function sets the first frame relative to the start of the recording, the number of frames, the horizontal crop and the slow-motion playback rate.

```sh
shots=$(mktemp -d /tmp/g1-hardware.XXXXXX)
render_hardware() {
  /Applications/Blender.app/Contents/MacOS/Blender --background --factory-startup \
    --python-exit-code 1 --python tools/hardware/render.py -- \
    work/parkour_pipeline/vault.npz "$shots" "$@"
}
render_hardware
render_hardware --flight
python3 tools/hardware/annotate.py "$shots"
/Applications/Blender.app/Contents/Resources/5.1/python/bin/python3.13 \
  tools/hardware/pack.py "$shots"
```

Append `--proof` to a render command to inspect a few frames. To rebuild just the step, pass `--only step` to both Blender passes and add `step` after the output directory in the annotation and packing commands. The renderer skips existing frames, so use a fresh directory when changing the scene. Blender projects the measured edges into each shot for the SVG annotation pass. If dimensions change, also update the corresponding `data-size` in `index.html`.

Keep `fps`, `realStart` and the running lead in `hardware.js` aligned with `FPS`, `REAL_START` and `LEAD_FRAMES` in `shots.py`.

## Recorded depth

Camera and sensor alignment is approximate. The camera and the robot did not share a timecode. The offsets in `shots.py` use the visible poses and IMU impacts. Playback follows the capture timestamps without modeling control latency.

The step pairs `box_step/run_mode/2.mp4` with `box_step/run_mode/depth/telemetry.npz` under `media/real/`. The footfalls put the start of the video about 55.16 seconds into the log.

The climb pairs `box_climb/3.mp4` with `box_climb/3_depth/telemetry.npz` under `media/real/`. The video starts about 91.11 seconds into the log. Both feet return to floor level around 8.68 seconds in the film and 99.79 seconds in the log. The page uses the recorded 87 × 58 depth frames with the same color scale as the other skills.

Each depth JSON file gives sample times in milliseconds relative to the start of the side clip. Negative timestamps cover the wide-camera approach. Each binary file contains one 87 × 58 row-major byte array per timestamp, covering 0.3 to 3 metres. The viewer selects the closest sample and hides depth throughout the rendered setup and dissolve.

To refresh just the depth files from the local logs, run the following from the site root.

```sh
/Applications/Blender.app/Contents/Resources/5.1/python/bin/python3.13 \
  tools/hardware/pack.py --depth-only
```
