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
ff = ["ffmpeg", "-nostdin", "-y", "-loglevel", "error"]
scale = "scale=1440:810:out_color_matrix=bt709:out_primaries=bt709:out_transfer=bt709"
encoding = [
    "-an", "-map_metadata", "-1", "-c:v", "libx264", "-preset", "fast",
    "-crf", "20", "-pix_fmt", "yuv420p", "-g", "30", "-movflags", "+faststart",
    "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
]

def sequence(name, folder):
    # The close camera pass begins 11 frames into the flight. Hold the
    # measurements for 38 frames, then reach the lab viewpoint on frame 97.
    motion = [frames / f"{name}-{i:03d}.png" for i in range(60)]
    labels = [frames / f"{name}-label-{i:02d}.png"
              for i in [*range(14), *([13] * 18), *range(39, 45)]]
    timeline = motion[11:36] + labels + motion[36:] + [motion[-1]] * 16
    for i, frame in enumerate(timeline):
        if not frame.is_file():
            raise FileNotFoundError(frame)
        (folder / f"{i:03d}.png").symlink_to(frame)


# FFmpeg's P decreases from 1 to 0. Signed distance to a slightly inclined
# plane controls the soft blend, a lime halo and a narrow luminous core.
scan = (
    "st(0,X/W+.10*(Y/H-.5)+1.24*(P*P*(3-2*P))-1.12);"
    "st(1,clip(.5+ld(0)*16,0,1));"
    "st(2,abs(ld(0)));"
    "st(3,.42*exp(-ld(2)*30)+.58*exp(-ld(2)*250));"
    "st(4,if(eq(PLANE,0),226,if(eq(PLANE,1),48,113)));"
    "lerp(lerp(lerp(B,A,ld(1)),ld(4),ld(3)),if(eq(PLANE,0),235,128),clip(1-ld(2)*600,0,1))"
)


def clip(name, path, start=0, duration=None):
    print(name, flush=True)
    # The last 32 frames of the setup reveal a held lab image. Motion and
    # the depth clock both begin at 3.8 seconds, exactly as in the raw edit.
    lut = "lutyuv=y=(val-64)*0.83+64," if path.suffix.lower() == ".mov" else ""
    lab = f"{lut}{scale},format=yuv444p,setsar=1,fps=60,settb=1/60"
    setup = "scale=1440:810:out_color_matrix=bt709,format=yuv444p,setsar=1,settb=1/30"
    with tempfile.TemporaryDirectory(dir=dest) as folder:
        sequence(name, Path(folder))
        # The expression uses st/ld registers shared across slices in xfade.
        # Evaluate it on one thread to avoid speckling at the scan boundary.
        cmd = ff + ["-filter_complex_threads", "1", "-ss", str(start), "-i", str(path),
                    "-framerate", "30", "-i", str(frames / f"{name}-wide-%03d.png"),
                    "-framerate", "30", "-i", str(Path(folder) / "%03d.png"),
                    "-filter_complex",
                    f"[0:v]{lab},tpad=start=32:start_mode=clone[lab];"
                    f"[1:v]{setup}[wide];[2:v]{setup}[close];"
                    "[wide][close]xfade=duration=0.266667:offset=0.366667,fps=60,settb=1/60[render];"
                    f"[render][lab]xfade=transition=custom:duration=0.533333:offset=3.266667:expr='{scan}'[out]",
                    "-map", "[out]"]
        if duration:
            cmd += ["-t", str(3.8 + duration)]
        result = Path(folder) / f"{name}.mp4"
        subprocess.run(cmd + encoding + [result], check=True)

        # Reuse the exact trajectory in reverse, omitting the hold and labels.
        back = Path(folder) / f"{name}-back.mp4"
        subprocess.run(ff + ["-t", "3.266667", "-i", result, "-vf",
            "fps=30,select='lt(n,36)+between(n,74,97)',reverse,settb=1/60,setpts=N",
            "-r", "60", "-frames:v", "60", *encoding, back], check=True)
        # Only one quarter of the panorama moves on hover.
        preview = Path(folder) / f"{name}-hover.mp4"
        subprocess.run(ff + ["-framerate", "20", "-i", frames / f"{name}-hover-%03d.png",
            "-vf", "scale=out_color_matrix=bt709,format=yuv420p", *encoding, preview], check=True)
        for movie in (result, back, preview):
            movie.replace(dest / movie.name)


def webp(path, source):
    subprocess.run(["cwebp", "-quiet", "-q", "86", source, "-o", dest / path], check=True)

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
if "dash" in skills:
    webp("dash.webp", frames / "dash-label-13.png")
