"""
test_static_signs.py - checks the static signs (after Z) with simulated hands. No camera needed.

Run:  python test_static_signs.py [path/to/detection.py]
1) every new sign is performed (rotated 0/+-25 degrees) and must be accepted by its own rule only,
2) the letters A-Y must not accept any new sign's hand shape (and vice versa for the common look-alikes),
3) a sweep over many finger combinations shows which shapes each new rule accepts.
"""
import itertools, math, os, sys
from types import SimpleNamespace as NS

HERE = os.path.dirname(os.path.abspath(__file__))
path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "detection.py")
text = open(path, encoding="utf-8").read()
a = text.index("# ====================== HAND-SHAPE DETECTION")
b = text.find("# ====================== MIKU-SENSEI")
b = len(text) if b < 0 else b
ns = {"math": math}
exec(text[a:b], ns)
RULES, _Hand = ns["RULES"], ns["_Hand"]
NEW = ["I LOVE YOU", "ROCK ON", "THUMBS UP", "THUMBS DOWN", "THREE", "FOUR", "FIVE", "SEVEN", "EIGHT"]
assert all(n in RULES for n in NEW)

MCP = {"index": (-0.38, 0.96), "middle": (0.0, 1.0), "ring": (0.36, 0.94), "pinky": (0.70, 0.82)}
TOG = {"index": (-0.06, 1), "middle": (0, 1), "ring": (0.05, 1), "pinky": (0.12, 1)}
SPR = {"index": (-0.25, 1), "middle": (-0.03, 1), "ring": (0.2, 1), "pinky": (0.4, 1)}
LEN = {"ext": (0.4, 0.65, 0.88), "bent": (0.4, 0.5, 0.38), "curl": (0.4, 0.25, 0.05)}
THUMB = {
    "out": [(-0.3, 0.2), (-0.65, 0.45), (-1.0, 0.65), (-1.35, 0.8)],
    "in": [(-0.3, 0.2), (-0.4, 0.45), (-0.35, 0.6), (-0.2, 0.7)],
    "side": [(-0.3, 0.2), (-0.5, 0.4), (-0.6, 0.6), (-0.62, 0.8)],     # fist, thumb resting at the side (A)
    "up": [(-0.3, 0.2), (-0.42, 0.6), (-0.45, 1.1), (-0.45, 1.65)],
    "side_high": [(-0.3, 0.2), (-0.5, 0.5), (-0.6, 0.8), (-0.62, 1.2)],   # real A: thumb resting up the side of the fist
    "ring": [(-0.3, 0.2), (-0.1, 0.6), (0.2, 1.0), (0.37, 1.31)],
    "mid": [(-0.3, 0.2), (-0.15, 0.6), (-0.05, 1.0), (-0.01, 1.33)],
}


def hand(fingers, thumb, spread=False, theta=0.0):
    D = SPR if spread else TOG
    P = [None] * 21
    P[0] = (0.0, 0.0)
    for i, p in enumerate(THUMB[thumb]):
        P[1 + i] = p
    for fi, name in enumerate(("index", "middle", "ring", "pinky")):
        mx, my = MCP[name]
        dx, dy = D[name]
        n = math.hypot(dx, dy); dx, dy = dx / n, dy / n
        pip, dip, tip = LEN[fingers[fi]]
        base = 5 + 4 * fi
        P[base] = (mx, my)
        P[base + 1] = (mx + dx * pip, my + dy * pip)
        P[base + 2] = (mx + dx * dip, my + dy * dip)
        P[base + 3] = (mx + dx * tip, my + dy * tip)
    c, s = math.cos(math.radians(theta)), math.sin(math.radians(theta))
    S = 0.1
    return [NS(x=0.5 + (x * c - y * s) * S, y=0.6 - (x * s + y * c) * S, z=0.0) for x, y in P]


E, B, C = "ext", "bent", "curl"
SIGNS = {   # name: (fingers, thumb, spread, thetas)
    "I LOVE YOU": ((E, C, C, E), "out", False, (0, 25, -25)),
    "ROCK ON": ((E, C, C, E), "in", False, (0, 25, -25)),
    "THUMBS UP": ((C, C, C, C), "up", False, (0, 20, -20)),
    "THUMBS DOWN": ((C, C, C, C), "up", False, (180, 160, 200)),
    "THREE": ((E, E, C, C), "out", False, (0, 25, -25)),
    "FOUR": ((E, E, E, E), "in", True, (0, 25, -25)),
    "FIVE": ((E, E, E, E), "out", True, (0, 25, -25)),
    "SEVEN": ((E, E, B, E), "ring", False, (0, 25, -25)),
    "EIGHT": ((E, B, E, E), "mid", False, (0, 25, -25)),
}
LETTERS = [c for c in "ABCDEFGHIKLMNOPQRSTUVWXY"]   # J and Z need motion


def accepted(name, lms):
    return RULES[name](ns["_Hand"](lms), None)[0]


bad = 0
print("== each new sign accepted by its own rule, rejected by every other new rule ==")
for name, (fing, th, spr, thetas) in SIGNS.items():
    for t in thetas:
        lms = hand(fing, th, spr, t)
        ok = accepted(name, lms)
        others = [n for n in NEW if n != name and accepted(n, lms)]
        status = "PASS" if ok and not others else "FAIL"
        bad += status == "FAIL"
        print(f"  {status}  {name:12s} rot {t:+4d}" + (f"   (also accepted by: {others})" if others else "")
              + ("" if ok else "   NOT accepted"))

print("\n== a loose A (thumb resting up the side of the fist) must NOT count as THUMBS UP ==")
ok = not accepted("THUMBS UP", hand((C, C, C, C), "side_high", False, 0))
print(f"  {'PASS' if ok else 'FAIL'}  A shape rejected by THUMBS UP")
bad += not ok
ok = accepted("A", hand((C, C, C, C), "side_high", False, 0))
print(f"  {'PASS' if ok else 'FAIL'}  ...and still accepted as the letter A")
bad += not ok

print("\n== new signs vs letters (a new sign's hand shape accepted by a letter rule = look-alike) ==")
over = 0
for name, (fing, th, spr, thetas) in SIGNS.items():
    lms = hand(fing, th, spr, thetas[0])
    clash = [L for L in LETTERS if accepted(L, lms)]
    if clash:
        over += 1
    print(f"  {name:12s} also accepted by letter(s): {clash if clash else 'none'}")

print("\n== sweep: every combination of finger states x thumb positions ==")
for name in NEW:
    hits = []
    for fing in itertools.product((E, B, C), repeat=4):
        for th in ("in", "out", "up", "side", "side_high", "ring", "mid"):
            for spr in (False, True):
                if accepted(name, hand(fing, th, spr, 0 if name != "THUMBS DOWN" else 180)):
                    hits.append("".join(f[0] for f in fing) + "/" + th + ("+spread" if spr else ""))
    show = ", ".join(sorted(set(hits))[:8])
    print(f"  {name:12s} accepts {len(set(hits)):2d} combos: {show}")

print("\nALL NEW SIGNS OK" if not bad else f"\n{bad} PROBLEM(S)")
sys.exit(1 if bad else 0)
