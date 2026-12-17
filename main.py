"""
main.py - Start the app:  python main.py
"""
import os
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
 