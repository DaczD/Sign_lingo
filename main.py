"""
main.py - Entry point:  python3 main.py

No libcamerify relaunch needed: Picamera2 talks directly to libcamera on Raspberry Pi.
Also includes a pure-NumPy/Pillow sign-photo builder (removes the scipy dependency).
"""
import math
import os
import tkinter as tk
from collections import deque

import numpy as np
from PIL import Image, ImageDraw

from app import SignTeacherApp
from config import ASL_CHART_FILE, SIGN_PHOTO_DIR

SKIN, EDGE = (244, 190, 150), (150, 90, 60)


def _photo_name(sign):
    return sign.replace(" ", "_") + ".png"


def _dilate_mask(mask, iters):
    out = mask.copy()
    for _ in range(iters):
        p = np.pad(out, 1, mode="constant", constant_values=False)
        out = (
            p[1:-1, 1:-1] | p[:-2, 1:-1] | p[2:, 1:-1] | p[1:-1, :-2] | p[1:-1, 2:]
        )
    return out


def _connected_boxes(mask, min_area):
    """Pure-Python/NumPy 4-connected component bounding boxes (replaces scipy.ndimage)."""
    h, w = mask.shape
    visited = np.zeros_like(mask, dtype=bool)
    boxes = []
    ys, xs = np.nonzero(mask)
    for y0, x0 in zip(ys.tolist(), xs.tolist()):
        if visited[y0, x0]:
            continue
        q = deque([(y0, x0)])
        visited[y0, x0] = True
        min_x = max_x = x0
        min_y = max_y = y0
        area = 0
        while q:
            y, x = q.popleft()
            area += 1
            if x < min_x: min_x = x
            if x > max_x: max_x = x
            if y < min_y: min_y = y
            if y > max_y: max_y = y
            for ny, nx in ((y - 1, x), (y + 1, x), (y, x - 1), (y, x + 1)):
                if 0 <= ny < h and 0 <= nx < w and mask[ny, nx] and not visited[ny, nx]:
                    visited[ny, nx] = True
                    q.append((ny, nx))
        if area >= min_area:
            boxes.append([min_x, min_y, max_x + 1, max_y + 1])
    return boxes


def _make_letters(out_dir):
    if not os.path.exists(ASL_CHART_FILE):
        return 0
    img = Image.open(ASL_CHART_FILE).convert("RGB")
    sx = img.width / 2500.0
    # Detect components at 1/4 resolution for speed on Raspberry Pi (~20 ms, zero SciPy)
    ds = 4
    small = img.resize((max(1, img.width // ds), max(1, img.height // ds)), Image.Resampling.BILINEAR)
    arr = np.asarray(small, dtype=np.int16)
    r, g, b = arr[..., 0], arr[..., 1], arr[..., 2]
    skin = (arr.sum(2) < 720) & (r > g + 15) & (r > b + 25)
    sh = arr.shape[0]
    skin[: int(sh * 0.09)] = False
    skin[-int(sh * 0.06):] = False
    dilated = _dilate_mask(skin, max(1, round(12 * sx / ds)))
    raw_boxes = _connected_boxes(dilated, min_area=(5000 * sx * sx) / (ds * ds))
    boxes = [[x0 * ds, y0 * ds, x1 * ds, y1 * ds] for x0, y0, x1, y1 in raw_boxes]
    if len(boxes) != 26:
        return 0

    boxes.sort(key=lambda bx: (bx[1] + bx[3]) / 2)
    rows, cur = [], [boxes[0]]
    for bx in boxes[1:]:
        if (bx[1] + bx[3]) / 2 - sum((c[1] + c[3]) / 2 for c in cur) / len(cur) > 250 * sx:
            rows.append(cur)
            cur = []
        cur.append(bx)
    rows.append(cur)
    ordered = [bx for row in rows for bx in sorted(row)]
    if len(ordered) != 26:
        return 0

    pad = round(25 * sx)
    for k, (x0, y0, x1, y1) in enumerate(ordered):
        letter = chr(65 + k)
        if letter == "J":
            x0, y0 = x0 - round(110 * sx), y0 - round(110 * sx)
        if letter == "Z":
            y0 -= round(150 * sx)
        box = (max(0, x0 - pad), max(0, y0 - pad), min(img.width, x1), min(img.height, y1 + pad))
        crop = img.crop(box)
        if letter not in ("J", "Z"):
            a = np.array(crop, dtype=np.int16)
            dark = (a.max(2) < 110) & (np.abs(a[..., 0] - a[..., 2]) < 30)
            a[dark] = 255
            crop = Image.fromarray(a.astype(np.uint8))
        crop.save(os.path.join(out_dir, _photo_name(letter)))
    return 26


def _draw_hand(fingers, thumb, spread=False):
    size, k = 600, 2
    s = size * k
    im = Image.new("RGB", (s, s), (255, 255, 255))
    d = ImageDraw.Draw(im)
    f = lambda v: v * k

    def limb(p, q, w):
        for col, ww in ((EDGE, w + 9), (SKIN, w)):
            d.line([(f(p[0]), f(p[1])), (f(q[0]), f(q[1]))], fill=col, width=f(ww))
            for c in (p, q):
                d.ellipse([f(c[0] - ww / 2), f(c[1] - ww / 2), f(c[0] + ww / 2), f(c[1] + ww / 2)], fill=col)

    base = {"index": 218, "middle": 270, "ring": 322, "pinky": 372}
    length = {"index": 210, "middle": 235, "ring": 210, "pinky": 160}
    width = {"index": 46, "middle": 48, "ring": 46, "pinky": 40}
    angle = (
        {"index": -13, "middle": -4, "ring": 6, "pinky": 16}
        if spread else {"index": -1, "middle": 0, "ring": 1, "pinky": 3}
    )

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
            limb((x, 318), (x, 340), width[name])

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
    return im.resize((size, size), Image.Resampling.LANCZOS)


def _make_drawings(out_dir):
    U, D = "up", "down"
    fg = lambda i, m, r, p: {"index": i, "middle": m, "ring": r, "pinky": p}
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
        im.save(os.path.join(out_dir, _photo_name(sign)))
    return len(sets)


def ensure_sign_photos():
    if os.path.isdir(SIGN_PHOTO_DIR) and any(f.endswith(".png") for f in os.listdir(SIGN_PHOTO_DIR)):
        return
    try:
        os.makedirs(SIGN_PHOTO_DIR, exist_ok=True)
        n = _make_letters(SIGN_PHOTO_DIR) + _make_drawings(SIGN_PHOTO_DIR)
        print(f"Saved {n} reference pictures in {SIGN_PHOTO_DIR}")
    except Exception as exc:
        print("Could not create sign pictures:", exc)


if __name__ == "__main__":
    ensure_sign_photos()
    root = tk.Tk()
    app = SignTeacherApp(root)
    root.mainloop()
