# SuperVisualMimic

A static project site for *Learning Perceptive Humanoid Control in Hours*. The repository root is the GitHub Pages publishing directory.

## Local preview

From this directory, run the following command and open [the local site](http://127.0.0.1:8055/).

```sh
uv run --no-project --with rangehttpserver python -m RangeHTTPServer 8055 --bind 127.0.0.1
```

## Browser demo

`web_demo/` contains the browser demo with its policy, robot model, terrain library and vendored runtimes. It runs inside the homepage and on its own:

| Address | Opens |
| --- | --- |
| `/web_demo/` | The simulator |
| `/web_demo/?mode=builder` | The scene builder |
| `/web_demo/?camera=director` | The simulator with a camera that follows each landing |
| `/web_demo/test.html` | The self-test |

**Control it yourself** hands the commands to the keys: W forward, A and D to turn, R to change between walk and run, Space to jump off a box and P to pause. On an obstacle, the robot finishes crossing it first. The other buttons choose a course, change the view or open the scene builder.

A reload does not refresh the simulator’s files. When they change, raise the `v=` number on their addresses in `simulator.js`, `web_demo/index.html`, `web_demo/test.html` and the imports in `web_demo/src/`.

Upstream licenses are included alongside the runtimes.

## Films and charts

The page plays finished files. The scripts that make them are in `tools/`, and their headers give the command lines.

| On the page | Files | Scripts |
| --- | --- | --- |
| Opening | `media/opening-*` | `tools/opening_sequence/` |
| Depth view | `media/vision-vault.*` | `tools/capture_vision.mjs` |
| Method film | `media/method.*` | `tools/method_sequence/` |
| Motion library | `media/motions/` | |
| Course and probe sequences | `media/course-*`, `media/probes-*` | `tools/course_sequence/` |
| Simulator-transfer sequence | `media/transfer-*` | `tools/transfer_sequence/` |
| Hardware previews | `media/hardware/` | [`tools/hardware/`](tools/hardware/README.md) |
| Charts | `data/` | `tools/build_featured.py`, `tools/build_figures.py` |

To record the depth view again, use the policy files from commit `6097b0c`. The records beside the films (`media/*-rollout.json`) say what was recorded and what is illustration.
