"""
sign_photos.py - Finds and loads the reference picture of a sign (shown at the left of the window).
 
Pictures live in sign_photos/ as <SIGN>.png with spaces turned into underscores
(A.png ... Z.png, I_LOVE_YOU.png, THUMBS_UP.png ...). Letters are photos cut from the ASL chart; the other
signs are drawn illustrations. Save your own picture under the same name to replace one.
"""
import os
 
from PIL import Image
 
from config import SIGN_PHOTO_DIR
 
MOTION_LETTERS = ("J", "Z")     # their picture has an arrow showing how to move the hand
 
 
def photo_path(sign):
    return os.path.join(SIGN_PHOTO_DIR, sign.replace(" ", "_") + ".png")
 
 
def sign_caption(sign):
    kind = "photo from the ASL chart" if len(sign) == 1 else "illustration"
    text = f"{sign} - {kind}"
    if sign in MOTION_LETTERS:
        text += "\nFollow the arrow with your hand"
    return text
 
 
def load_sign_image(sign, size):
    """The picture of `sign` as a size x size PIL image, or None if there is no picture for it."""
    path = photo_path(sign)
    if not os.path.exists(path):
        return None
    try:
        img = Image.open(path).convert("RGB")
    except (OSError, ValueError):
        return None
    scale = size / max(img.size)                     # fit inside the square, keep the proportions
    img = img.resize((max(1, round(img.width * scale)), max(1, round(img.height * scale))), Image.LANCZOS)
    square = Image.new("RGB", (size, size), (255, 255, 255))
    square.paste(img, ((size - img.width) // 2, (size - img.height) // 2))
    return square
 