"""Shared timing for the hardware films at 60 fps."""
from typing import NamedTuple

FPS = 60
SETUP_FRAMES = 106
DOLLY_FRAMES = 39
MOVE_FRAMES = 48  # Hold the fitted perspective for the end of the dissolve.
DISSOLVE_FRAMES = 15
REAL_START = SETUP_FRAMES + MOVE_FRAMES  # First pure lab frame, also in hardware.js.
LEAD_FRAMES = 80  # Running shots start before the side camera's time zero.


class Wide(NamedTuple):
    camera: str
    zero: float  # Time in the wide recording corresponding to the side clip start.
    # The initial crop matches the fitted Blender camera. Ease out to
    # show the full obstacle and landing, staying on this camera throughout.
    crop: tuple[float, float, float]  # left, top, width as fractions of the frame
    final_width: float
    pullback_frames: int


class Shot(NamedTuple):
    # Paths relative to media/real and times in seconds.
    camera: str
    telemetry: str
    start: float
    duration: float
    depth_zero: float
    wide: Wide | None = None


# Keep the follow-through after the gap and step landings. The shorter
# side recordings set the shared end time for the two camera angles.
shots = {
    "dash": Shot("dash_vault/sucess_2/side_view.mp4", "dash_vault/sucess_2/depth",
                 0, 73 / FPS, 52.61,
                 Wide("dash_vault/sucess_2/third_view.mov", 1.596, (.108, 64/540, .704), .95, 110)),
    "gap": Shot("gap_jump/run_mode/success_2/side.mp4",
                "gap_jump/run_mode/success_2/live_20261219_074516",
                .45, 162 / FPS, 65.815,
                Wide("gap_jump/run_mode/success_2/third.MOV", 2.295, (.100, 88/540, .700), .90, 173)),
    "step": Shot("box_step/run_mode/2.mp4", "box_step/run_mode/depth",
                 0, 112 / FPS, 55.159,
                 Wide("box_step/run_mode/2_side.MOV", 10.79, (.044, 76/540, .768), .986, 118)),
    "climb": Shot("box_climb/3.mp4", "box_climb/3_depth", 0, 610 / FPS, 91.11),
}
