"""
lite.py - "Lite" mode for weak computers such as the Raspberry Pi.
 
LITE_MODE in config.py:  "auto" (lite only on a Raspberry Pi) | True | False
Lite mode = lighter hand model, smaller camera picture, hand tracking capped at 15 fps (own thread),
slower screen refresh. Edit the two dictionaries below to tune speed vs. smoothness.
"""
import os
 
from config import LITE_MODE
 
 
def is_raspberry_pi():
    try:
        with open("/proc/device-tree/model", "rb") as f:
            return b"Raspberry Pi" in f.read()
    except OSError:
        return False
 
 
# infer_width : hand tracking runs on a copy this many pixels wide (MediaPipe resizes to ~224 px anyway)
# infer_fps   : upper limit for hand tracking (it runs in its own thread, separate from the picture)
# loop_ms     : minimum pause between screen refreshes;  display : max size of the video on screen
FULL = {"model_complexity": 1, "infer_width": 320, "infer_fps": 30, "loop_ms": 10, "avatar_ms": 110,
        "display": (460, 340), "camera_fps": 30, "display_fps": 30, "idle_fps": 10, "limit_display": False, "draw_landmarks": True}
LITE = {"model_complexity": 0, "infer_width": 256, "infer_fps": 10, "loop_ms": 20, "avatar_ms": 220,
        "display": (360, 270), "camera_fps": 15, "display_fps": 15, "idle_fps": 4, "limit_display": True, "draw_landmarks": True}
 
 
def use_lite():
    return is_raspberry_pi() if LITE_MODE == "auto" else bool(LITE_MODE)
 
 
def get_profile():
    return dict(LITE if use_lite() else FULL)
 