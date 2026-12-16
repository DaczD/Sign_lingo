"""
brain.py - Miku-sensei's brain: personality, lesson lines, progress memory and question answering.
"""
import json
import os
import random
import re
import urllib.request
from config import MEMORY_FILE, TEACHER_MODEL
from signs import ALPHABET, DIFFS, LETTER_TIPS, LOOKALIKE, SIGN_GUIDE, _list_names, _short_name, _spoken_name


class MikuBrain:
    """The teacher: personality, lesson lines, memory of how you're doing, and question answering."""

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
        self.stats = {}          # sign -> {"ok": n, "struggle": seconds, "hints": n}
        self.learned = set()
        self._hint_level = {}
        self._dirty = False
        self._load()
        self.mode_text = ("Chat: Claude-powered (online)" if self.api_key
                          else "Chat: basic mode - set ANTHROPIC_API_KEY for free conversation")

    # ---- memory (kept in miku_memory.json next to the script) ----
    def _load(self):
        try:
            with open(self.memory_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            for sign, st in data.get("stats", {}).items():
                if sign in SIGN_GUIDE and isinstance(st, dict):
                    self.stats[sign] = {"ok": int(st.get("ok", 0)),
                                        "struggle": float(st.get("struggle", 0.0)),
                                        "hints": int(st.get("hints", 0))}
            self.learned = {s for s in data.get("learned", []) if s in SIGN_GUIDE}
        except (OSError, ValueError, TypeError, AttributeError):
            pass

    def save(self):
        if not self._dirty:
            return
        try:
            tmp = self.memory_file + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"stats": self.stats, "learned": sorted(self.learned)}, f, indent=1)
            os.replace(tmp, self.memory_file)
            self._dirty = False
        except OSError:
            pass

    def _st(self, sign):
        return self.stats.setdefault(sign, {"ok": 0, "struggle": 0.0, "hints": 0})

    def add_struggle(self, sign, seconds):
        self._st(sign)["struggle"] += seconds
        self._dirty = True

    def reset_hints(self, sign):
        self._hint_level[sign] = 0

    def mark_learned(self, sign):
        self.learned.add(sign)
        self._dirty = True
        self.save()

    def is_hard(self, sign):
        s = self.stats.get(sign)
        return bool(s) and (s["hints"] >= 3 or s["struggle"] >= 25)

    def weak_signs(self, n=3):
        scored = []
        for sign, s in self.stats.items():
            score = s["hints"] * 5 + s["struggle"]
            if score >= 8 and (sign not in self.learned or score >= 30):
                scored.append((score, sign))
        scored.sort(reverse=True)
        return [sign for _, sign in scored[:n]]

    def pick_quiz(self, avoid=None):
        pool = [s for s in ALPHABET if s != avoid]
        weights = [1.0 + (0 if s in self.learned else 2) + min(self.stats.get(s, {}).get("hints", 0), 5)
                   for s in pool]
        return random.choices(pool, weights)[0]

    def report(self):
        n, total = len(self.learned), len(ALPHABET)
        if n == 0 and not self.stats:
            return "We're just getting started! Show me your first sign and I'll cheer you on."
        parts = [f"You've learned {n} of {total} signs."]
        if n >= total:
            parts.append("That's everything! Amazing!")
        weak = self.weak_signs()
        parts.append(f"The trickiest for you so far: {_list_names(weak)}." if weak
                     else "Keep going, you're doing great!")
        return " ".join(parts)

    # ---- lesson lines ----
    def intro(self, sign):
        opener = random.choice(["Let's try", "Next up is", "Now let's practise"])
        text = f"{opener} {_spoken_name(sign)}. {SIGN_GUIDE.get(sign, '')}"
        if self.is_hard(sign) and sign not in self.learned:
            text += " This one gave you trouble before, so take your time."
        return text

    def greeting(self, sign):
        start = f"Let's continue with {_spoken_name(sign)}. {SIGN_GUIDE.get(sign, '')}"
        if not (self.learned or self.stats):
            return ("Hi hi! I'm Miku-sensei ♪ Show your hand to the camera and copy the sign on the "
                    f"screen. Let's start with {_spoken_name(sign)}. {SIGN_GUIDE.get(sign, '')}")
        hello = "Welcome back!"
        if self.learned:
            hello += f" You've learned {len(self.learned)} signs so far."
        weak = self.weak_signs(1)
        if weak:
            hello += f" {_short_name(weak[0])} was tricky last time, so we'll practise it soon."
        return f"{hello} ♪ {start}"

    def success(self, sign):
        s = self._st(sign)
        hard, first = self.is_hard(sign), s["ok"] == 0
        s["ok"] += 1
        self._hint_level[sign] = 0
        self._dirty = True
        self.save()
        n = _spoken_name(sign)
        if hard and first:
            return f"You did it! {sign} was a tricky one, but you stuck with it. I'm so proud of you! ♪"
        if first:
            return random.choice([
                f"Great job! That's a perfect {sign}! ♪",
                f"Yay! You nailed {n}! Press the green button when you're ready for the next one.",
            ])
        return random.choice([
            f"Wonderful! Your {sign} looks great! ♪",
            f"Nice! You're getting really good at {n}.",
        ])

    def hint(self, sign, msg):
        """Coaching gets more specific each time the student is still stuck."""
        level = self._hint_level.get(sign, 0)
        self._hint_level[sign] = level + 1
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
            return "You learned every sign! You're amazing! ♪ "
        if n % 5 == 0:
            return f"That's {n} signs learned! Keep it up! "
        return random.choice(["Nice work! ", "Yay! ", "Great! "])

    # ---- questions: returns (text, action) ----
    # action is None, ("goto", sign), ("next",), ("prev",), ("queue", [signs]) or ("repeat",)
    def answer(self, question, sign):
        """May take a while (network) - call from a worker thread."""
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
        return (f"The student is currently practising {_spoken_name(sign)}: {SIGN_GUIDE.get(sign, '')} "
                f"{LETTER_TIPS.get(sign, '')} Signs they have learned: {learned}. "
                f"Trickiest for them: {weak}.")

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
            "https://api.anthropic.com/v1/messages", data=body,
            headers={"content-type": "application/json", "x-api-key": self.api_key,
                     "anthropic-version": "2023-06-01"})
        with urllib.request.urlopen(req, timeout=25) as resp:
            data = json.load(resp)
        raw = "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text").strip()
        text, action = self._extract_action(raw)
        if text:
            self.history += [{"role": "user", "content": question},
                             {"role": "assistant", "content": text}]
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

    _SPELL_SKIP = {"my", "name", "the", "word", "a", "out", "is", "as", "it", "this", "that", "your",
                   "please", "for", "me", "can", "you", "how", "do", "i", "to", "with", "us"}

    def _offline_answer(self, question, sign):
        q = question.lower().strip()
        words = re.findall(r"[a-z']+", q)

        # --- quick commands ---
        if re.fullmatch(r"(?:please\s+)?(?:repeat(?: that)?|say (?:that |it )?again|again|what did you say)\s*[?.!]*", q):
            return "", ("repeat",)
        if len(words) <= 4 and any(w in words for w in ("next", "skip")):
            return "Okay, moving on!", ("next",)
        if len(words) <= 4 and any(w in words for w in ("previous", "back")):
            return "Okay, going back!", ("prev",)
        if re.search(r"\b(quiz|test me|surprise me|random)\b", q):
            pick = self.pick_quiz(avoid=sign)
            return f"Quiz time! Show me {_spoken_name(pick)}.", ("goto", pick)
        m = re.search(r"\b(?:go to|jump to|show me|let'?s do|lets do|let'?s try|practi[cs]e|try|teach me|switch to)"
                      r"\s+(?:the\s+)?(?:letter\s+|sign\s+)?([a-z' ]+?)(?:\s+please)?\s*[?.!]*$", q)
        if m and m.group(1).strip().upper() in SIGN_GUIDE:
            target = m.group(1).strip().upper()
            return "Okay!", ("goto", target)

        # --- progress and recommendations ---
        if re.search(r"\b(progress|how am i doing|how many|my score|my stats|how far)\b", q):
            return self.report(), None
        if (re.search(r"\b(hardest|tricky|difficult|weak|struggl\w*|trouble|worst)\b", q)
                or (re.search(r"\b(practi[cs]e|work on|review)\b", q) and re.search(r"\b(what|which|should)\b", q))):
            weak = self.weak_signs()
            if weak:
                return (f"I'd work on {_list_names(weak)}. Say go to {_short_name(weak[0])} "
                        "and we'll start!"), None
            todo = [s for s in ALPHABET if s not in self.learned]
            if todo:
                return f"You're doing well! How about {_spoken_name(todo[0])} next?", None
            return "You've learned everything! Say quiz me to test yourself.", None

        # --- look-alike letters ---
        if re.search(r"\b(differ|difference|different|vs|versus|between|confus\w*|mix(?:ed)? up|same as|compare)\b", q):
            letters = []
            for w in words:
                if len(w) == 1 and w not in letters:
                    letters.append(w)
            if len(letters) > 2:                       # "I" (me) and "a" (the article) are noise
                cleaned = [x for x in letters if x not in ("a", "i")]
                letters = cleaned if len(cleaned) >= 2 else [x for x in letters if x != "i"]
            if len(letters) >= 2:
                a, b = letters[0].upper(), letters[1].upper()
                diff = DIFFS.get(frozenset((a, b)))
                if diff:
                    return f"{a} and {b}: {diff}", None
                return f"{a}: {SIGN_GUIDE[a]} {b}: {SIGN_GUIDE[b]}", None

        # --- fingerspell a word ---
        m = re.search(r"\bspell(?:ing)?\b(.*)$", q)
        if m:
            tokens = [t for t in re.findall(r"[a-z]+", m.group(1)) if t not in self._SPELL_SKIP]
            word = tokens[-1] if tokens else ""
            if 2 <= len(word) <= 12:
                spelled = ", ".join(word.upper())
                letters = list(dict.fromkeys(word.upper()))
                return (f"To spell {word}, sign {spelled}. Let's practise them one at a time, "
                        f"starting with {letters[0]}."), ("queue", letters)
            return "Tell me the word, like: spell Miku. Then we can practise each letter together.", None

        # --- who / tips / sign lookup / small talk ---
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
 