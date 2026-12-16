"""
avatar.py - Miku-sensei's drawn face: the animated teacher avatar on a Tk canvas.
"""
import random
import time


class MikuAvatar:
    """A teal twin-tail teacher drawn on a Tk canvas.

    She blinks, moves her mouth while talking and smiles when you do well.
    Only basic canvas calls are used (ovals, polygons, arcs, lines)."""
    W, H = 112, 132
    TEAL, TEAL_D, TEAL_L = "#39C5BB", "#27A79E", "#9AEBE4"
    SKIN, SKIN_S = "#FFE7D8", "#F1C9B3"
    DARK, TOP = "#2B3340", "#3A3F50"
    LIP = "#C0504D"

    def __init__(self, canvas):
        self.c = canvas
        self._eyes = None
        self._mouth = None
        self._flap = False
        self._blink_until = 0.0
        self._next_blink = time.time() + 2.5
        self._draw()
        self.set_look("open", "smile")

    # ---- small drawing helpers ----
    @staticmethod
    def _mirror(pts):
        return [(MikuAvatar.W - x, y) for x, y in pts]

    @staticmethod
    def _flat(pts):
        return [v for p in pts for v in p]

    def _poly(self, pts, smooth=False, **kw):
        return self.c.create_polygon(*self._flat(pts), smooth=smooth, **kw)

    def _both(self, pts, **kw):
        self._poly(pts, **kw)
        self._poly(self._mirror(pts), **kw)

    def _line(self, pts, **kw):
        return self.c.create_line(*self._flat(pts), **kw)

    def _draw(self):
        c, T, TD, TL, D = self.c, self.TEAL, self.TEAL_D, self.TEAL_L, self.DARK

        # twin-tails with shiny strands and hair ties
        tail = [(31, 34), (17, 46), (8, 70), (7, 98), (13, 126), (21, 110), (26, 86), (33, 58)]
        self._both(tail, smooth=True, fill=T, outline=TD, width=1)
        for strand in ([(20, 54), (14, 78), (14, 100), (18, 116)], [(27, 52), (22, 78), (22, 98)]):
            self._line(strand, smooth=True, fill=TL, width=2)
            self._line(self._mirror(strand), smooth=True, fill=TL, width=2)

        # back of the head, neck, outfit
        c.create_oval(20, 8, 92, 84, fill=T, outline=TD)
        self._poly([(49, 78), (63, 78), (66, 100), (46, 100)], fill=self.SKIN_S, outline="")
        self._poly([(22, 132), (25, 110), (40, 98), (72, 98), (87, 110), (90, 132)],
                   fill=self.TOP, outline=D)
        self._both([(44, 96), (56, 104), (46, 115), (37, 104)], fill="#F5F7FA", outline="#D5DAE0")
        self._poly([(53, 103), (59, 103), (62, 126), (56, 132), (50, 126)], fill=T, outline=TD)
        c.create_text(77, 120, text="\u266a", fill=T, font=("Segoe UI", 10, "bold"))

        # face, side locks, bangs
        face = [(29, 48), (32, 32), (42, 24), (56, 22), (70, 24), (80, 32), (83, 48),
                (80, 68), (70, 82), (56, 89), (42, 82), (32, 68)]
        self._poly(face, smooth=True, fill=self.SKIN, outline=self.SKIN_S)
        self._both([(27, 26), (33, 30), (34, 58), (33, 82), (28, 92), (24, 72), (22, 46)],
                   smooth=True, fill=T, outline=TD)
        bangs = [(26, 36), (29, 19), (41, 10), (56, 7), (71, 10), (83, 19), (86, 36), (82, 46),
                 (76, 37), (70, 50), (63, 38), (56, 52), (49, 38), (42, 50), (36, 37), (30, 46)]
        self._poly(bangs, fill=T, outline=TD)
        for hl in ([(38, 16), (33, 30)], [(50, 12), (46, 30)], [(64, 12), (66, 30)]):
            self._line(hl, smooth=True, fill=TL, width=2)
        clip = [(23, 33), (35, 26), (38, 32), (26, 39)]        # hair clips
        self._both(clip, fill=D, outline="")
        self._line([(27, 35), (35, 30)], fill=T, width=2)
        self._line(self._mirror([(27, 35), (35, 30)]), fill=T, width=2)
        for cx in (18, 94):                                    # hair ties where the tails start
            c.create_oval(cx - 5, 42, cx + 5, 52, fill=D, outline="")
            c.create_oval(cx - 2, 45, cx + 2, 49, fill=T, outline="")

        # eyebrows
        self._line([(35, 46), (42, 43), (50, 45)], smooth=True, fill=TD, width=2)
        self._line([(77, 46), (70, 43), (62, 45)], smooth=True, fill=TD, width=2)

        # eyes (open / blink / happy versions are shown and hidden by tag)
        for cx in (43, 69):
            cy = 62
            out = -1 if cx < 56 else 1
            c.create_oval(cx - 8.5, cy - 9.5, cx + 8.5, cy + 9.5, fill="white", outline="#9FB3B8", tags="eye_open")
            c.create_oval(cx - 6, cy - 8, cx + 6, cy + 8, fill="#1FA79D", outline="", tags="eye_open")
            c.create_oval(cx - 4.5, cy + 0.5, cx + 4.5, cy + 7.5, fill="#6FE0D6", outline="", tags="eye_open")
            c.create_oval(cx - 2.8, cy - 4, cx + 2.8, cy + 3.5, fill="#073B3A", outline="", tags="eye_open")
            c.create_oval(cx - 4.5, cy - 6.5, cx - 1, cy - 3, fill="white", outline="", tags="eye_open")
            c.create_oval(cx + 1.5, cy + 2.5, cx + 3.7, cy + 4.7, fill="white", outline="", tags="eye_open")
            c.create_arc(cx - 9.5, cy - 11, cx + 9.5, cy + 9, start=15, extent=150, style="arc",
                         outline=D, width=2.5, tags="eye_open")
            c.create_line(cx + out * 9.5, cy - 3, cx + out * 12, cy - 6, fill=D, width=2, tags="eye_open")
            c.create_arc(cx - 8, cy - 8, cx + 8, cy + 6, start=200, extent=140, style="arc",
                         outline=D, width=2.5, tags="eye_blink", state="hidden")
            c.create_arc(cx - 8, cy - 3, cx + 8, cy + 11, start=20, extent=140, style="arc",
                         outline=D, width=2.5, tags="eye_happy", state="hidden")

        # blush, glasses (she's a teacher!), nose
        c.create_oval(31, 73, 41, 79, fill="#FFC2CD", outline="")
        c.create_oval(71, 73, 81, 79, fill="#FFC2CD", outline="")
        for cx in (43, 69):
            c.create_oval(cx - 11.5, 50.5, cx + 11.5, 73.5, outline="#4B5563", width=1.5, fill="")
            c.create_line(cx - 8, 55, cx - 5, 52.5, fill="white", width=1.5)
        self._line([(54.5, 59), (57.5, 59)], fill="#4B5563", width=1.5)
        self._line([(31.5, 57), (28, 55)], fill="#4B5563", width=1.5)
        self._line([(80.5, 57), (84, 55)], fill="#4B5563", width=1.5)
        self._line([(55.5, 74), (56.5, 76)], fill=self.SKIN_S, width=1.5)

        # mouth: closed smile / talking / big smile
        c.create_arc(49, 74, 63, 84, start=200, extent=140, style="arc",
                     outline=self.LIP, width=2, tags="mouth_smile")
        c.create_oval(50, 77, 62, 86, fill="#B03A48", outline=D, tags="mouth_open", state="hidden")
        c.create_oval(52, 82, 60, 86, fill="#E57A8A", outline="", tags="mouth_open", state="hidden")
        c.create_arc(47, 74, 65, 88, start=180, extent=180, style="chord", fill="#B03A48",
                     outline=D, tags="mouth_happy", state="hidden")

    # ---- expressions ----
    def _show(self, tag, on):
        self.c.itemconfigure(tag, state="normal" if on else "hidden")

    def set_look(self, eyes, mouth):
        """eyes: open | blink | happy      mouth: smile | open | happy"""
        if eyes != self._eyes:
            for name in ("open", "blink", "happy"):
                self._show("eye_" + name, name == eyes)
            self._eyes = eyes
        if mouth != self._mouth:
            for name in ("smile", "open", "happy"):
                self._show("mouth_" + name, name == mouth)
            self._mouth = mouth

    def tick(self, speaking, happy, now=None):
        """Call a few times per second."""
        now = time.time() if now is None else now
        if now >= self._next_blink and now > self._blink_until:
            self._blink_until = now + 0.16
            self._next_blink = now + random.uniform(2.5, 5.0)
        eyes = "happy" if happy else ("blink" if now < self._blink_until else "open")
        if speaking:
            self._flap = not self._flap
            mouth = "open" if self._flap else ("happy" if happy else "smile")
        else:
            self._flap = False
            mouth = "happy" if happy else "smile"
        self.set_look(eyes, mouth)
