"""Build web clips and timestamped depth strips from local camera originals.

python3 tools/hardware/pack.py /tmp/shots
Requires NumPy, FFmpeg with libx264 and cwebp. Originals stay in media/real.
"""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np

root = Path(__file__).resolve().parents[2] / "media"
src, dest = root / "real", root / "hardware"
dest.mkdir(exist_ok=True)
frames = Path(sys.argv[1]).resolve()
skills = sys.argv[2:] or ("dash", "gap", "step", "climb")
setup_frames = 186  # At 60 fps, including the scan. Keep hardware.js in sync.
ff = ["ffmpeg", "-nostdin", "-y", "-loglevel", "error"]
scale = "scale=1440:810:out_color_matrix=bt709:out_primaries=bt709:out_transfer=bt709"
encoding = [
    "-an", "-map_metadata", "-1", "-c:v", "libx264", "-preset", "fast",
    "-crf", "20", "-pix_fmt", "yuv420p", "-g", "30", "-movflags", "+faststart",
    "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
]

def sequence(name, folder):
    # Start on the selected obstacle. The first 15 frames move into the
    # measured view, then the annotations hold for 38 frames at 30 fps.
    climb = name == "climb"
    motion = [frames / f"{name}-{i:03d}.png" for i in range(116 if climb else 60)]
    labels = [frames / f"{name}-label-{i:02d}.png"
              for i in [*range(14), *([13] * 18), *range(39, 45)]]
    timeline = motion[21:36] + labels
    if climb:
        # Only the walk is rendered at native 60 fps. Frame 115 is the
        # reference pose at the cut, after the 80 moving frames.
        timeline = [frame for frame in timeline for _ in range(2)] + motion[35:115]
    else:
        timeline += motion[36:] + [motion[-1]] * 16
    for i, frame in enumerate(timeline):
        if not frame.is_file():
            raise FileNotFoundError(frame)
        (folder / f"{i:03d}.png").symlink_to(frame)


# FFmpeg's P decreases from 1 to 0. Signed distance to a slightly inclined
# plane controls the soft blend, a lime halo and a narrow luminous core.
scan = (
    "st(0,{plane});"
    "st(1,clip(.5+ld(0)*16,0,1));"
    "st(2,abs(ld(0)));"
    "st(3,.42*exp(-ld(2)*30)+.58*exp(-ld(2)*250));"
    "st(4,if(eq(PLANE,0),226,if(eq(PLANE,1),48,113)));"
    "lerp(lerp(lerp(B,A,ld(1)),ld(4),ld(3)),if(eq(PLANE,0),235,128),clip(1-ld(2)*600,0,1))"
)


def preview(name, movie, folder):
    # All offsets are relative to the first real frame. Follow the G1 with
    # a square crop, starting the slow-motion excerpt on its exact poster.
    #            frame, length, centre at start/end (1440 px wide), playback fps
    first, count, x0, x1, rate = {
        "dash":  (41, 24, 510, 698, 20),
        "gap":   (86, 24, 676, 874, 20),
        "step":  (40, 18, 570, 666, 18),
        "climb": (253, 42, 622, 692, 30),
    }[name]
    image = folder / "poster.png"
    film = folder / f"{name}-hover.mp4"
    crop = f"crop=810:810:{x0-405}+{x1-x0}*n/{count-1}:0"
    subprocess.run(ff + ["-ss", f"{(setup_frames+first)/60:.6f}", "-i", movie,
        "-filter_complex", f"[0:v]{crop},split[poster][motion];"
        f"[motion]scale=648:648:out_color_matrix=bt709,settb=1/{rate},setpts=N[clip]",
        "-map", "[poster]", "-frames:v", "1", image,
        "-map", "[clip]", "-frames:v", str(count), "-r", str(rate), *encoding, film], check=True)
    still = folder / f"{name}.webp"
    subprocess.run(["cwebp", "-quiet", "-q", "86", image, "-o", still], check=True)
    return still, film


def clip(name, path, start=0, duration=None):
    print(name, flush=True)
    # Take 3 enters from the left. Sweep from the right and cross the
    # walking G1 last, just as its recorded motion starts.
    climb = name == "climb"
    rate = 60 if climb else 30
    sweep = 24 if climb else 32
    plane = ("1.07-X/W-.07*(Y/H-.5)-1.14*(1-P)*(1-P)" if climb else
             "X/W+.10*(Y/H-.5)+1.24*(P*P*(3-2*P))-1.12")
    lut = "lutyuv=y=(val-64)*0.83+64," if path.suffix.lower() == ".mov" else ""
    lab = f"{lut}{scale},format=yuv444p,setsar=1,fps=60,settb=1/60"
    setup = "scale=1440:810:out_color_matrix=bt709,format=yuv444p,setsar=1,fps=60,settb=1/60"
    with tempfile.TemporaryDirectory(dir=dest) as folder:
        sequence(name, Path(folder))
        result = Path(folder) / f"{name}.mp4"
        back = Path(folder) / f"{name}-back.mp4"
        # Reverse the unscanned camera move at double speed, skipping the labels.
        approach_frames = 40 if climb else 24  # At 30 fps.
        # The expression uses st/ld registers shared across slices in xfade.
        # Evaluate it on one thread to avoid speckling at the scan boundary.
        cmd = ff + ["-filter_complex_threads", "1", "-ss", str(start), "-i", str(path),
                    "-framerate", str(rate), "-i", str(Path(folder) / "%03d.png"),
                    "-filter_complex",
                    f"[0:v]{lab},tpad=start={sweep}:start_mode=clone[lab];"
                    f"[1:v]{setup},split[render][return];"
                    f"[return]fps=30,select='lt(n,15)+between(n,53,{52+approach_frames})',reverse,settb=1/60,setpts=N[back];"
                    f"[render][lab]xfade=transition=custom:duration={sweep/60:.6f}:offset={(setup_frames-sweep)/60:.6f}:"
                    f"expr='{scan.format(plane=plane)}'[out]",
                    "-map", "[back]", "-r", "60", "-frames:v", str(15 + approach_frames), *encoding, back,
                    "-map", "[out]"]
        if duration:
            cmd += ["-t", str(setup_frames / 60 + duration)]
        subprocess.run(cmd + encoding + [result], check=True)
        for movie in (result, back, *preview(name, result, Path(folder))):
            movie.replace(dest / movie.name)

def depth(name, path, zero, duration):
    # Align the external video to the nearest recorded depth capture by time.
    # These are sensor samples, not a reconstruction of network update times.
    with np.load(path) as d:
        seconds = d["depth_stamp"] - d["stamp"][0] - zero
        use = (seconds >= -.04) & (seconds <= duration+.04)
        pixels = d["depth_frames"][use].reshape(-1,58,87)
        assert np.isfinite(pixels).all() and pixels.min() >= -.501 and pixels.max() <= .501
        time = (seconds[use]*1000).round().astype(int).tolist()
        assert np.all(np.diff(time) > 0)
    # One byte per sample. The browser applies the same palette as the vision section.
    (dest / f"{name}.bin").write_bytes(np.rint((pixels+.5)*255).astype("u1").tobytes())
    (dest / f"{name}.json").write_text(json.dumps(time)+"\n")

# Sensor offsets estimate alignment using visible poses and IMU impacts.
for name, folder, start, length, offset in [
    ("dash", "dash_vault/sucess_2", 0, 1.85, 52.61),
    ("gap", "gap_jump/run_mode/success_2", .45, 2.70, 65.365),
]:
    if name not in skills:
        continue
    run = src / folder
    clip(name, next(run.glob("side*.mp4")), start, length)
    depth(name, next(run.glob("*/telemetry.npz")), offset + start, length)

if "step" in skills:
    clip("step", src / "box_step/run_mode/1.mp4")
if "climb" in skills:
    run = src / "box_climb"
    # Take 3's opening pose matches 91.11 s in the log. Both feet are back
    # on the floor at about 8.68 s in the video and 99.79 s in telemetry.
    clip("climb", run / "3.mp4")
    depth("climb", run / "3_depth/telemetry.npz", 91.11, 10.15)
