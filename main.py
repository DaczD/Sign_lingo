"""
main.py - Start the app:  python main.py
 
On a Raspberry Pi the app relaunches itself through `libcamerify` so the ribbon Pi Camera
shows up as a normal webcam for OpenCV. (Same as typing: libcamerify python main.py)
"""
import os
import sys
 
 
def relaunch_with_libcamerify():
    """Raspberry Pi only: restart this program wrapped by libcamerify (once)."""
    from lite import is_raspberry_pi
    from camera import under_libcamerify, libcamerify_path
 
    if not is_raspberry_pi() or under_libcamerify() or os.environ.get("SIGN_TEACHER_NO_LIBCAMERIFY"):
        return
    exe = libcamerify_path()
    if not exe:
        print("libcamerify not found - only USB webcams will work. "
              "For the Pi Camera install it (sudo apt install libcamera-tools / libcamera-v4l2).")
        return
    os.environ["SIGN_TEACHER_NO_LIBCAMERIFY"] = "1"      # safety: never loop
    os.execv(exe, [exe, sys.executable] + sys.argv)
 
 
relaunch_with_libcamerify()       # must happen before the heavy imports below
 
import tkinter as tk
 
from config import SIGN_PHOTO_DIR
from app import SignTeacherApp
 
 
def ensure_sign_photos():
    """Create the reference pictures the first time (or if the folder is empty)."""
    if os.path.isdir(SIGN_PHOTO_DIR) and any(f.endswith(".png") for f in os.listdir(SIGN_PHOTO_DIR)):
        return
    try:
        import make_sign_photos
        make_sign_photos.build()
    except Exception as exc:          # the app still works without the pictures
        print("Could not create sign pictures:", exc)
 
 
if __name__ == "__main__":
    ensure_sign_photos()
    root = tk.Tk()
    app = SignTeacherApp(root)
    root.mainloop()
 