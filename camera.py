"""
camera.py - Opens whatever camera the computer has and hands out BGR frames.
 
Raspberry Pi 4 + ribbon-cable Pi Camera (libcamera stack):
    The ribbon camera is not a normal V4L2 webcam, so plain cv2.VideoCapture(0) fails.
    `libcamerify` fixes that: it wraps a program so libcamera cameras look like /dev/video0.
    main.py relaunches itself through libcamerify automatically on a Pi, or you can run:
 
        libcamerify python main.py
 
USB webcams keep working through OpenCV (V4L2) with or without libcamerify.
 
    cam = Camera().open()        # raises CameraError with a readable message
    ok, frame = cam.read()       # same as cv2.VideoCapture.read()
    cam.release()
 
Speed: call cam.start() after open(). A background thread then keeps grabbing frames so the
window never waits for the camera; cam.latest() / cam.wait_frame() give the newest frame instantly.
(On Windows the DirectShow backend + MJPG is used - far faster than the default MSMF backend.)
 
Test it alone (prints what was tried):   libcamerify python camera.py
"""
import os
import shutil
import sys
import threading
import time
 
import cv2  # type: ignore[reportMissingImports]
 
from config import CAMERA_FPS, CAMERA_INDEX, CAMERA_SIZE
 
 
class CameraError(Exception):
    pass
 
 
def under_libcamerify():
    """True when this process was started through libcamerify (its V4L2 shim is preloaded)."""
    return "v4l2-compat" in os.environ.get("LD_PRELOAD", "")
 
 
def libcamerify_path():
    """Full path of the libcamerify command, or None if it is not installed."""
    return shutil.which("libcamerify")
 
 
class Camera:
    def __init__(self, index=CAMERA_INDEX, size=CAMERA_SIZE, fps=CAMERA_FPS):
        self.index = index
        self.size = size
        self.fps = fps
        self.name = "none"
        self._cv = None                 # cv2.VideoCapture object
        self.log = []                   # what was tried (shown if everything fails)
        self.swap_rb = False            # set True if colours look blue/orange-swapped
        self._wh = tuple(size)          # real (width, height) the camera delivers
        self.mirror = True              # flip each frame once, in the capture thread
        self._thread = None
        self._stop = False
        self._cond = threading.Condition()
        self._latest = None
        self._seq = 0
 
    # ---------------- opening ----------------
    def open(self):
        try:
            ok = self._open_opencv()
        except Exception as exc:                         # never crash while probing
            self.log.append(f"opencv: {exc}")
            ok = False
        if ok:
            return self
        raise CameraError(self.help_text())
 
    def _open_opencv(self):
        linux = sys.platform.startswith("linux")
        windows = sys.platform.startswith("win")
        shim = under_libcamerify()
        if linux and not shim and libcamerify_path():
            self.log.append("not started through libcamerify - the ribbon Pi Camera will not be seen "
                            "(run: libcamerify python main.py)")
        tries = [self.index] + [i for i in range(6) if i != self.index]
        for i in tries:
            if linux:
                cap = cv2.VideoCapture(i, cv2.CAP_V4L2)
            elif windows:
                cap = cv2.VideoCapture(i, cv2.CAP_DSHOW)      # MSMF (the default) is slow to open and low fps
            else:
                cap = cv2.VideoCapture(i)
            if not cap.isOpened():
                cap.release()
                continue
            # MJPG is lighter for USB webcams, but the libcamerify shim only offers raw formats.
            if (linux and not shim) or windows:
                cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.size[0])
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.size[1])
            cap.set(cv2.CAP_PROP_FPS, self.fps)
            cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)                                  # always the newest frame
            self._wh = (int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)) or self.size[0],
                        int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)) or self.size[1])
            good = False
            for _ in range(15 if shim else 8):                                   # warm-up: libcamera needs a moment
                ok, frame = cap.read()
                frame = self._fix(frame) if ok else frame
                if ok and frame is not None and frame.ndim == 3:
                    good = True
                    break
                time.sleep(0.15)
            if good:
                self._cv = cap
                self.name = (f"Pi Camera via libcamerify (/dev/video{i})" if shim
                             else f"USB/OpenCV camera #{i}")
                return True
            cap.release()
            self.log.append(f"opencv: /dev/video{i} opened but gave no picture")
        self.log.append("opencv: no working camera index (0-5)")
        return False
 
    # ---------------- using ----------------
    def _fix(self, frame):
        """libcamerify can give a raw flat buffer, e.g. shape (1, 921600). Turn it into a real BGR image."""
        if frame is None or frame.size == 0:
            return frame
        w, h = self._wh
        if frame.ndim == 3 and frame.shape[2] == 3:
            pass                                                     # already a normal image
        elif frame.size == w * h * 3:                                # 24-bit raw (what libcamerify sends)
            frame = frame.reshape(h, w, 3)
        elif frame.size == w * h * 2:                                # YUYV raw
            frame = cv2.cvtColor(frame.reshape(h, w, 2), cv2.COLOR_YUV2BGR_YUY2)
        elif frame.size == w * h * 4:                                # 32-bit raw (XRGB / XBGR)
            frame = frame.reshape(h, w, 4)[:, :, :3]
        else:
            return frame
        return frame[:, :, ::-1].copy() if self.swap_rb else frame
 
    # ---------------- background capture ----------------
    def start(self):
        """Start the capture thread (call once, after open())."""
        if self._thread is None and self._cv is not None:
            self._stop = False
            self._thread = threading.Thread(target=self._reader, name="camera-reader", daemon=True)
            self._thread.start()
        return self
 
    def _reader(self):
        fails, due = 0, 0.0
        while not self._stop:
            ok, frame = False, None
            try:
                if self._cv is not None:
                    ok, frame = self._cv.read()          # read every frame so none queue up
                    now = time.monotonic()
                    if ok and now < due:
                        continue                         # above the target fps: discard
                    frame = self._fix(frame) if ok else None
            except Exception as exc:
                print("camera read error:", exc)
                ok = False
            if not ok or frame is None or frame.size == 0:
                fails += 1
                if fails > 50:                           # camera stopped: reopen it
                    print("camera stopped - reopening")
                    try:
                        if self._cv is not None:
                            self._cv.release()
                            self._cv = None
                        time.sleep(1.0)
                        if not self._stop:
                            self._open_opencv()
                    except Exception as exc:
                        print("camera reopen failed:", exc)
                    fails = 0 if self._cv is not None else 50
                time.sleep(0.02)
                continue
            fails = 0
            due = max(due + 1.0 / self.fps, now)
            if self.mirror:
                frame = cv2.flip(frame, 1)
            with self._cond:
                self._latest = frame                     # never modified after this point
                self._seq += 1
                self._cond.notify_all()

    def latest(self):
        """(sequence number, newest frame) - returns at once; frame is None before the first one."""
        with self._cond:
            return self._seq, self._latest
 
    def wait_frame(self, last_seq, timeout=0.5):
        """Block until a frame newer than last_seq exists. Returns (seq, frame) or (last_seq, None)."""
        with self._cond:
            if self._seq == last_seq:
                self._cond.wait(timeout)
            if self._seq == last_seq:
                return last_seq, None
            return self._seq, self._latest
 
    def read(self):
        """(ok, BGR frame) like cv2.VideoCapture.read()."""
        if self._thread is not None:
            seq, frame = self.latest()
            return frame is not None, frame
        if self._cv is not None:
            ok, frame = self._cv.read()
            return ok, (self._fix(frame) if ok else frame)
        return False, None
 
    def isOpened(self):
        return self._cv is not None and self._cv.isOpened()
 
    def release(self):
        self._stop = True
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            if self._thread.is_alive():                  # stuck in the driver: leave it to process exit
                return
            self._thread = None
        if self._cv is not None:
            self._cv.release()
            self._cv = None

    def help_text(self):
        tried = "\n".join("  - " + line for line in self.log) or "  - nothing was tried"
        tips = ("\nOn a Raspberry Pi 4:\n"
                "  * Pi Camera:  sudo apt install -y libcamera-tools v4l2-compat   (package names vary:\n"
                "                the command you need is `libcamerify`; try `sudo apt install libcamera-v4l2`)\n"
                "  * Test the camera:  rpicam-hello   (or libcamera-hello)\n"
                "  * Run the app:      libcamerify python main.py\n"
                "  * Check the ribbon c         able, then reboot.\n"
                "  * USB webcam: ls /dev/video*   and   sudo usermod -aG video $USER (log out/in)\n"
                "  * Make sure no other program is using the camera.")
        return "Could not open a camera.\n" + tried + tips
 
 
if __name__ == "__main__":                # libcamerify python camera.py  -> quick diagnostic
    cam = Camera()
    try:
        cam.open().start()
        seq, t0 = 0, time.time()
        while time.time() - t0 < 3:
            seq, frame = cam.wait_frame(seq)
        print("OK:", cam.name, "- frame:", None if frame is None else frame.shape,
              f"- {seq / 3:.1f} fps measured")
    except CameraError as exc:
        print(exc)
    finally:
        cam.release()
 