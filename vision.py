"""
vision.py - Hand tracking (MediaPipe Tasks API, zero OpenCV), lightweight Pillow
landmark overlay, and all 34 ASL sign-shape detection rules.

Consolidates tracker.py and detection.py while keeping 100% of detection thresholds
and user-facing feedback messages identical.
"""
import math
import os
import sys
import threading
import time
import urllib.request
import platform


import numpy as np
from PIL import ImageDraw

from config import HAND_MODEL_FILE, HAND_MODEL_URL

# 21-keypoint MediaPipe hand skeleton topology (removes mp.solutions.drawing_utils + cv2)
HAND_CONNECTIONS = (
    (0, 1), (1, 2), (2, 3), (3, 4),
    (0, 5), (5, 6), (6, 7), (7, 8),
    (5, 9), (9, 10), (10, 11), (11, 12),
    (9, 13), (13, 14), (14, 15), (15, 16),
    (13, 17), (17, 18), (18, 19), (19, 20),
    (0, 17),
)


def ensure_hand_model(model_path=HAND_MODEL_FILE):
    """Download the official MediaPipe float16 hand_landmarker.task bundle once if absent."""
    if os.path.exists(model_path) and os.path.getsize(model_path) > 100_000:
        return model_path
    os.makedirs(os.path.dirname(os.path.abspath(model_path)), exist_ok=True)
    tmp = model_path + ".part"
    req = urllib.request.Request(HAND_MODEL_URL, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = resp.read()
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, model_path)
    return model_path


def draw_hand_landmarks(pil_img, landmarks):
    """Draw hand skeleton and joints directly onto a PIL.Image (zero OpenCV)."""
    if not landmarks:
        return
    pts = landmarks.landmark if hasattr(landmarks, "landmark") else landmarks
    w, h = pil_img.size
    coords = [(int(p.x * w), int(p.y * h)) for p in pts]
    draw = ImageDraw.Draw(pil_img)
    for a, b in HAND_CONNECTIONS:
        draw.line((coords[a], coords[b]), fill=(255, 140, 0), width=2)
    r = 2
    for x, y in coords:
        draw.ellipse((x - r, y - r, x + r, y + r), fill=(120, 255, 0))

def _cpu_lacks_aes_on_arm64():
    """Return True on Linux aarch64 CPUs (e.g. Raspberry Pi 4 / Cortex-A72) without hw AES."""
    machine = platform.machine().lower()
    if machine not in ("aarch64", "arm64") or not sys.platform.startswith("linux"):
        return False
    if os.environ.get("MEDIAPIPE_SKIP_AES_CHECK") == "1":
        return False
    try:
        with open("/proc/cpuinfo", "r", encoding="utf-8", errors="ignore") as f:
            for line in f:
                if line.lower().startswith("features"):
                    flags = line.split(":", 1)[1].split()
                    return "aes" not in flags
    except OSError:
        pass
    return False

class HandTracker:
    """Runs MediaPipe HandLandmarker in a dedicated daemon thread at a capped FPS.

    Uses MediaPipe Tasks API (Python 3.9-3.14 / mediapipe 1.x) by default, with an
    automatic fallback to legacy mp.solutions.hands if an older package is installed.
    """

    def __init__(self, camera, width=240, max_fps=12,
                 min_detection_confidence=0.65, min_tracking_confidence=0.5,
                 model_complexity=0, model_path=HAND_MODEL_FILE):
        self.cam = camera
        self.width = max(96, int(width))
        self.min_dt = 1.0 / max(1, int(max_fps))
        self.min_det = min_detection_confidence
        self.min_trk = min_tracking_confidence
        self.model_complexity = model_complexity
        self.model_path = model_path

        self._lock = threading.Lock()
        self._seq = 0
        self._landmarks = None
        self._run = False
        self._thread = None
        self._mode = None        # "tasks" or "legacy"
        self._detector = None
        self._mp = None
        self._last_ts_ms = 0

        self._init_mediapipe()

    def _init_mediapipe(self):
        if _cpu_lacks_aes_on_arm64():
            raise RuntimeError(
                "This CPU (aarch64 without hardware AES, e.g. Raspberry Pi 4) cannot run "
                "Google's prebuilt MediaPipe 1.x wheel (it aborts with SIGILL: aes required).\n\n"
                "Fix options:\n"
                "  1. Uninstall the AES wheel and install a baseline ARMv8.0 / non-AES build "
                "of MediaPipe (set MEDIAPIPE_SKIP_AES_CHECK=1 if using a custom build).\n"
                "  2. Use a Python 3.12 env with an older mediapipe (0.10.x) wheel.\n"
                "  3. Run on Raspberry Pi 5 (Cortex-A76 supports hardware AES)."
            )

        try:
            import mediapipe as mp
        except ImportError as exc:
            raise ImportError(
                "MediaPipe is required for hand tracking. Install it with: pip install mediapipe"
            ) from exc

        self._mp = mp

        # Preferred path: MediaPipe Tasks API (Python 3.9-3.14)
        if hasattr(mp, "tasks"):
            from mediapipe.tasks import python as mp_python
            from mediapipe.tasks.python import vision as mp_vision

            model_file = ensure_hand_model(self.model_path)
            options = mp_vision.HandLandmarkerOptions(
                base_options=mp_python.BaseOptions(model_asset_path=model_file),
                running_mode=mp_vision.RunningMode.VIDEO,
                num_hands=1,
                min_hand_detection_confidence=self.min_det,
                min_hand_presence_confidence=self.min_trk,
                min_tracking_confidence=self.min_trk,
            )
            self._detector = mp_vision.HandLandmarker.create_from_options(options)
            self._mode = "tasks"
            return

        # Fallback for older mediapipe (<0.10.30) environments
        if hasattr(mp, "solutions") and hasattr(mp.solutions, "hands"):
            self._detector = mp.solutions.hands.Hands(
                static_image_mode=False,
                max_num_hands=1,
                model_complexity=self.model_complexity,
                min_detection_confidence=self.min_det,
                min_tracking_confidence=self.min_trk,
            )
            self._mode = "legacy"
            return

        raise RuntimeError("Unsupported MediaPipe installation: neither tasks nor solutions found.")

    def start(self):
        if self._thread is None:
            self._run = True
            self._thread = threading.Thread(
                target=self._loop, name="hand-tracker", daemon=True
            )
            self._thread.start()
        return self

    def stop(self):
        self._run = False
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None
        if self._detector is not None:
            try:
                self._detector.close()
            except Exception:
                pass
            self._detector = None

    def latest(self):
        with self._lock:
            return self._seq, self._landmarks

    def _downsample_rgb(self, rgb):
        """Fast integer-stride downsampling (zero OpenCV, ~0.1 ms on Pi 4)."""
        w = rgb.shape[1]
        if w <= self.width:
            return rgb
        step = max(2, w // self.width)
        return np.ascontiguousarray(rgb[::step, ::step])

    def _loop(self):
        cam_seq = 0
        while self._run:
            t0 = time.perf_counter()
            cam_seq, frame = self.cam.wait_frame(cam_seq, timeout=0.3)
            if not self._run:
                break
            if frame is None:
                continue
            try:
                small = self._downsample_rgb(frame)
                if self._mode == "tasks":
                    mp_img = self._mp.Image(
                        image_format=self._mp.ImageFormat.SRGB, data=small
                    )
                    ts_ms = max(self._last_ts_ms + 1, int(time.monotonic() * 1000))
                    self._last_ts_ms = ts_ms
                    res = self._detector.detect_for_video(mp_img, ts_ms)
                    lm = res.hand_landmarks[0] if res.hand_landmarks else None
                else:
                    small.flags.writeable = False
                    res = self._detector.process(small)
                    lm = (
                        res.multi_hand_landmarks[0].landmark
                        if res.multi_hand_landmarks else None
                    )
            except Exception as exc:
                if self._run:
                    print("[HandTracker] error:", exc, file=sys.stderr)
                time.sleep(0.1)
                continue

            with self._lock:
                self._seq += 1
                self._landmarks = lm

            rest = self.min_dt - (time.perf_counter() - t0)
            if rest > 0.002:
                time.sleep(rest)


# ====================== HAND-SHAPE DETECTION (34 SIGNS) ======================
TUNE = {
    "EXT_RATIO": 1.20,
    "CURL_RATIO": 0.85,
    "THUMB_OUT": 0.85,
    "TOUCH": 0.32,
}

FINGER_NAMES = ("index", "middle", "ring", "pinky")
MOTION_SIGNS = ("J", "Z")


def distance(p1, p2):
    return math.sqrt((p1.x - p2.x) ** 2 + (p1.y - p2.y) ** 2 + (p1.z - p2.z) ** 2)


class _Hand:
    FINGERS = {
        "index": (5, 6, 7, 8),
        "middle": (9, 10, 11, 12),
        "ring": (13, 14, 15, 16),
        "pinky": (17, 18, 19, 20),
    }

    def __init__(self, lm):
        self.lm = lm
        self.S = max(self._raw(0, 9), 1e-6)

        self.state = {}
        for name, (_mcp, pip, _dip, tip) in self.FINGERS.items():
            ratio = self._raw(tip, 0) / max(self._raw(pip, 0), 1e-6)
            if ratio > TUNE["EXT_RATIO"]:
                self.state[name] = "ext"
            elif ratio < TUNE["CURL_RATIO"]:
                self.state[name] = "curl"
            else:
                self.state[name] = "bent"

        self.thumb_out = self.n(4, 5) > TUNE["THUMB_OUT"]
        seg = self._raw(2, 3) + self._raw(3, 4)
        self.thumb_straight = self._raw(2, 4) / max(seg, 1e-6) > 0.8

        self.t = self.lat(4)
        ux, uy = lm[9].x - lm[0].x, lm[9].y - lm[0].y
        self.thumb_h = ((lm[4].x - lm[0].x) * ux + (lm[4].y - lm[0].y) * uy) / (self.S ** 2)

    def _raw(self, a, b):
        return math.hypot(self.lm[a].x - self.lm[b].x, self.lm[a].y - self.lm[b].y)

    def n(self, a, b):
        return self._raw(a, b) / self.S

    def lat(self, i):
        lm = self.lm
        vx, vy = lm[17].x - lm[5].x, lm[17].y - lm[5].y
        return ((lm[i].x - lm[5].x) * vx + (lm[i].y - lm[5].y) * vy) / max(vx * vx + vy * vy, 1e-9)

    def ext(self, f):
        return self.state[f] == "ext"

    def only(self, *up):
        return all(self.ext(f) == (f in up) for f in FINGER_NAMES)

    def none_ext(self):
        return not any(self.ext(f) for f in FINGER_NAMES)

    def count(self, kind):
        return sum(1 for f in FINGER_NAMES if self.state[f] == kind)

    def sideways(self, tip, mcp=5):
        dx = self.lm[tip].x - self.lm[mcp].x
        dy = self.lm[tip].y - self.lm[mcp].y
        return abs(dx) > abs(dy)

    def pointing_down(self, tip, mcp=5):
        dx = self.lm[tip].x - self.lm[mcp].x
        dy = self.lm[tip].y - self.lm[mcp].y
        return dy > 0 and dy > abs(dx)


def _motion(h, history, finger_tip, min_path, min_h=0.0, min_v=0.0, window=1.5):
    if not history:
        return False
    now = history[-1][0]
    col = 1 if finger_tip == "index" else 3
    pts = [(e[col], e[col + 1]) for e in history if now - e[0] <= window]
    if len(pts) < 5:
        return False
    path = sum(
        math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1])
        for i in range(1, len(pts))
    ) / h.S
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return (
        path >= min_path
        and (max(xs) - min(xs)) / h.S >= min_h
        and (max(ys) - min(ys)) / h.S >= min_v
    )


def _ok(cond, letter, hint, conf=0.85):
    if cond:
        return True, conf, f"Good {letter}!"
    return False, 0.3, hint


def _rule_a(h, hist):
    return _ok(h.none_ext() and h.t < 0.30, "A", "Make a fist, thumb resting on the side")

def _rule_b(h, hist):
    together = max(h.n(8, 12), h.n(12, 16), h.n(16, 20)) < 0.45
    return _ok(h.count("ext") == 4 and not h.thumb_out and together, "B",
               "Flat hand, fingers together and up, thumb across palm")

def _rule_c(h, hist):
    cond = h.count("curl") == 0 and h.count("bent") >= 2 and 0.45 < h.n(4, 8) < 1.3
    return _ok(cond, "C", "Curve your hand like holding a cup", 0.75)

def _rule_d(h, hist):
    return _ok(h.only("index") and not h.thumb_out, "D",
               "Index finger up, other fingers and thumb form a circle")

def _rule_e(h, hist):
    avg = (h.n(4, 8) + h.n(4, 12) + h.n(4, 16)) / 3
    return _ok(h.none_ext() and not h.thumb_out and avg < 0.5 and h.t >= 0.1, "E",
               "Curl all fingertips down to touch the thumb")

def _rule_f(h, hist):
    return _ok(h.n(4, 8) < TUNE["TOUCH"] and h.ext("middle") and h.ext("ring") and h.ext("pinky"),
               "F", "Index + thumb make a circle, other three fingers up")

def _rule_g(h, hist):
    cond = h.only("index") and h.sideways(8) and h.thumb_straight and h.n(4, 5) > 0.4
    return _ok(cond, "G", "Index finger and thumb pointing sideways, other fingers closed")

def _rule_h(h, hist):
    cond = h.only("index", "middle") and h.sideways(8) and h.n(8, 12) < 0.34
    return _ok(cond, "H", "Index and middle finger together, pointing sideways")

def _rule_i(h, hist):
    return _ok(h.only("pinky"), "I", "Only pinky finger up")

def _rule_j(h, hist):
    if not h.only("pinky"):
        return False, 0.3, "Raise only your pinky, then draw a J in the air"
    if _motion(h, hist, "pinky", min_path=0.9, min_v=0.4):
        return True, 0.8, "Good J!"
    return False, 0.5, "Pinky up - now draw a J in the air"

def _rule_k(h, hist):
    cond = h.only("index", "middle") and h.n(8, 12) > 0.30 and h.n(4, 10) < 0.6 and not h.pointing_down(8)
    return _ok(cond, "K", "Index + middle in a V, thumb touching the middle finger")

def _rule_l(h, hist):
    return _ok(h.only("index") and h.thumb_out, "L", "Index up + thumb out (L shape)", 0.9)

def _rule_m(h, hist):
    return _ok(h.none_ext() and 0.52 <= h.t < 1.15 and h.thumb_h < 1.2, "M",
               "Fold three fingers over your thumb")

def _rule_n(h, hist):
    return _ok(h.none_ext() and 0.30 <= h.t < 0.52 and h.thumb_h < 1.2, "N",
               "Fold two fingers over your thumb")

def _rule_o(h, hist):
    cond = h.none_ext() and h.n(4, 8) < 0.4 and h.n(4, 12) < 0.55 and h.count("curl") < 4
    return _ok(cond, "O", "Make a round O with all fingers and thumb")

def _rule_p(h, hist):
    cond = h.only("index", "middle") and h.n(8, 12) > 0.30 and h.n(4, 10) < 0.6 and h.pointing_down(8)
    return _ok(cond, "P", "Like K, but point your fingers downward")

def _rule_q(h, hist):
    cond = h.only("index") and h.pointing_down(8) and h.thumb_straight and h.n(4, 5) > 0.4
    return _ok(cond, "Q", "Like G, but point downward")

def _rule_r(h, hist):
    crossed = h.n(8, 12) < 0.15 or h.lat(12) < h.lat(8)
    return _ok(h.only("index", "middle") and crossed, "R",
               "Cross your middle finger over your index finger")

def _rule_s(h, hist):
    cond = h.none_ext() and 0.1 <= h.t <= 0.9 and h.n(4, 10) < 0.5 and h.thumb_h >= 1.0
    return _ok(cond, "S", "Make a fist with the thumb wrapped over the fingers")

def _rule_t(h, hist):
    return _ok(h.none_ext() and 0.10 <= h.t < 0.30 and h.thumb_h < 1.2, "T",
               "Fist with thumb poking between index and middle finger")

def _rule_u(h, hist):
    return _ok(h.only("index", "middle") and h.n(8, 12) < 0.34 and not h.thumb_out, "U",
               "Index + middle finger together pointing up")

def _rule_v(h, hist):
    return _ok(h.only("index", "middle") and h.n(8, 12) >= 0.40 and not h.thumb_out, "V",
               "Index and middle finger in a clear V", 0.9)

def _rule_w(h, hist):
    return _ok(h.only("index", "middle", "ring"), "W", "Index, middle and ring fingers up")

def _rule_x(h, hist):
    cond = (h.state["index"] == "bent" and not h.ext("middle") and not h.ext("ring")
            and not h.ext("pinky") and not h.thumb_out)
    return _ok(cond, "X", "Index finger bent into a hook, other fingers closed")

def _rule_y(h, hist):
    return _ok(h.only("pinky") and h.thumb_out, "Y", "Thumb and pinky out (phone shape)", 0.9)

def _rule_z(h, hist):
    if not h.only("index"):
        return False, 0.3, "Point your index finger, then draw a Z in the air"
    if _motion(h, hist, "index", min_path=1.3, min_h=0.4, min_v=0.25):
        return True, 0.8, "Good Z!"
    return False, 0.5, "Index out - now draw a Z in the air"

def _thumb_vertical(h):
    lm, S = h.lm, h.S
    tip = lm[4].y
    others = [lm[i].y for i in (8, 12, 16, 20)]
    knuckles = sum(lm[i].y for i in (5, 9, 13, 17)) / 4
    if tip <= min(others) - 0.25 * S and tip <= knuckles - 0.45 * S:
        return "up"
    if tip >= max(others) + 0.25 * S and tip >= knuckles + 0.45 * S:
        return "down"
    return None

def _gaps(h):
    return [h.n(8, 12), h.n(12, 16), h.n(16, 20)]

def _finger_hint(h, up):
    for f in FINGER_NAMES:
        if f in up and not h.ext(f):
            return f"Straighten your {f} finger"
        if f not in up and h.ext(f):
            return f"Fold your {f} finger down"
    return None

def _rule_ily(h, hist):
    msg = _finger_hint(h, ("index", "pinky"))
    if msg:
        return False, 0.3, msg
    if not h.thumb_out:
        return False, 0.5, "Stick your thumb out to the side too"
    return True, 0.9, "Good I LOVE YOU!"

def _rule_thumbs(direction):
    name = "THUMBS " + direction.upper()
    def rule(h, hist):
        if not (h.none_ext() and h.count("curl") >= 3):
            return False, 0.3, "Curl all four fingers into a fist"
        if not h.thumb_straight:
            return False, 0.4, "Straighten your thumb"
        d = _thumb_vertical(h)
        if d == direction:
            return True, 0.9, f"Good {name}!"
        if d:
            return False, 0.5, f"Your thumb points {d} - turn it {direction}"
        return False, 0.5, f"Point your thumb straight {direction}"
    return rule

def _rule_three(h, hist):
    msg = _finger_hint(h, ("index", "middle"))
    if msg:
        return False, 0.3, msg
    if not h.thumb_out:
        return False, 0.5, "Stick your thumb out too (without it that is U or V)"
    return True, 0.9, "Good THREE!"

def _rule_four(h, hist):
    if h.count("ext") != 4:
        return False, 0.3, "Hold up four straight fingers, thumb tucked"
    g = _gaps(h)
    if h.thumb_out:
        return False, 0.5, "Fold your thumb across the palm (thumb out is FIVE)"
    if not (min(g) >= 0.26 and sum(g) / 3 >= 0.45):
        return False, 0.5, "Spread your four fingers apart (together would be B)"
    return True, 0.9, "Good FOUR!"

def _rule_five(h, hist):
    if h.count("ext") != 4:
        return False, 0.3, "Open your hand, all five fingers straight"
    g = _gaps(h)
    if not h.thumb_out:
        return False, 0.5, "Stretch your thumb out too (thumb folded is FOUR)"
    if not (min(g) >= 0.26 and sum(g) / 3 >= 0.45):
        return False, 0.5, "Spread your fingers wide apart"
    return True, 0.9, "Good FIVE!"

def _rule_seven(h, hist):
    cond = (h.ext("index") and h.ext("middle") and h.ext("pinky") and not h.ext("ring")
            and h.n(4, 16) < TUNE["TOUCH"])
    return (True, 0.9, "Good SEVEN!") if cond else (
        False, 0.3, "Index, middle and pinky up; touch your thumb to the ring finger"
    )

def _rule_eight(h, hist):
    cond = (h.ext("index") and h.ext("ring") and h.ext("pinky") and not h.ext("middle")
            and h.n(4, 12) < TUNE["TOUCH"])
    return (True, 0.9, "Good EIGHT!") if cond else (
        False, 0.3, "Index, ring and pinky up; touch your thumb to the middle finger"
    )


RULES = {
    "A": _rule_a, "B": _rule_b, "C": _rule_c, "D": _rule_d, "E": _rule_e,
    "F": _rule_f, "G": _rule_g, "H": _rule_h, "I": _rule_i, "J": _rule_j,
    "K": _rule_k, "L": _rule_l, "M": _rule_m, "N": _rule_n, "O": _rule_o,
    "P": _rule_p, "Q": _rule_q, "R": _rule_r, "S": _rule_s, "T": _rule_t,
    "U": _rule_u, "V": _rule_v, "W": _rule_w, "X": _rule_x, "Y": _rule_y,
    "Z": _rule_z,
    "I LOVE YOU": _rule_ily,
    "THUMBS UP": _rule_thumbs("up"), "THUMBS DOWN": _rule_thumbs("down"),
    "THREE": _rule_three, "FOUR": _rule_four, "FIVE": _rule_five,
    "SEVEN": _rule_seven, "EIGHT": _rule_eight,
}


def check_hand_shape(landmarks, target, history=None):
    if landmarks is None:
        return False, 0.0, "No hand detected"
    rule = RULES.get(target)
    if rule is None:
        return False, 0.2, "Adjust your hand shape"
    pts = landmarks.landmark if hasattr(landmarks, "landmark") else landmarks
    return rule(_Hand(pts), history)
