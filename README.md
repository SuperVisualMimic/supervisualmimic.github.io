# SuperVisualMimic

A static project site for *Learning Perceptive Humanoid Control in Hours*. The repository root is the GitHub Pages publishing directory.

## Local preview

From this directory, run the following command and open [the local site](http://127.0.0.1:8055/).

```sh
uv run --no-project --with rangehttpserver python -m RangeHTTPServer 8055 --bind 127.0.0.1
```

The simulator loads inside the homepage as its section approaches the viewport. Leaving that section suspends the simulation while preserving its state. The standalone demo is available at `/web_demo/`, and the scene builder at `/web_demo/?mode=builder`. The demo’s numerical parity check is available at `/web_demo/test.html`.

Select **Director** in the camera controls, or open `/web_demo/?camera=director`, to follow G1 through each landing. After a crossing, **Replay last obstacle** plays that attempt from the side at half speed. Open **Policy depth** during replay to see the depth image used for each action.

## Research assets

- The opening sequence uses 64 frames of the seed-2 policy clearing a held-out 76 cm box. The first view shows the full G1 running toward the box. Scrolling carries it through takeoff and landing, reveals **SuperMimic**, and opens **Visual**, in the depth-image gradient, between the two words. Wide and portrait camera framings keep the full robot in view. The play button replays the full approach and the timeline supports direct control.
- `media/motions/` holds the nine full-length Blender renders of the seed-2 policy, sampled at its native 50 Hz. Each library card starts at the pose in its poster. Select a card to watch from the beginning or run its terrain in the simulator.
- The [results section](http://127.0.0.1:8055/#results) features two scroll-driven comparisons. Both plots advance all methods on a shared GPU-hour axis. The PHP plot pauses at the three seeds’ first perfect checkpoints, then expands to include the full two-stage training budget. Reduced-motion mode shows complete charts immediately. Each figure includes its checkpoint table and CSV.
- The main sequence continues with the terrain-input ablation and the course sequence for unseen-pair course 065. The scroll position is its timeline: scrolling lines up the three obstacles, assembles the course along the generator’s route and carries the seed-2 rollout through, 648 frames in all. Play, the chapter buttons and the scrubber move the page along that same timeline, and captions follow the frame. Wide and portrait framings load as lazy four-frame WebP sheets (`media/course-wide-*`, `media/course-tall-*`). Reduced-motion mode shows the assembled course until Play is pressed. The [rollout record](media/course-rollout.json) identifies the checkpoint, seeds, crossings and the training counts behind the labels. The obstacles’ flight into place is an illustration, while their final poses and every robot pose are recorded. An earlier narrated video of the same course and checkpoint remains at `media/unseen-course.mp4` with [its own record](media/unseen-course.json). Full-course completion and simulator transfer use the project evaluation tables.
- [Featured figure provenance](data/featured-provenance.md) records the differences between single checkpoints and manuscript scores. To rebuild and verify the two featured datasets, run `python3 tools/build_featured.py ../supermimic_ws/results/efficiency --verify ../supermimic_ws/paper/figures` with MuPDF’s `mutool` installed. To refresh the saved supporting datasets, run `python3 tools/build_figures.py ../supermimic_ws/results/efficiency` with NumPy installed.
- `tools/course_sequence/` rebuilds the course sequence on the training workstation: `capture.py` records the rollout with the project’s evaluator, `render.py` draws both framings in Blender 4.2 from that record and the paper’s G1 scene file, and `pack.py` writes the sheets and metadata into `media/`. Each script’s header gives its command line.
- `web_demo/` contains the project’s browser demo, including the full-precision seed-2 policy, robot model, terrain library and vendored runtimes. The embedded and standalone simulators load the same 38.9 MB gzip-compressed ONNX export (`web_demo/assets/policy.f32.onnx.gz`). Upstream licenses are included alongside those runtimes.
