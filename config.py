"""
config.py - Settings, theme colours, file paths, and Raspberry Pi adaptive profile.
Absorbs lite.py so all tuning lives in one place.
"""
import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# ====================== COLOURS ======================
BG = "#171522"
CARD = "#252137"
PINK = "#F2A6CA"
PURPLE = "#C5A3FF"
WHITE = "#F8F4FF"
MUTED = "#C8C1D8"
TEAL = "#39C5BB"

# ====================== ASSETS & MODEL ======================
ASL_CHART_URL = (
    "https://images.squarespace-cdn.com/content/v1/"
    "5a80e159dc2b4aba126c2702/1567271828881-"
    "5TPGBD9QZUUB3HVCONLV/sign-language-alphabet.png"
)
ASL_CHART_FILE = os.path.join(BASE_DIR, "asl_alphabet_chart.png")
SIGN_PHOTO_DIR = os.path.join(BASE_DIR, "sign_photos")
SIGN_PHOTO_SIZE = 210

# MediaPipe Tasks Hand Landmarker model (auto-downloaded once on first run)
HAND_MODEL_FILE = os.path.join(BASE_DIR, "hand_landmarker.task")
HAND_MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/"
    "hand_landmarker/hand_landmarker/float16/latest/hand_landmarker.task"
)

# ====================== MIKU-SENSEI (AI TEACHER + VOICE) ======================
TEACHER_NAME = "Miku-sensei"
TEACHER_MODEL = "claude-sonnet-5-5"
EDGE_VOICE = "en-CA-ClaraNeural"
EDGE_PITCH = "+0Hz"
EDGE_RATE = "+0%"
OFFLINE_PITCH_FACTOR = 0.93
ASK_PLACEHOLDER = "Ask Miku-sensei anything... (e.g. how do I sign K?)"
CLIP_DIR = os.path.join(BASE_DIR, "voice_clips")

FISH_VOICE_ID = "6717a74323274cb296ea9a0da654c977"
FISH_MODEL = "s2-pro"
FISH_API_URL = "https://api.fish.audio/v1/tts"
CACHE_DIR = os.path.join(BASE_DIR, "voice_cache")
CACHE_MAX_FILES = 400

MEMORY_FILE = os.path.join(BASE_DIR, "miku_memory.json")

# ====================== CAMERA / PERFORMANCE ======================
CAMERA_BACKEND = "auto"   # "auto" (Picamera2 -> USB fallback) | "picamera2" | "opencv"
CAMERA_INDEX = 0
CAMERA_SIZE = (640, 480)
CAMERA_FPS = 30
CAMERA_SWAP_RB = False    # Set True if red/blue look swapped on your specific sensor
LITE_MODE = "auto"        # "auto" = Pi-tuned profile on Raspberry Pi | True | False
SCREEN_MODE = "auto"      # "auto" | "compact" | "normal"


def is_raspberry_pi():
    """Return True when running on Raspberry Pi hardware."""
    try:
        with open("/proc/device-tree/model", "rb") as f:
            return b"raspberry pi" in f.read().lower()
    except OSError:
        return False


def get_profile():
    """Return hardware-appropriate capture, inference, and UI pacing settings."""
    lite = is_raspberry_pi() if LITE_MODE == "auto" else bool(LITE_MODE)
    if lite:
        return {
            "lite": True,
            "capture_size": (480, 360),   # Hardware-scaled by Pi ISP; avoids CPU resize
            "capture_fps": 18,            # Caps ISP & memory bandwidth on Pi 4
            "display": (480, 360),
            "infer_width": 240,           # Exact 2x stride from 480x360 -> 0.1 ms slice
            "infer_fps": 10,              # Leaves 2+ Cortex-A72 cores free for UI/OS
            "loop_ms": 55,                # ~18 FPS UI ceiling (matches capture_fps)
            "idle_ms": 25,                # Avoids 5 ms busy-spin when waiting for frames
            "avatar_ms": 220,
            "draw_landmarks": True,
            "model_complexity": 0,        # Used only if legacy mp.solutions fallback runs
        }
    return {
        "lite": False,
        "capture_size": CAMERA_SIZE,
        "capture_fps": CAMERA_FPS,
        "display": (640, 480),
        "infer_width": 320,
        "infer_fps": 20,
        "loop_ms": 33,
        "idle_ms": 15,
        "avatar_ms": 160,
        "draw_landmarks": True,
        "model_complexity": 0,
    }
