"""
camera.py - Picamera2-first camera capture returning contiguous RGB uint8 frames.

On Raspberry Pi 4 (Ubuntu 26.10):
  Uses native Picamera2 (libcamera Python bindings) with:
    * Hardware horizontal flip (libcamera.Transform(hflip=1)) -> zero CPU flip
    * Hardware ISP scaling & FrameDurationLimits -> zero CPU resize, bounded bandwidth
    * BGR888 stream format -> R-G-B memory order directly usable by Pillow & MediaPipe
    * queue=False + buffer_count=2 + explicit req.release() -> zero stale frames or leaks
  Note: On Pi 4, the ISP lores stream only supports YUV420, so we configure `main`
  directly at the compact display size (e.g. 480x360) and stride-slice for inference.

USB webcams / non-Pi systems skip Picamera2 automatically and fall back to OpenCV (V4L2/DSHOW).
Test standalone:  python3 camera.py
"""
import atexit
import sys
import threading
import time

import numpy as np

from config import (
    CAMERA_BACKEND, CAMERA_FPS, CAMERA_INDEX, CAMERA_SIZE, CAMERA_SWAP_RB, is_raspberry_pi,
)


class CameraError(Exception):
    pass


class Camera:
    def __init__(self, index=CAMERA_INDEX, size=CAMERA_SIZE, fps=CAMERA_FPS,
                 backend=CAMERA_BACKEND, swap_rb=CAMERA_SWAP_RB):
        self.index = index
        self.size = tuple(size)
        self.fps = max(1, int(fps))
        self.backend = backend
        self.swap_rb = swap_rb
        self.mirror = True
        self.name = "none"
        self.log = []

        self._picam = None
        self._cv = None
        self._cv2_mod = None
        self._thread = None
        self._stop = False
        self._cond = threading.Condition()
        self._latest = None
        self._seq = 0

    # ---------------- opening ----------------
    def open(self):
        use_picam = (
            self.backend == "picamera2"
            or (self.backend == "auto" and is_raspberry_pi())
        )
        if use_picam:
            try:
                if self._open_picamera2():
                    return self
            except Exception as exc:
                self.log.append(f"picamera2: {exc}")

        if self.backend in ("auto", "opencv"):
            try:
                if self._open_opencv():
                    return self
            except Exception as exc:
                self.log.append(f"opencv: {exc}")

        raise CameraError(self.help_text())

    def _open_picamera2(self):
        try:
            from picamera2 import Picamera2
            from libcamera import Transform
        except ImportError as exc:
            self.log.append(f"picamera2 not installed ({exc})")
            return False

        cameras = Picamera2.global_camera_info()
        if not cameras:
            self.log.append("picamera2: no CSI camera detected")
            return False

        cam_idx = min(self.index, len(cameras) - 1)
        picam = Picamera2(camera_num=cam_idx)
        try:
            frame_us = int(1_000_000 / self.fps)
            transform = Transform(hflip=1) if self.mirror else Transform()
            # In Picamera2, "BGR888" stores pixels in [R, G, B] byte order in memory.
            cfg = picam.create_video_configuration(
                main={"size": self.size, "format": "BGR888"},
                transform=transform,
                buffer_count=2,
                queue=False,
                controls={"FrameDurationLimits": (frame_us, frame_us)},
            )
            picam.configure(cfg)
            picam.start()

            # Verify one real frame arrives before declaring success
            req = picam.capture_request(flush=True)
            try:
                arr = req.make_array("main")
                if arr is None or arr.ndim != 3 or arr.shape[2] < 3:
                    raise RuntimeError("unexpected frame shape from Picamera2")
            finally:
                req.release()

            self._picam = picam
            model = cameras[cam_idx].get("Model", "Pi Camera")
            self.name = f"Picamera2 ({model} {self.size[0]}x{self.size[1]}@{self.fps}fps)"
            return True
        except Exception:
            atexit.unregister(picam.close)
            try:
                picam.stop()
            except Exception:
                pass
            try:
                picam.close()
            except Exception:
                pass
            raise

    def _open_opencv(self):
        try:
            import cv2  # Optional fallback for USB webcams / desktop dev
        except ImportError:
            self.log.append("opencv fallback unavailable (opencv-python not installed)")
            return False

        self._cv2_mod = cv2
        linux = sys.platform.startswith("linux")
        windows = sys.platform.startswith("win")
        tries = [self.index] + [i for i in range(6) if i != self.index]

        for i in tries:
            if linux:
                cap = cv2.VideoCapture(i, cv2.CAP_V4L2)
            elif windows:
                cap = cv2.VideoCapture(i, cv2.CAP_DSHOW)
            else:
                cap = cv2.VideoCapture(i)
            if not cap.isOpened():
                cap.release()
                continue
            if linux or windows:
                cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.size[0])
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.size[1])
            cap.set(cv2.CAP_PROP_FPS, self.fps)
            cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)

            good = False
            for _ in range(6):
                ok, frame = cap.read()
                if ok and frame is not None and frame.ndim == 3:
                    good = True
                    break
                time.sleep(0.08)
            if good:
                self._cv = cap
                self.name = f"USB/OpenCV camera #{i}"
                return True
            cap.release()
            self.log.append(f"opencv: camera #{i} opened but returned no frames")

        self.log.append("opencv: no working camera index (0-5)")
        return False

    # ---------------- background capture ----------------
    def start(self):
        if self._thread is None and (self._picam is not None or self._cv is not None):
            self._stop = False
            self._thread = threading.Thread(
                target=self._reader, name="camera-reader", daemon=True
            )
            self._thread.start()
        return self

    def _grab_rgb(self):
        if self._picam is not None:
            req = self._picam.capture_request()
            try:
                frame = req.make_array("main")
            finally:
                req.release()
            if frame is None or frame.size == 0:
                return None
            if frame.shape[2] == 4:
                frame = frame[:, :, :3]
            if self.swap_rb:
                frame = frame[:, :, ::-1]
            return np.ascontiguousarray(frame)

        if self._cv is not None:
            ok, frame = self._cv.read()
            if not ok or frame is None or frame.size == 0:
                return None
            # Single NumPy slice handles horizontal mirror + BGR->RGB without extra cv2 calls
            if self.mirror:
                frame = frame[:, ::-1, ::-1] if not self.swap_rb else frame[:, ::-1, :]
            elif not self.swap_rb:
                frame = frame[:, :, ::-1]
            return np.ascontiguousarray(frame)

        return None

    def _reader(self):
        fails = 0
        min_dt = 1.0 / self.fps
        while not self._stop:
            t0 = time.perf_counter()
            try:
                frame = self._grab_rgb()
            except Exception as exc:
                if not self._stop:
                    print("[Camera] capture error:", exc, file=sys.stderr)
                frame = None

            if frame is None:
                fails += 1
                if fails > 150:
                    break
                time.sleep(0.02)
                continue

            fails = 0
            with self._cond:
                self._latest = frame
                self._seq += 1
                self._cond.notify_all()

            # Pace software fallback; Picamera2 is already paced by FrameDurationLimits
            if self._picam is None:
                rest = min_dt - (time.perf_counter() - t0)
                if rest > 0.002:
                    time.sleep(rest)

    def latest(self):
        with self._cond:
            return self._seq, self._latest

    def wait_frame(self, last_seq, timeout=0.5):
        with self._cond:
            if not self._stop and self._seq == last_seq:
                self._cond.wait(timeout)
            if self._stop or self._seq == last_seq:
                return last_seq, None
            return self._seq, self._latest

    def read(self):
        if self._thread is not None:
            _, frame = self.latest()
            return frame is not None, frame
        frame = self._grab_rgb()
        return frame is not None, frame

    def isOpened(self):
        return self._picam is not None or (self._cv is not None and self._cv.isOpened())

    def release(self):
        self._stop = True
        with self._cond:
            self._cond.notify_all()
        if self._thread is not None:
            self._thread.join(timeout=1.5)
            self._thread = None
        if self._picam is not None:
            atexit.unregister(self._picam.close)
            try:
                self._picam.stop()
            except Exception:
                pass
            try:
                self._picam.close()
            except Exception:
                pass
            self._picam = None
        if self._cv is not None:
            try:
                self._cv.release()
            except Exception:
                pass
            self._cv = None

    def help_text(self):
        tried = "\n".join("  - " + line for line in self.log) or "  - nothing was tried"
        tips = (
            "\nOn Raspberry Pi 4 (Ubuntu 26.10):\n"
            "  * Install Picamera2: sudo apt update && sudo apt install -y python3-picamera2\n"
            "  * If using a virtualenv, create it with: python3 -m venv --system-site-packages .venv\n"
            "  * Test the CSI camera: cam -l   or   rpicam-hello\n"
            "  * Ensure your user is in the video group: sudo usermod -aG video $USER (re-login)\n"
            "  * Make sure no other program is using the camera."
        )
        return "Could not open a camera.\n" + tried + tips


if __name__ == "__main__":
    cam = Camera()
    try:
        cam.open().start()
        seq, t0 = 0, time.time()
        frame = None
        while time.time() - t0 < 3.0:
            seq, f = cam.wait_frame(seq, timeout=0.5)
            if f is not None:
                frame = f
        print(
            "OK:", cam.name,
            "- frame:", None if frame is None else frame.shape,
            f"- {seq / 3.0:.1f} fps measured",
        )
    except CameraError as exc:
        print(exc)
    finally:
        cam.release()
