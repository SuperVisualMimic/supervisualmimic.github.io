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
    cut: int     # First frame to use from the side clip.
    # Crop width and horizontal endpoints in thousandths, top in 540p coordinates.
    crop: tuple[int, int, int, int]


class Shot(NamedTuple):
    # Paths relative to media/real and times in seconds.
    camera: str
    telemetry: str
    start: float
    duration: float
    depth_zero: float
    wide: Wide | None = None


shots = {
    "dash": Shot("dash_vault/sucess_2/side_view.mp4", "dash_vault/sucess_2/depth",
                 0, 1.85, 52.61,
                 Wide("dash_vault/sucess_2/third_view.mov", 1.596, 27, (704, 108, 288, 64))),
    "gap": Shot("gap_jump/run_mode/success_2/side.mp4",
                "gap_jump/run_mode/success_2/live_20261219_074516",
                .45, 2.70, 65.815,
                Wide("gap_jump/run_mode/success_2/third.MOV", 2.295, 45, (700, 100, 196, 88))),
    "step": Shot("box_step/run_mode/2.mp4", "box_step/run_mode/depth",
                 0, 112 / FPS, 55.159,
                 Wide("box_step/run_mode/2_side.MOV", 10.79, 19, (768, 44, 150, 76))),
    "climb": Shot("box_climb/3.mp4", "box_climb/3_depth", 0, 610 / FPS, 91.11),
}
