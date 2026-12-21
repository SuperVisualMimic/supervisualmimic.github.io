"""Build web clips and timestamped depth strips from local camera originals.

python3 tools/hardware/pack.py /tmp/shots
python3 tools/hardware/pack.py --depth-only
Requires NumPy, FFmpeg with libx264 and cwebp. Originals stay in media/real.
"""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np

sys.dont_write_bytecode = True
from shots import (shots, FPS, SETUP_FRAMES, DOLLY_FRAMES, MOVE_FRAMES,
                   DISSOLVE_FRAMES, REAL_START, LEAD_FRAMES)

root = Path(__file__).resolve().parents[2] / "media"
src, dest = root / "real", root / "hardware"
dest.mkdir(exist_ok=True)
frames = None if sys.argv[1] == "--depth-only" else Path(sys.argv[1]).resolve()
skills = sys.argv[2:] or tuple(shots)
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
    motion = [frames / f"{name}-{i:03d}.png" for i in range(21, 36)]
    labels = [frames / f"{name}-label-{i:02d}.png"
              for i in [*range(14), *([13] * 18), *range(39, 45)]]
    timeline = [frame for frame in motion + labels for _ in range(2)]
    assert len(timeline) == SETUP_FRAMES
    for j in range(MOVE_FRAMES):
        timeline.append(frames / f"{name}-{35 + min(j, DOLLY_FRAMES):03d}.png")
    for i, frame in enumerate(timeline):
        if not frame.is_file():
            raise FileNotFoundError(frame)
        (folder / f"{i:03d}.png").symlink_to(frame)


# Ease in the lab slightly earlier on the runner's side of the frame.
# xfade's P falls from one to zero. The fitted box stays still as it fades.
blend = (
    "st(0,clip(1.45*(1-P)-.45*X/W,0,1));"
    "lerp(A,B,ld(0)*ld(0)*(3-2*ld(0)))"
)


def wide_view(wide, count):
    # Pull back smoothly from the measured view. Use fractional source
    # coordinates so a slow camera move doesn't jump by whole pixels.
    lead = LEAD_FRAMES + DISSOLVE_FRAMES
    source = ["-ss", str(wide.zero - lead / FPS), "-i", src / wide.camera]
    left, top, width = wide.crop
    t = f"clip((in-{DISSOLVE_FRAMES})/{wide.pullback_frames},0,1)"
    progress = f"(1-cos(PI*{t}))/2"
    corners = []
    for i in range(4):
        for axis, start, far in (("x", left, i % 2), ("y", top, i // 2)):
            a = start + far * width
            b = 1 - wide.final_width + far * wide.final_width
            span = "W" if axis == "x" else "H"
            corners.append(f"{axis}{i}='{span}*({a}+({b-a})*{progress})'")
    graph = (
        f"fps={FPS},trim=end_frame={lead + count},"
        "scale=1920:1080:out_color_matrix=bt709,format=yuv444p,"
        f"perspective={':'.join(corners)}:eval=frame:interpolation=cubic,"
        "scale=1440:810,setsar=1,eq=contrast=1.11:brightness=-.028:saturation=1.09"
    )
    return source, graph


def preview(name, movie, folder):
    # All offsets are relative to the first side camera frame. Follow the G1 with
    # a square crop, starting the slow-motion excerpt on its exact poster.
    #            frame, length, centre at start/end (1440 px wide), playback fps
    first, count, x0, x1, rate = {
        "dash":  (41, 24, 510, 698, 20),
        "gap":   (86, 24, 676, 874, 20),
        "step":  (25, 18, 502, 644, 18),
        "climb": (253, 42, 622, 692, 30),
    }[name]
    image = folder / "poster.png"
    film = folder / f"{name}-hover.mp4"
    crop = f"crop=810:810:{x0-405}+{x1-x0}*n/{count-1}:0"
    subprocess.run(ff + ["-ss", f"{first/FPS:.6f}", "-i", movie,
        "-filter_complex", f"[0:v]{crop},split[poster][motion];"
        f"[motion]scale=648:648:out_color_matrix=bt709,settb=1/{rate},setpts=N[clip]",
        "-map", "[poster]", "-frames:v", "1", image,
        "-map", "[clip]", "-frames:v", str(count), "-r", str(rate), *encoding, film], check=True)
    still = folder / f"{name}.webp"
    subprocess.run(["cwebp", "-quiet", "-q", "86", image, "-o", still], check=True)
    return still, film


def clip(name, take):
    print(name, flush=True)
    path = src / take.camera
    camera = f"{scale},setsar=1,fps={FPS}"
    count = round(take.duration * FPS)
    recording = ["-ss", str(take.start), "-i", path]
    if take.wide:
        main, lab = wide_view(take.wide, count)
    else:
        # The climb has a single camera and no pre-roll for the dissolve.
        main = recording
        lab = (f"{camera},trim=end_frame={count},format=yuv444p,"
               f"tpad=start={DISSOLVE_FRAMES}:start_mode=clone")
    # The inputs already run at the film rate. Resampling the padded climb
    # again would drop the last frame at the source's fractional end time.
    clock = f"settb=1/{FPS},setpts=N"
    graph = (
        f"[0:v]{lab},{clock}[real];"
        f"[1:v]scale=1440:810:out_color_matrix=bt709,format=yuv444p,setsar=1,{clock}[render];"
        f"[render][real]xfade=transition=custom:duration={DISSOLVE_FRAMES/FPS:.6f}:"
        f"offset={(REAL_START-DISSOLVE_FRAMES)/FPS:.6f}:expr='{blend}'[out]"
    )
    with tempfile.TemporaryDirectory(dir=dest) as tmp:
        folder = Path(tmp)
        sequence(name, folder)
        result = folder / f"{name}.mp4"
        # The clean side clip also supplies the gallery thumbnails.
        clean = folder / f"{name}-side.mp4"
        subprocess.run(ff + recording + ["-t", str(take.duration), "-vf",
                       camera, *encoding, clean], check=True)
        # Keep xfade's expression registers on one thread.
        subprocess.run(ff + ["-filter_complex_threads", "1", *main,
            "-framerate", str(FPS), "-i", folder / "%03d.png",
            "-filter_complex", graph, "-map", "[out]", *encoding, result], check=True)
        movies = [result, *preview(name, clean, folder)]
        if take.wide:
            movies.append(clean)
        for movie in movies:
            movie.replace(dest / movie.name)


def depth(name, take):
    # Align the external video to the nearest recorded depth capture by time.
    # These are sensor samples, not a reconstruction of network update times.
    with np.load(src / take.telemetry / "telemetry.npz") as d:
        seconds = d["depth_stamp"] - d["stamp"][0] - take.depth_zero
        # Timestamps use the side clip as their origin. The wide camera
        # covers the earlier approach. Keep one spare sample per end.
        start = -LEAD_FRAMES / FPS if take.wide else 0
        use = (seconds >= start - .04) & (seconds <= take.duration + .04)
        if not use.any() or seconds[use][0] > start + .02:
            raise ValueError(f"{name} is missing depth at the start of the approach")
        pixels = d["depth_frames"][use].reshape(-1,58,87)
        assert np.isfinite(pixels).all() and pixels.min() >= -.501 and pixels.max() <= .501
        time = (seconds[use]*1000).round().astype(int).tolist()
        assert np.all(np.diff(time) > 0)
    # One byte per sample. The browser applies the same palette as the vision section.
    (dest / f"{name}.bin").write_bytes(np.rint((pixels+.5)*255).astype("u1").tobytes())
    (dest / f"{name}.json").write_text(json.dumps(time)+"\n")


for name in skills:
    take = shots[name]
    if frames is not None:
        clip(name, take)
    depth(name, take)
