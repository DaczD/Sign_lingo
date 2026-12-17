"""
tracker.py - Runs MediaPipe hand tracking in its own thread.
 
Why: hands.process() is the slowest step. If it runs in the Tk thread, the camera picture can
only be refreshed as fast as the tracking finishes. In its own thread the picture keeps
flowing at the camera's speed and the landmarks are simply updated as fast as the CPU allows.
 
    tracker = HandTracker(hands, camera, width=320, max_fps=30).start()
    seq, landmarks = tracker.latest()     # landmarks is None when no hand is visible
    tracker.stop()
"""
import threading
import time
 
import cv2  # type: ignore[reportMissingImports]
 
 
class HandTracker:
    def __init__(self, hands, camera, width=320, max_fps=30, idle_fps=5):
        self.hands = hands
        self.cam = camera
        self.width = width
        self.min_dt = 1.0 / max(1, max_fps)
        self.idle_dt = 1.0 / max(1, idle_fps)
        self._lock = threading.Lock()
        self._seq = 0
        self._landmarks = None
        self._run = False
        self._thread = None
 
    def start(self):
        self._run = True
        self._thread = threading.Thread(target=self._loop, name="hand-tracker", daemon=True)
        self._thread.start()
        return self
 
    def stop(self):
        self._run = False
        if self._thread is not None:
            self._thread.join(timeout=1.5)
            self._thread = None
 
    def latest(self):
        """(result number, landmarks or None). The number grows with every new result."""
        with self._lock:
            return self._seq, self._landmarks
 
    def _loop(self):
        cam_seq = 0
        last_hand = time.perf_counter()
        while self._run:
            t0 = time.perf_counter()
            cam_seq, frame = self.cam.wait_frame(cam_seq, timeout=0.3)
            if frame is None:
                continue
            try:
                h, w = frame.shape[:2]
                if w > self.width:                      # MediaPipe resizes to ~224 px itself
                    frame = cv2.resize(frame, (self.width, max(1, int(h * self.width / w))),
                                       interpolation=cv2.INTER_AREA)
                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                rgb.flags.writeable = False             # lets MediaPipe skip a copy
                res = self.hands.process(rgb)
                lm = res.multi_hand_landmarks[0] if res.multi_hand_landmarks else None
            except Exception as exc:                    # never let the thread die
                print("hand tracking error:", exc)
                time.sleep(0.1)
                continue
            with self._lock:
                self._seq += 1
                self._landmarks = lm
            if lm is not None:
                last_hand = t0
            target = self.idle_dt if t0 - last_hand > 2.0 else self.min_dt    # slow down with no hand
            rest = max(0.02, target - (time.perf_counter() - t0))             # always leave a gap
            if rest > 0:                                # saves CPU (important on a Pi)
                time.sleep(rest)
 