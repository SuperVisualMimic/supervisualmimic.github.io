# Hardware replay

Open the [local hardware section](http://127.0.0.1:8055/#hardware). The page serves the panorama, clips and depth captures in `media/hardware/`. The original videos and logs in `media/real/` stay local.

The overview is a Blender panorama with four poses sampled from G1 simulations. Hovering over a skill or focusing it with the keyboard plays a short preview from the same simulation. Select a skill to follow the camera into that scene. Swipe to explore on small screens. **All skills** or Escape takes the camera back to the panorama. Without JavaScript each link opens the corresponding film directly.

Each skill shows one take. A 3.8-second setup introduces the obstacle, holds on the measured edges and scans into the first lab frame. The setups share the white G1, charcoal grid, lime inlays and lighting from the [course renderer](../course_sequence/stage.py). The poses in the panorama illustrate the skills. The hardware films show the actual experiments.

| Skill | Selected recording | Along path | Across path | Height |
| --- | --- | ---: | ---: | ---: |
| Dash vault | Take 2, side | 50.8 cm | 61.0 cm | 76.2 cm |
| Gap jump | Running take 2, side | 40 cm | 70.3 cm | 40 cm |
| Box step | Running take 1 | 47.6 cm | 76.2 cm | 38.1 cm |
| Box climb | Take 3, side | 61.0 cm | 76.2 cm | 50.8 cm |

The vault uses 20 × 24 × 30 inches. The other boxes are oriented to match the video. The gap jump row gives the size of each platform. The clear distance between their facing edges is 40 cm, so their centres are 80 cm apart.

After the first pass, the vault and jump replay at half speed with onboard depth alongside. The climb replays at full speed with depth. The step replays at full speed without depth. Replay setup restarts the entire sequence. With reduced motion enabled, the first view pauses on the measurements and playback stops after one pass.

## Camera alignment

Each shot finishes at a perspective camera fitted to the visible case corners in the opening video frame, measured at 960 × 540. The two jump platforms are parallel, with the camera fitted to their measured spacing. The mats, handles and corner hardware provide additional landmarks. The final step pose is estimated from the camera view. These poses illustrate the setup and do not measure tracking error.

Blender renders two overlapping passes along one camera path. The first shows all four stations. The second follows the same obstacle in the coordinates of its lab camera. The passes overlap for eight frames at 30 fps. The dimensions hold for 38 frames. A lime scan reveals the first lab frame over the final 32 frames at 60 fps for the vault, jump and step. Camera footage and the sensor clock start together at 3.8 seconds. The return clip reverses the camera path at double speed and skips the labels and scan.

For the climb, Blender uses the 1⅓ seconds of telemetry immediately before the camera recording starts. It samples the joint angles and IMU orientation at 60 fps. The log lacks global position, so the renderer estimates travel from the planted foot and anchors the last pose to the measured camera view. The G1 walks in from the left after the measurements. A right-to-left scan over the last 24 frames reaches the walking robot just as the recording begins.

## Rebuild

Start in the site root with Blender 5.1, Node 22, Python 3 with NumPy and Playwright, Google Chrome, FFmpeg with libx264, and cwebp. The renderer uses the local paper assets `work/parkour_pipeline/vault.npz` and `work/parkour_pipeline/figure2/recording/visor.py`. On this Mac the Blender Python distribution supplies NumPy.

### Panorama

The panorama also uses `vault.bin`, `jump_35.bin`, `high_step.bin` and `low_climb_58.bin` from `work/ad/recordings/`. The station table in `render.py` defines the frame, heading and placement for each pose. The G1 mesh order comes from `web_demo/assets/meta.json`. To inspect a half-resolution preview, append `--proof` to the Blender command and skip the WebP conversion.

```sh
overview=$(mktemp -d /tmp/g1-overview.XXXXXX)
/Applications/Blender.app/Contents/MacOS/Blender --background --factory-startup \
  --python-exit-code 1 --python tools/hardware/render.py -- \
  work/parkour_pipeline/vault.npz "$overview" --panorama
cwebp -q 92 -m 6 "$overview/overview.png" -o media/hardware/overview.webp
```

### Films, hover previews and returns

Run the three Blender passes into one directory. The flight and hover passes use the same simulation recordings as the panorama.

```sh
shots=$(mktemp -d /tmp/g1-hardware.XXXXXX)
render_hardware() {
  /Applications/Blender.app/Contents/MacOS/Blender --background --factory-startup \
    --python-exit-code 1 --python tools/hardware/render.py -- \
    work/parkour_pipeline/vault.npz "$shots" "$@"
}
render_hardware
render_hardware --flight
render_hardware --hover
python3 tools/hardware/annotate.py "$shots"
/Applications/Blender.app/Contents/Resources/5.1/python/bin/python3.13 \
  tools/hardware/pack.py "$shots"
```

Append `--proof` to a render command to inspect a few frames. To rebuild just the jump, pass `--only gap` to all three Blender passes and add `gap` after the output directory in the annotation and packing commands. The renderer skips existing frames, so use a fresh directory when changing the scene. Blender projects the measured edges into each shot for the SVG annotation pass. If dimensions change, also update the corresponding `data-size` in `index.html`. Keep `setupSeconds` and the return timing in `hardware.js` aligned with the video edit in `pack.py`.

## Recorded depth

Camera and sensor alignment is approximate. The offsets in `pack.py` use the visible poses and IMU impacts. The camera and the robot did not share a timecode. Playback follows the capture timestamps without modeling control latency.

The climb pairs `box_climb/3.mp4` with `box_climb/3_depth/telemetry.npz` under `media/real/`. The video starts about 91.11 seconds into the log. Both feet return to floor level around 8.68 seconds in the film and 99.79 seconds in the log. The page uses the recorded 87 × 58 depth frames with the same color scale as the other skills.

Each depth JSON file gives sample times in milliseconds relative to the first frame of real motion. Each binary file contains one 87 × 58 row-major byte array per timestamp, covering 0.3 to 3 metres. The viewer selects the closest sample and hides depth throughout the setup.
