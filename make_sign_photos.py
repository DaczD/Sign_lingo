"""
make_sign_photos.py - Builds the sign_photos/ folder shown at the left of the app.
 
  * A-Z  : cut out of asl_alphabet_chart.png (the hands are found automatically)
  * the other signs (I LOVE YOU, THUMBS UP, THREE ...) : drawn as simple illustrations
 
Run it once:   python make_sign_photos.py
(main.py also runs it automatically when the folder is missing.)
Needs: pillow, numpy, scipy   ->   pip install pillow numpy scipy
"""
import math
import os
 
from PIL import Image, ImageDraw
 
from config import ASL_CHART_FILE, SIGN_PHOTO_DIR
 
SKIN, EDGE = (244, 190, 150), (150, 90, 60)
 
 
def _name(sign):
    return sign.replace(" ", "_") + ".png"
 
 
# ---------------------------------------------------------------- letters from the chart
def make_letters(out_dir):
    import numpy as np
    from scipy import ndimage as ndi
 
    if not os.path.exists(ASL_CHART_FILE):
        print("  ! chart not found:", ASL_CHART_FILE)
        return 0
    img = Image.open(ASL_CHART_FILE).convert("RGB")
    sx = img.width / 2500.0                      # sizes below were measured on a 2500 px wide chart
    arr = np.array(img).astype(int)
    r, g, b = arr[..., 0], arr[..., 1], arr[..., 2]
    skin = (arr.sum(2) < 720) & (r > g + 15) & (r > b + 25)
    h = arr.shape[0]
    skin[: int(h * 0.09)] = False                # title
    skin[-int(h * 0.06):] = False                # copyright line
    lab, n = ndi.label(ndi.binary_dilation(skin, iterations=max(4, round(12 * sx))))
 
    boxes = []
    for i, s in enumerate(ndi.find_objects(lab)):
        if (lab[s] == i + 1).sum() > 5000 * sx * sx:
            boxes.append([s[1].start, s[0].start, s[1].stop, s[0].stop])
    if len(boxes) != 26:
        print(f"  ! expected 26 hands in the chart, found {len(boxes)}")
        return 0
 
    boxes.sort(key=lambda bx: (bx[1] + bx[3]) / 2)       # group into rows of 5 (last row has Z)
    rows, cur = [], [boxes[0]]
    for bx in boxes[1:]:
        if (bx[1] + bx[3]) / 2 - sum((c[1] + c[3]) / 2 for c in cur) / len(cur) > 250 * sx:
            rows.append(cur)
            cur = []
        cur.append(bx)
    rows.append(cur)
    ordered = [bx for row in rows for bx in sorted(row)]
    if len(ordered) != 26:
        print("  ! could not order the hands")
        return 0
 
    pad = round(25 * sx)
    for k, (x0, y0, x1, y1) in enumerate(ordered):
        letter = chr(65 + k)
        if letter == "J":                                # include the arrow (up / left of the hand)
            x0, y0 = x0 - round(110 * sx), y0 - round(110 * sx)
        if letter == "Z":
            y0 -= round(150 * sx)
        box = (max(0, x0 - pad), max(0, y0 - pad), min(img.width, x1), min(img.height, y1 + pad))
        crop = img.crop(box)
        if letter not in ("J", "Z"):                     # wipe the black letter label (keep J / Z arrows)
            a = np.array(crop).astype(int)
            dark = (a.max(2) < 110) & (abs(a[..., 0] - a[..., 2]) < 30)
            a[dark] = 255
            crop = Image.fromarray(a.astype("uint8"))
        crop.save(os.path.join(out_dir, _name(letter)))
    return 26
 
 
# ---------------------------------------------------------------- drawn illustrations
SIZE, K = 600, 2      # drawn at 2x then shrunk (smoother edges)
 
 
def _draw_hand(fingers, thumb, spread=False):
    """fingers: dict finger -> 'up' | 'down'. thumb: out | across | up | ring | mid."""
    s = SIZE * K
    im = Image.new("RGB", (s, s), (255, 255, 255))
    d = ImageDraw.Draw(im)
    f = lambda v: v * K
 
    def limb(p, q, w):
        for col, ww in ((EDGE, w + 9), (SKIN, w)):
            d.line([(f(p[0]), f(p[1])), (f(q[0]), f(q[1]))], fill=col, width=f(ww))
            for c in (p, q):
                d.ellipse([f(c[0] - ww / 2), f(c[1] - ww / 2), f(c[0] + ww / 2), f(c[1] + ww / 2)], fill=col)
 
    base = {"index": 218, "middle": 270, "ring": 322, "pinky": 372}
    length = {"index": 210, "middle": 235, "ring": 210, "pinky": 160}
    width = {"index": 46, "middle": 48, "ring": 46, "pinky": 40}
    angle = {"index": -13, "middle": -4, "ring": 6, "pinky": 16} if spread else \
            {"index": -1, "middle": 0, "ring": 1, "pinky": 3}
 
    # thumb pointing away from the palm is drawn first (behind the palm)
    if thumb == "out":
        limb((205, 440), (90, 360), 46)
    if thumb == "up":
        limb((200, 400), (170, 150), 48)
 
    for name in ("pinky", "ring", "middle", "index"):
        x = base[name]
        if fingers[name] == "up":
            a = math.radians(angle[name])
            limb((x, 330), (x + math.sin(a) * length[name], 330 - math.cos(a) * length[name]), width[name])
        else:
            limb((x, 318), (x, 340), width[name])        # folded: only the knuckle shows
 
    d.rounded_rectangle([f(190), f(300), f(405), f(520)], radius=f(45), fill=SKIN, outline=EDGE, width=f(5))
    d.rectangle([f(215), f(520), f(380), f(600)], fill=SKIN)
    d.line([(f(215), f(520)), (f(215), f(600))], fill=EDGE, width=f(5))
    d.line([(f(380), f(520)), (f(380), f(600))], fill=EDGE, width=f(5))
 
    if thumb == "across":
        limb((205, 450), (300, 420), 44)
    elif thumb == "ring":
        limb((205, 450), (322, 345), 40)
    elif thumb == "mid":
        limb((205, 450), (270, 345), 40)
    elif thumb == "up":
        limb((205, 400), (190, 330), 48)
    return im.resize((SIZE, SIZE), Image.LANCZOS)
 
 
def make_drawings(out_dir):
    U, D = "up", "down"
    def fg(i, m, r, p):
        return {"index": i, "middle": m, "ring": r, "pinky": p}
 
    sets = {
        "I LOVE YOU": (fg(U, D, D, U), "out", False, 0),
        "THUMBS UP": (fg(D, D, D, D), "up", False, 0),
        "THUMBS DOWN": (fg(D, D, D, D), "up", False, 180),
        "THREE": (fg(U, U, D, D), "out", False, 0),
        "FOUR": (fg(U, U, U, U), "across", True, 0),
        "FIVE": (fg(U, U, U, U), "out", True, 0),
        "SEVEN": (fg(U, U, D, U), "ring", False, 0),
        "EIGHT": (fg(U, D, U, U), "mid", False, 0),
    }
    for sign, (fingers, thumb, spread, rot) in sets.items():
        im = _draw_hand(fingers, thumb, spread)
        if rot:
            im = im.rotate(rot, fillcolor=(255, 255, 255))
        im.save(os.path.join(out_dir, _name(sign)))
    return len(sets)
 
 
def build(force=False):
    os.makedirs(SIGN_PHOTO_DIR, exist_ok=True)
    n = make_letters(SIGN_PHOTO_DIR) + make_drawings(SIGN_PHOTO_DIR)
    print(f"Saved {n} pictures in {SIGN_PHOTO_DIR}")
    return n
 
 
if __name__ == "__main__":
    build()
 