"""
teacher.py - Miku-sensei's animated avatar, lesson brain, and lightweight audio/TTS engine.

Consolidates avatar.py, brain.py, and voice.py:
  * Removes pygame (SDL2) completely -> uses native Linux players (pw-play/paplay/aplay/ffplay/mpg123)
  * Adds espeak-ng CLI offline TTS on Linux (avoids pyttsx3 eSpeak hangs)
  * Fixes missing `import urllib.request` in Fish Audio TTS
  * Makes progress saves thread-safe and non-blocking for the Tk main loop
"""
import hashlib
import json
import math
import os
import queue
import random
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import wave

import numpy as np

from config import (
    BASE_DIR, CACHE_DIR, CACHE_MAX_FILES, CLIP_DIR, EDGE_PITCH, EDGE_RATE,
    EDGE_VOICE, FISH_API_URL, FISH_MODEL, FISH_VOICE_ID, MEMORY_FILE,
    OFFLINE_PITCH_FACTOR, TEACHER_MODEL,
)
from signs import (
    ALPHABET, DIFFS, LETTER_TIPS, LOOKALIKE, SIGN_GUIDE,
    _list_names, _short_name, _spoken_name,
)


# ====================== ANIMATED AVATAR ======================
class MikuAvatar:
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

        tail = [(31, 34), (17, 46), (8, 70), (7, 98), (13, 126), (21, 110), (26, 86), (33, 58)]
        self._both(tail, smooth=True, fill=T, outline=TD, width=1)
        for strand in ([(20, 54), (14, 78), (14, 100), (18, 116)], [(27, 52), (22, 78), (22, 98)]):
            self._line(strand, smooth=True, fill=TL, width=2)
            self._line(self._mirror(strand), smooth=True, fill=TL, width=2)

        c.create_oval(20, 8, 92, 84, fill=T, outline=TD)
        self._poly([(49, 78), (63, 78), (66, 100), (46, 100)], fill=self.SKIN_S, outline="")
        self._poly([(22, 132), (25, 110), (40, 98), (72, 98), (87, 110), (90, 132)], fill=self.TOP, outline=D)
        self._both([(44, 96), (56, 104), (46, 115), (37, 104)], fill="#F5F7FA", outline="#D5DAE0")
        self._poly([(53, 103), (59, 103), (62, 126), (56, 132), (50, 126)], fill=T, outline=TD)
        c.create_text(77, 120, text="\u266a", fill=T, font=("Segoe UI", 10, "bold"))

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
        clip = [(23, 33), (35, 26), (38, 32), (26, 39)]
        self._both(clip, fill=D, outline="")
        self._line([(27, 35), (35, 30)], fill=T, width=2)
        self._line(self._mirror([(27, 35), (35, 30)]), fill=T, width=2)
        for cx in (18, 94):
            c.create_oval(cx - 5, 42, cx + 5, 52, fill=D, outline="")
            c.create_oval(cx - 2, 45, cx + 2, 49, fill=T, outline="")

        self._line([(35, 46), (42, 43), (50, 45)], smooth=True, fill=TD, width=2)
        self._line([(77, 46), (70, 43), (62, 45)], smooth=True, fill=TD, width=2)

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

        c.create_oval(31, 73, 41, 79, fill="#FFC2CD", outline="")
        c.create_oval(71, 73, 81, 79, fill="#FFC2CD", outline="")
        for cx in (43, 69):
            c.create_oval(cx - 11.5, 50.5, cx + 11.5, 73.5, outline="#4B5563", width=1.5, fill="")
            c.create_line(cx - 8, 55, cx - 5, 52.5, fill="white", width=1.5)
        self._line([(54.5, 59), (57.5, 59)], fill="#4B5563", width=1.5)
        self._line([(31.5, 57), (28, 55)], fill="#4B5563", width=1.5)
        self._line([(80.5, 57), (84, 55)], fill="#4B5563", width=1.5)
        self._line([(55.5, 74), (56.5, 76)], fill=self.SKIN_S, width=1.5)

        c.create_arc(49, 74, 63, 84, start=200, extent=140, style="arc",
                     outline=self.LIP, width=2, tags="mouth_smile")
        c.create_oval(50, 77, 62, 86, fill="#B03A48", outline=D, tags="mouth_open", state="hidden")
        c.create_oval(52, 82, 60, 86, fill="#E57A8A", outline="", tags="mouth_open", state="hidden")
        c.create_arc(47, 74, 65, 88, start=180, extent=180, style="chord", fill="#B03A48",
                     outline=D, tags="mouth_happy", state="hidden")

    def _show(self, tag, on):
        self.c.itemconfigure(tag, state="normal" if on else "hidden")

    def set_look(self, eyes, mouth):
        if eyes != self._eyes:
            for name in ("open", "blink", "happy"):
                self._show("eye_" + name, name == eyes)
            self._eyes = eyes
        if mouth != self._mouth:
            for name in ("smile", "open", "happy"):
                self._show("mouth_" + name, name == mouth)
            self._mouth = mouth

    def tick(self, speaking, happy, now=None):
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


# ====================== TEACHER BRAIN ======================
class MikuBrain:
    SYSTEM_PROMPT = (
        "You are Miku-sensei, a cheerful, encouraging and clever virtual sign-language teacher inspired "
        "by the vocaloid character Hatsune Miku (teal twin-tails, loves music and leeks). You teach the "
        "ASL fingerspelling alphabet (A-Z) plus a few static hand-shape signs (I LOVE YOU, THUMBS UP, numbers) inside a desktop app that checks the "
        "student's hand shape through a webcam. Reply in 1 to 3 short sentences of plain text - no "
        "markdown and no emojis, because your reply is read aloud. Be warm, playful, clear and "
        "accurate; give concrete finger-position advice and point out look-alike letters when useful. "
        "If you are not sure how a sign is made, say so instead of guessing. "
        "You can control the app: when the student asks to move to a sign or practise something, end "
        "your reply with exactly one tag - [[goto:K]] (any letter, or a sign name such as I LOVE YOU, THUMBS UP, THUMBS DOWN, THREE, FOUR, FIVE, SEVEN, EIGHT), [[next]] "
        "or [[prev]] - and never mention or read the tag aloud. {context}"
    )

    def __init__(self, memory_file=MEMORY_FILE):
        self.memory_file = memory_file
        self.api_key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
        self.history = []
        self.stats = {}
        self.learned = set()
        self._hint_level = {}
        self._dirty = False
        self._lock = threading.Lock()
        self._save_lock = threading.Lock()
        self._load()
        self.mode_text = (
            "Chat: Claude-powered (online)"
            if self.api_key
            else "Chat: basic mode - set ANTHROPIC_API_KEY for free conversation"
        )

    def _load(self):
        try:
            with open(self.memory_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            for sign, st in data.get("stats", {}).items():
                if sign in SIGN_GUIDE and isinstance(st, dict):
                    self.stats[sign] = {
                        "ok": int(st.get("ok", 0)),
                        "struggle": float(st.get("struggle", 0.0)),
                        "hints": int(st.get("hints", 0)),
                    }
            self.learned = {s for s in data.get("learned", []) if s in SIGN_GUIDE}
        except (OSError, ValueError, TypeError, AttributeError):
            pass

    def save(self):
        with self._lock:
            if not self._dirty:
                return
            payload = {
                "stats": {k: dict(v) for k, v in self.stats.items()},
                "learned": sorted(self.learned),
            }
            self._dirty = False
        with self._save_lock:
            try:
                tmp = self.memory_file + ".tmp"
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump(payload, f, indent=1)
                os.replace(tmp, self.memory_file)
            except OSError:
                with self._lock:
                    self._dirty = True

    def save_async(self):
        """Offload SD-card JSON persistence so the Tkinter UI thread never stalls."""
        if self._dirty:
            threading.Thread(target=self.save, daemon=True).start()

    def _st(self, sign):
        return self.stats.setdefault(sign, {"ok": 0, "struggle": 0.0, "hints": 0})

    def add_struggle(self, sign, seconds):
        with self._lock:
            self._st(sign)["struggle"] += seconds
            self._dirty = True

    def reset_hints(self, sign):
        self._hint_level[sign] = 0

    def mark_learned(self, sign):
        with self._lock:
            self.learned.add(sign)
            self._dirty = True
        self.save_async()

    def is_hard(self, sign):
        s = self.stats.get(sign)
        return bool(s) and (s["hints"] >= 3 or s["struggle"] >= 25)

    def weak_signs(self, n=3):
        scored = []
        with self._lock:
            items = list(self.stats.items())
            learned = set(self.learned)
        for sign, s in items:
            score = s["hints"] * 5 + s["struggle"]
            if score >= 8 and (sign not in learned or score >= 30):
                scored.append((score, sign))
        scored.sort(reverse=True)
        return [sign for _, sign in scored[:n]]

    def pick_quiz(self, avoid=None):
        pool = [s for s in ALPHABET if s != avoid]
        weights = [
            1.0 + (0 if s in self.learned else 2) + min(self.stats.get(s, {}).get("hints", 0), 5)
            for s in pool
        ]
        return random.choices(pool, weights)[0]

    def report(self):
        n, total = len(self.learned), len(ALPHABET)
        if n == 0 and not self.stats:
            return "We're just getting started! Show me your first sign and I'll cheer you on."
        parts = [f"You've learned {n} of {total} signs."]
        if n >= total:
            parts.append("That's everything! Amazing!")
        weak = self.weak_signs()
        parts.append(
            f"The trickiest for you so far: {_list_names(weak)}."
            if weak else "Keep going, you're doing great!"
        )
        return " ".join(parts)

    def intro(self, sign):
        opener = random.choice(["Let's try", "Next up is", "Now let's practise"])
        text = f"{opener} {_spoken_name(sign)}. {SIGN_GUIDE.get(sign, '')}"
        if self.is_hard(sign) and sign not in self.learned:
            text += " This one gave you trouble before, so take your time."
        return text

    def greeting(self, sign):
        start = f"Let's continue with {_spoken_name(sign)}. {SIGN_GUIDE.get(sign, '')}"
        if not (self.learned or self.stats):
            return (
                "Hi hi! I'm Miku-sensei \u266a Show your hand to the camera and copy the sign on the "
                f"screen. Let's start with {_spoken_name(sign)}. {SIGN_GUIDE.get(sign, '')}"
            )
        hello = "Welcome back!"
        if self.learned:
            hello += f" You've learned {len(self.learned)} signs so far."
        weak = self.weak_signs(1)
        if weak:
            hello += f" {_short_name(weak[0])} was tricky last time, so we'll practise it soon."
        return f"{hello} \u266a {start}"

    def success(self, sign):
        with self._lock:
            s = self._st(sign)
            hard, first = self.is_hard(sign), s["ok"] == 0
            s["ok"] += 1
            self._hint_level[sign] = 0
            self._dirty = True
        self.save_async()
        n = _spoken_name(sign)
        if hard and first:
            return f"You did it! {sign} was a tricky one, but you stuck with it. I'm so proud of you! \u266a"
        if first:
            return random.choice([
                f"Great job! That's a perfect {sign}! \u266a",
                f"Yay! You nailed {n}! Press the green button when you're ready for the next one.",
            ])
        return random.choice([
            f"Wonderful! Your {sign} looks great! \u266a",
            f"Nice! You're getting really good at {n}.",
        ])

    def hint(self, sign, msg):
        level = self._hint_level.get(sign, 0)
        self._hint_level[sign] = level + 1
        with self._lock:
            self._st(sign)["hints"] += 1
            self._dirty = True
        msg = msg.rstrip(".!")
        tip = LETTER_TIPS.get(sign)
        other = LOOKALIKE.get(sign)
        diff = DIFFS.get(frozenset((sign, other))) if other else None
        if level == 1 and tip:
            return f"Here's a tip: {tip}"
        if level == 2 and diff:
            return f"It's easy to mix up {sign} and {other}. {diff}"
        if level == 3:
            return ("Try holding your hand a little farther from the camera, in good light, "
                    "with a plain background behind it.")
        if level >= 4:
            self._hint_level[sign] = 1
            return "This one is tricky! Say 'next' to skip it and come back later, or try again slowly."
        return random.choice([f"Almost there! {msg}.", f"Try this: {msg}.", f"Don't give up! {msg}."])

    def no_hand(self):
        return random.choice([
            "I can't see your hand. Move it into the camera view with your palm facing me.",
            "Where did your hand go? Hold it up where the camera can see it!",
        ])

    def learned_line(self, n, total):
        if n >= total:
            return "You learned every sign! You're amazing! \u266a "
        if n % 5 == 0:
            return f"That's {n} signs learned! Keep it up! "
        return random.choice(["Nice work! ", "Yay! ", "Great! "])

    def answer(self, question, sign):
        if self.api_key:
            try:
                text, action = self._ask_claude(question, sign)
                if text:
                    self.mode_text = "Chat: Claude-powered (online)"
                    return text, action
            except Exception:
                self.mode_text = "Chat: online request failed - using basic answers"
        return self._offline_answer(question, sign)

    def _context(self, sign):
        learned = ", ".join(sorted(self.learned)) or "none yet"
        weak = _list_names(self.weak_signs()) or "none yet"
        return (
            f"The student is currently practising {_spoken_name(sign)}: {SIGN_GUIDE.get(sign, '')} "
            f"{LETTER_TIPS.get(sign, '')} Signs they have learned: {learned}. "
            f"Trickiest for them: {weak}."
        )

    @staticmethod
    def _extract_action(text):
        action = None
        for m in re.finditer(r"\[\[\s*(goto\s*:\s*[A-Za-z _']+|next|prev)\s*\]\]", text, re.I):
            tag = m.group(1).lower().strip()
            if tag == "next":
                action = ("next",)
            elif tag == "prev":
                action = ("prev",)
            else:
                target = tag.split(":", 1)[1].strip().replace("_", " ").upper()
                if target in SIGN_GUIDE:
                    action = ("goto", target)
        return re.sub(r"\[\[.*?\]\]", "", text).strip(), action

    def _ask_claude(self, question, sign):
        body = json.dumps({
            "model": TEACHER_MODEL,
            "max_tokens": 250,
            "system": self.SYSTEM_PROMPT.format(context=self._context(sign)),
            "messages": self.history[-8:] + [{"role": "user", "content": question}],
        }).encode("utf-8")
        req = urllib.request.Request(
            "https://api.anthropic.com/v1/messages",
            data=body,
            headers={
                "content-type": "application/json",
                "x-api-key": self.api_key,
                "anthropic-version": "2023-06-01",
            },
        )
        with urllib.request.urlopen(req, timeout=25) as resp:
            data = json.load(resp)
        raw = "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text").strip()
        text, action = self._extract_action(raw)
        if text:
            self.history += [{"role": "user", "content": question}, {"role": "assistant", "content": text}]
            self.history = self.history[-8:]
        return text, action

    @staticmethod
    def _find_sign(q, words, current):
        joined = " ".join(words)
        if any(w in words for w in ("sign", "signing", "say", "show")):
            for name in sorted((k for k in SIGN_GUIDE if len(k) > 1), key=len, reverse=True):
                if name.lower() in joined:
                    return name
        m = re.search(r"\b(?:letter|sign|signing)\s+(?:the\s+)?(?:letter\s+)?([a-z])\b", q)
        if m:
            return m.group(1).upper()
        for w in words:
            if len(w) == 1 and w not in ("a", "i"):
                return w.upper()
        if any(w in words for w in ("this", "current", "now", "hint", "help", "stuck")):
            return current
        return None

    _SPELL_SKIP = {
        "my", "name", "the", "word", "a", "out", "is", "as", "it", "this", "that", "your",
        "please", "for", "me", "can", "you", "how", "do", "i", "to", "with", "us",
    }

    def _offline_answer(self, question, sign):
        q = question.lower().strip()
        words = re.findall(r"[a-z']+", q)

        if re.fullmatch(r"(?:please\s+)?(?:repeat(?: that)?|say (?:that |it )?again|again|what did you say)\s*[?.!]*", q):
            return "", ("repeat",)
        if len(words) <= 4 and any(w in words for w in ("next", "skip")):
            return "Okay, moving on!", ("next",)
        if len(words) <= 4 and any(w in words for w in ("previous", "back")):
            return "Okay, going back!", ("prev",)
        if re.search(r"\b(quiz|test me|surprise me|random)\b", q):
            pick = self.pick_quiz(avoid=sign)
            return f"Quiz time! Show me {_spoken_name(pick)}.", ("goto", pick)
        m = re.search(
            r"\b(?:go to|jump to|show me|let'?s do|lets do|let'?s try|practi[cs]e|try|teach me|switch to)"
            r"\s+(?:the\s+)?(?:letter\s+|sign\s+)?([a-z' ]+?)(?:\s+please)?\s*[?.!]*$", q
        )
        if m and m.group(1).strip().upper() in SIGN_GUIDE:
            return "Okay!", ("goto", m.group(1).strip().upper())

        if re.search(r"\b(progress|how am i doing|how many|my score|my stats|how far)\b", q):
            return self.report(), None
        if (re.search(r"\b(hardest|tricky|difficult|weak|struggl\w*|trouble|worst)\b", q)
                or (re.search(r"\b(practi[cs]e|work on|review)\b", q) and re.search(r"\b(what|which|should)\b", q))):
            weak = self.weak_signs()
            if weak:
                return f"I'd work on {_list_names(weak)}. Say go to {_short_name(weak[0])} and we'll start!", None
            todo = [s for s in ALPHABET if s not in self.learned]
            if todo:
                return f"You're doing well! How about {_spoken_name(todo[0])} next?", None
            return "You've learned everything! Say quiz me to test yourself.", None

        if re.search(r"\b(differ|difference|different|vs|versus|between|confus\w*|mix(?:ed)? up|same as|compare)\b", q):
            letters = []
            for w in words:
                if len(w) == 1 and w not in letters:
                    letters.append(w)
            if len(letters) > 2:
                cleaned = [x for x in letters if x not in ("a", "i")]
                letters = cleaned if len(cleaned) >= 2 else [x for x in letters if x != "i"]
            if len(letters) >= 2:
                a, b = letters[0].upper(), letters[1].upper()
                diff = DIFFS.get(frozenset((a, b)))
                if diff:
                    return f"{a} and {b}: {diff}", None
                return f"{a}: {SIGN_GUIDE[a]} {b}: {SIGN_GUIDE[b]}", None

        m = re.search(r"\bspell(?:ing)?\b(.*)$", q)
        if m:
            tokens = [t for t in re.findall(r"[a-z]+", m.group(1)) if t not in self._SPELL_SKIP]
            word = tokens[-1] if tokens else ""
            if 2 <= len(word) <= 12:
                spelled = ", ".join(word.upper())
                letters = list(dict.fromkeys(word.upper()))
                return (
                    f"To spell {word}, sign {spelled}. Let's practise them one at a time, "
                    f"starting with {letters[0]}."
                ), ("queue", letters)
            return "Tell me the word, like: spell Miku. Then we can practise each letter together.", None

        if any(p in q for p in ("who are you", "your name", "what are you")):
            return ("I'm Miku-sensei, your sign language teacher! I watch your hand through the camera, "
                    "remember what's tricky for you, and help you practise."), None
        if any(w in words for w in ("tip", "tips", "camera", "light", "lighting", "detect", "detected",
                                    "track", "tracking", "recognise", "recognize")):
            return ("Keep your whole hand in the frame with your palm toward the camera, use a plain "
                    "background and good light, and hold the shape steady."), None
        target = self._find_sign(q, words, sign)
        if target and target in SIGN_GUIDE:
            tip = LETTER_TIPS.get(target, "")
            return f"For {_spoken_name(target)}: {SIGN_GUIDE[target]} {tip}".strip(), None
        if "thank" in q:
            return "You're welcome! Let's keep practising!", None
        if words and words[0] in ("hi", "hello", "hey"):
            return "Hi hi! Ask me how to make any letter, like: how do I sign K?", None
        return ("I can explain any letter, compare look-alike signs, quiz you, or help you spell a word. "
                "Try: how do I sign K?"), None


# ====================== LIGHTWEIGHT VOICE ENGINE ======================
def _read_fish_key():
    key = os.environ.get("FISH_API_KEY", "").strip()
    if key:
        return key
    try:
        with open(os.path.join(BASE_DIR, "fish_api_key.txt"), "r", encoding="utf-8") as f:
            return f.readline().strip()
    except OSError:
        return ""


def clean_for_speech(text):
    text = re.sub(r"[\u266a\u266b\u2661\u2726\u2727\u2605\u2606\u2713\u2192\u2190~]", " ", text)
    text = text.replace(" + ", " and ").replace(" - ", ", ").replace("\u2014", ", ").replace("\u2013", " to ")
    return re.sub(r"\s+", " ", text).strip()


def _pitch_up_wav(src, dst, factor):
    with wave.open(src, "rb") as w:
        params = w.getparams()
        raw = w.readframes(w.getnframes())
    if params.sampwidth != 2 or abs(factor - 1.0) < 1e-3:
        shutil.copyfile(src, dst)
        return
    data = np.frombuffer(raw, dtype=np.int16).astype(np.float32).reshape(-1, params.nchannels)
    idx = np.arange(0, data.shape[0] - 1, factor)
    src_x = np.arange(data.shape[0])
    out = np.stack([np.interp(idx, src_x, data[:, c]) for c in range(params.nchannels)], axis=1)
    out = np.clip(out, -32768, 32767).astype(np.int16)
    with wave.open(dst, "wb") as w:
        w.setparams(params)
        w.writeframes(out.tobytes())


class MikuVoice:
    """Zero-pygame background speech engine.

    Playback: native PipeWire/PulseAudio/ALSA/ffplay/mpg123 subprocess on Linux,
    winsound/MCI on Windows.
    TTS order: custom clip -> Fish Audio -> edge-tts -> Windows SAPI -> espeak-ng -> pyttsx3.
    """

    def __init__(self):
        self.enabled = True
        self.speaking = False
        self.status = "Voice: starting..."
        self.last_error = ""
        self._q = queue.Queue()
        self._stop = threading.Event()
        self._proc_lock = threading.Lock()
        self._proc = None
        self._tmp = tempfile.mkdtemp(prefix="miku_voice_")

        self._wav_cmd = None
        self._mp3_cmd = None
        self._winsound = None
        self._edge = None
        self._espeak = shutil.which("espeak-ng") or shutil.which("espeak")
        self._pyttsx3 = None
        self._edge_down_until = 0.0
        self._fish_key = _read_fish_key()
        self._fish_down_until = 0.0
        self._fish_err = ""

        self._thread = threading.Thread(target=self._worker, name="miku-voice", daemon=True)
        self._thread.start()

    def say(self, text, key=None, interrupt=False):
        text = clean_for_speech(text)
        if not text or not self.enabled:
            return
        if interrupt:
            self.stop()
        elif self._q.qsize() >= 2:
            return
        self._q.put((text, key))

    def stop(self):
        self._drain()
        self._stop.set()
        with self._proc_lock:
            if self._proc is not None:
                try:
                    self._proc.terminate()
                except Exception:
                    pass
        if self._winsound:
            try:
                self._winsound.PlaySound(None, self._winsound.SND_PURGE)
            except Exception:
                pass

    def shutdown(self):
        self.stop()
        self._q.put(None)
        if self._thread.is_alive():
            self._thread.join(timeout=1.5)
        shutil.rmtree(self._tmp, ignore_errors=True)

    def _log(self, message):
        self.last_error = message
        print("[Miku voice]", message, file=sys.stderr)

    def _drain(self):
        try:
            while True:
                self._q.get_nowait()
        except queue.Empty:
            pass

    def _detect_linux_players(self):
        # WAV players (PipeWire -> PulseAudio -> ALSA -> ffplay)
        for cmd in (["pw-play"], ["paplay"], ["aplay", "-q"],
                    ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet"]):
            if shutil.which(cmd[0]):
                self._wav_cmd = cmd
                break
        # MP3 players (mpg123 -> ffplay -> pw-play)
        for cmd in (["mpg123", "-q"],
                    ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet"],
                    ["pw-play"]):
            if shutil.which(cmd[0]):
                self._mp3_cmd = cmd
                break

    def _init_backends(self):
        if sys.platform == "win32":
            try:
                import winsound
                self._winsound = winsound
            except Exception as e:
                self._log(f"winsound unavailable: {e!r}")
        else:
            self._detect_linux_players()

        try:
            self._edge = __import__("edge_tts")
        except Exception:
            pass
        if not self._espeak and sys.platform != "win32":
            try:
                self._pyttsx3 = __import__("pyttsx3")
            except Exception:
                pass

        has_mp3 = bool(self._mp3_cmd)
        has_wav = bool(self._wav_cmd or self._winsound)
        if self._edge and has_mp3:
            base = "Voice: Miku-style (online)"
        elif has_wav and (self._winsound or self._espeak or self._pyttsx3):
            base = "Voice: Miku-style (offline)"
        else:
            base = "Voice off - install espeak-ng or mpg123 + edge-tts"

        if self._fish_key and has_mp3:
            self.status = "Voice: custom voice (Fish Audio)"
        else:
            self.status = base + self._backup_note()

    def _worker(self):
        self._init_backends()
        while True:
            item = self._q.get()
            if item is None:
                return
            text, key = item
            if not self.enabled:
                continue
            self._stop.clear()
            try:
                self._speak(text, key)
            except Exception as e:
                self._log(f"could not speak: {e!r}")
                self.status = f"Voice error: {str(e)[:60]}"

    def _speak(self, text, key):
        clip = self._find_clip(key)
        if clip:
            self._play(clip)
            return

        if self._fish_key and self._mp3_cmd and time.time() >= self._fish_down_until:
            try:
                path = self._fish_cached(text)
                self.status = "Voice: custom voice (Fish Audio)"
                self._play(path)
                return
            except Exception as e:
                self._fish_down_until = time.time() + 60
                self._fish_err = str(e)[:80]
                self._log(f"custom voice failed, using backup: {e!r}")

        if self._edge and self._mp3_cmd and time.time() >= self._edge_down_until:
            try:
                path = self._cached(text, "edge", ".mp3", self._synth_edge)
                self.status = "Voice: Miku-style (online)" + self._backup_note()
                self._play(path)
                return
            except Exception as e:
                self._edge_down_until = time.time() + 60
                self._log(f"online voice failed, using offline: {e!r}")

        if self._espeak and self._wav_cmd:
            path = self._cached(text, "espeak", ".wav", self._synth_espeak)
            self.status = "Voice: Miku-style (offline)" + self._backup_note()
            self._play(path)
            return

        if self._winsound:
            path = self._cached(text, "win", ".wav", self._synth_windows)
            self.status = "Voice: Miku-style (offline)" + self._backup_note()
            self._play(path)
            return

        if self._pyttsx3 and self._wav_cmd:
            path = self._cached(text, "offline", ".wav", self._synth_offline)
            self.status = "Voice: Miku-style (offline)" + self._backup_note()
            self._play(path)
            return

    def _backup_note(self):
        if not self._fish_key:
            return " | set FISH_API_KEY for the custom voice"
        if time.time() < self._fish_down_until and self._fish_err:
            return f" | custom voice failed: {self._fish_err}"
        return ""

    @staticmethod
    def _find_clip(key):
        if not key:
            return None
        for ext in (".wav", ".mp3"):
            p = os.path.join(CLIP_DIR, key + ext)
            if os.path.exists(p):
                return p
        return None

    def _cached(self, text, tag, ext, synth):
        name = hashlib.md5((tag + text).encode("utf-8")).hexdigest() + ext
        path = os.path.join(self._tmp, name)
        if not os.path.exists(path):
            synth(text, path)
        return path

    def _fish_cached(self, text):
        cache_dir = CACHE_DIR
        try:
            os.makedirs(cache_dir, exist_ok=True)
        except OSError:
            cache_dir = self._tmp
        name = hashlib.md5(f"{FISH_VOICE_ID}|{FISH_MODEL}|{text}".encode("utf-8")).hexdigest() + ".mp3"
        path = os.path.join(cache_dir, name)
        if os.path.exists(path) and os.path.getsize(path) > 500:
            return path
        self._synth_fish(text, path)
        if cache_dir == CACHE_DIR:
            try:
                files = sorted(
                    (os.path.join(cache_dir, f) for f in os.listdir(cache_dir) if f.endswith(".mp3")),
                    key=os.path.getmtime,
                )
                for old in files[:-CACHE_MAX_FILES]:
                    os.remove(old)
            except OSError:
                pass
        return path

    def _synth_fish(self, text, path):
        body = json.dumps({"text": text, "reference_id": FISH_VOICE_ID, "format": "mp3"}).encode("utf-8")
        req = urllib.request.Request(
            FISH_API_URL,
            data=body,
            headers={
                "Authorization": f"Bearer {self._fish_key}",
                "Content-Type": "application/json",
                "model": FISH_MODEL,
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                audio = resp.read()
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "ignore").strip().replace("\n", " ")[:100]
            raise RuntimeError(f"Fish Audio error {e.code}: {detail}") from e
        if len(audio) < 500:
            raise RuntimeError("Fish Audio returned no audio")
        with open(path + ".part", "wb") as f:
            f.write(audio)
        os.replace(path + ".part", path)

    def _synth_edge(self, text, path):
        import asyncio

        async def run():
            comm = self._edge.Communicate(text, EDGE_VOICE, rate=EDGE_RATE, pitch=EDGE_PITCH)
            await comm.save(path)

        asyncio.run(run())
        if not os.path.exists(path) or os.path.getsize(path) < 200:
            raise RuntimeError("online voice returned no audio")

    def _synth_espeak(self, text, path):
        raw = path + ".raw.wav"
        speed = int(160 / OFFLINE_PITCH_FACTOR)
        subprocess.run(
            [self._espeak, "-v", "en+f3", "-s", str(speed), "-w", raw, text],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15,
        )
        try:
            _pitch_up_wav(raw, path, OFFLINE_PITCH_FACTOR)
        except Exception:
            shutil.copyfile(raw, path)
        try:
            os.remove(raw)
        except OSError:
            pass

    def _synth_windows(self, text, path):
        script = os.path.join(self._tmp, "speak.ps1")
        if not os.path.exists(script):
            with open(script, "w", encoding="ascii") as f:
                f.write(
                    "param([int]$Rate,[string]$OutFile,[string]$TextFile)\r\n"
                    "Add-Type -AssemblyName System.Speech\r\n"
                    "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer\r\n"
                    "$s.Rate = $Rate; $s.SetOutputToWaveFile($OutFile)\r\n"
                    "$s.Speak([System.IO.File]::ReadAllText($TextFile,[System.Text.Encoding]::UTF8))\r\n"
                    "$s.Dispose()\r\n"
                )
        txt, raw = path + ".txt", path + ".raw.wav"
        with open(txt, "w", encoding="utf-8") as f:
            f.write(text)
        rate = max(-10, min(10, round(-math.log(OFFLINE_PITCH_FACTOR) / math.log(1.1))))
        subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", script, str(rate), raw, txt],
            capture_output=True, timeout=40, creationflags=0x08000000,
        )
        try:
            _pitch_up_wav(raw, path, OFFLINE_PITCH_FACTOR)
        except Exception:
            shutil.copyfile(raw, path)
        for p in (raw, txt):
            try:
                os.remove(p)
            except OSError:
                pass

    def _synth_offline(self, text, path):
        raw = path + ".raw.wav"
        engine = self._pyttsx3.init()
        try:
            engine.setProperty("rate", int(165 / OFFLINE_PITCH_FACTOR))
            engine.save_to_file(text, raw)
            engine.runAndWait()
        finally:
            try:
                engine.stop()
            except Exception:
                pass
        try:
            _pitch_up_wav(raw, path, OFFLINE_PITCH_FACTOR)
        except Exception:
            shutil.copyfile(raw, path)
        try:
            os.remove(raw)
        except OSError:
            pass

    def _play(self, path):
        if self._stop.is_set():
            return
        self.speaking = True
        try:
            is_mp3 = path.lower().endswith(".mp3")
            if not is_mp3 and self._winsound:
                self._winsound.PlaySound(path, self._winsound.SND_FILENAME)
                return

            cmd = self._mp3_cmd if is_mp3 else self._wav_cmd
            if not cmd:
                return
            with self._proc_lock:
                if self._stop.is_set():
                    return
                self._proc = subprocess.Popen(
                    cmd + [path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
                )
            while self._proc.poll() is None:
                if self._stop.is_set():
                    self._proc.terminate()
                    break
                time.sleep(0.04)
            try:
                self._proc.wait(timeout=1.0)
            except subprocess.TimeoutExpired:
                self._proc.kill()
        finally:
            with self._proc_lock:
                self._proc = None
            self.speaking = False
