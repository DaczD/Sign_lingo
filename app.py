"""
app.py - The main window: camera loop, sign practice screen, progress and the teacher panel.
"""
import cv2  # type: ignore[reportMissingImports]
import os
import queue
import threading
import time
import tkinter as tk
import urllib.request
from PIL import Image  # type: ignore[reportMissingImports]
from PIL import ImageTk  # type: ignore[reportMissingImports]
from collections import deque
from tkinter import messagebox
from tkinter import ttk
try:
    import mediapipe as mp  # type: ignore[reportMissingImports]
except ImportError:
    mp = None
from config import (ASK_PLACEHOLDER, ASL_CHART_FILE, ASL_CHART_URL, BG, CARD, MUTED, PINK, PURPLE,
                    SCREEN_MODE, SIGN_PHOTO_SIZE, TEACHER_NAME, TEAL, WHITE)
from signs import ALPHABET, SIGN_GUIDE
from detection import MOTION_SIGNS, check_hand_shape
from voice import MikuVoice
from avatar import MikuAvatar
from sign_photos import load_sign_image, sign_caption
from brain import MikuBrain
from camera import Camera, CameraError
from tracker import HandTracker
from lite import get_profile
 
 
class SignTeacherApp:
    def __init__(self, window):
        self.window = window
        self.window.title("Sign Language Learning Application")
        self.window.configure(bg=BG)
 
        # Small screens (e.g. the 1024x600 Pi display) get a compact full-screen layout.
        sw, sh = self.window.winfo_screenwidth(), self.window.winfo_screenheight()
        if SCREEN_MODE == "auto":
            self.compact = sw < 1280 or sh < 720
        else:
            self.compact = SCREEN_MODE == "compact"
        if self.compact:
            self.window.geometry(f"{sw}x{sh}+0+0")
            self.window.minsize(800, 480)
            self.window.attributes("-fullscreen", True)          # Esc leaves full screen, F11 returns
            self.window.bind("<Escape>", lambda e: self.window.attributes("-fullscreen", False))
            self.window.bind("<F11>", lambda e: self.window.attributes("-fullscreen", True))
        else:
            self.window.geometry("1150x720")
            self.window.minsize(1000, 640)
        self.photo_size = 130 if self.compact else SIGN_PHOTO_SIZE
 
        self.profile = get_profile()          # lite settings on a Raspberry Pi
        self._frame_time = time.time()
        self._ref_cache = {}
        self._shown_seq = 0            # newest camera frame already drawn
        self._last_rseq = 0            # newest hand-tracking result already used
        self._detection_key = None     # cached result for (tracking result, selected sign)
        self._detection_result = (False, 0.0, "No hand detected")
        self._photo = None             # reused Tk image (avoids allocating one per frame)
        self._photo_size = None
        self._fb_shown = None          # last feedback text/colour put on the label
        self._pg_shown = -1.0          # last progress value put on the bar
 
        if mp is None:
            messagebox.showerror(
                "Missing dependency",
                "MediaPipe is required for hand tracking. Install it with: pip install mediapipe",
            )
            self.window.destroy()
            return
 
        self.mp_hands = mp.solutions.hands
        self.mp_draw = mp.solutions.drawing_utils
        self.hands = self.mp_hands.Hands(
            static_image_mode=False,
            max_num_hands=1,
            model_complexity=self.profile["model_complexity"],
            min_detection_confidence=0.65,
            min_tracking_confidence=0.5
        )
 
        self.current_sign = "A"
        self.feedback = "Show the sign to the camera"
        self.feedback_color = MUTED
        self.hold_start = None
        self.correct_hold_time = 1.1
        self.motion_hold_time = 0.3   # J and Z only need a short hold once the motion is seen
        self.tip_history = deque(maxlen=60)  # recent index/pinky fingertip positions
        self.progress = {s: 0 for s in ALPHABET}
 
        self.cap = Camera(fps=self.profile["camera_fps"])
        try:
            self.cap.open()
        except CameraError as exc:
            messagebox.showerror("Camera Error", str(exc))
            self.window.destroy()
            return
        print("Camera:", self.cap.name)
        self.cap.start()                                      # capture thread
        self.tracker = HandTracker(self.hands, self.cap, self.profile["infer_width"],
                                   self.profile["infer_fps"], self.profile["idle_fps"]).start()   # hand-tracking thread
 
        # Miku-sensei (teacher + voice)
        self.voice = MikuVoice()
        self.brain = MikuBrain()
        for s in self.brain.learned:          # remember what was learned in earlier sessions
            if s in self.progress:
                self.progress[s] = 1
        self._ui_queue = queue.Queue()
        self.happy_until = 0.0
        self._last_tick = 0.0
        self._last_save = time.time()
        self.practice_queue = []
        self.last_miku_text = ""
        self.wrong_since = None
        self.last_hint_time = 0.0
        self.no_hand_since = None
        self.last_nohand_time = 0.0
        self.last_success_time = 0.0
 
        self._build_gui()
        self._show_reference(self.current_sign)
        self.lbl_stats.config(text=f"Learned: {sum(self.progress.values())} / {len(ALPHABET)}")
        self._poll_ui()
        self._animate_miku()
        self.miku_say(self.brain.greeting(self.current_sign), key="greeting")
        self.update()
        self.window.protocol("WM_DELETE_WINDOW", self.on_close)
 
    def _build_gui(self):
        # Title
        title_frame = tk.Frame(self.window, bg=BG)
        title_frame.pack(fill="x", pady=(3, 2) if self.compact else (10, 5))
 
        tk.Label(title_frame, text="SIGN LANGUAGE LEARNING",
                 font=("Segoe UI", 14 if self.compact else 20, "bold"), fg=PINK, bg=BG).pack(side="left", padx=20)
 
        # Help button (top right)
        tk.Button(title_frame, text="ⓘ  Help Guide", font=("Segoe UI", 9 if self.compact else 11, "bold"),
                  bg=CARD, fg=PURPLE, activebackground=PURPLE, activeforeground="white",
                  relief="flat", cursor="hand2", padx=12, pady=1 if self.compact else 4,
                  command=self.open_guide).pack(side="right", padx=20)
 
        main = tk.Frame(self.window, bg=BG)
        main.pack(fill=tk.BOTH, expand=True, padx=8 if self.compact else 12, pady=2 if self.compact else 5)
 
        # ---- Camera side ----
        left = tk.Frame(main, bg=CARD)
        left.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 10))
 
        self._build_teacher_panel(left)   # packed at the bottom first so the video shrinks to fit
 
        camera_row = tk.Frame(left, bg=CARD)
        camera_row.pack(fill=tk.BOTH, expand=True)
        self._build_reference_card(camera_row)   # sign picture at the far left
 
        self.video_label = tk.Label(camera_row, bg="#0f0f1a")
        self.video_label.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=6, pady=6)
 
        # ---- Control side ----
        K = self.compact
        right = tk.Frame(main, bg=CARD, width=270 if K else 380)
        right.pack(side=tk.RIGHT, fill=tk.Y)
        right.pack_propagate(False)
 
        tk.Label(right, text="Now Learning", font=("Segoe UI", 11),
                 fg=MUTED, bg=CARD).pack(pady=(4, 0) if K else (18, 2))
 
        self.lbl_sign = tk.Label(right, text="A", font=("Segoe UI", 30 if K else 52, "bold"),
                                 fg="#00d4ff", bg=CARD)
        self.lbl_sign.pack()
 
        tk.Label(right, text="How to form it", font=("Segoe UI", 10, "bold"),
                 fg=MUTED, bg=CARD).pack(pady=(4, 2) if K else (12, 4))
 
        self.lbl_guide = tk.Label(right, text=SIGN_GUIDE["A"],
                                  font=("Segoe UI", 9 if K else 11), fg=WHITE, bg="#0f3460",
                                  wraplength=235 if K else 340, justify="left",
                                  padx=8 if K else 12, pady=4 if K else 10)
        self.lbl_guide.pack(fill=tk.X, padx=14)
 
        self.lbl_feedback = tk.Label(right, text="Show the sign to the camera",
                                     font=("Segoe UI", 11 if K else 14, "bold"),
                                     fg=MUTED, bg=CARD, pady=4 if K else 12,
                                     wraplength=250 if K else 0)
        self.lbl_feedback.pack()
 
        self.progress_var = tk.DoubleVar()
        ttk.Progressbar(right, variable=self.progress_var, maximum=100, length=230 if K else 300).pack(pady=2 if K else 4)
 
        btn_frame = tk.Frame(right, bg=CARD)
        btn_frame.pack(pady=4 if K else 14)
 
        tk.Button(btn_frame, text="← Previous", font=("Segoe UI", 9 if K else 11),
                  bg="#333355", fg="white", width=9 if K else 11,
                  command=self.prev_sign).grid(row=0, column=0, padx=6)
        tk.Button(btn_frame, text="Next →", font=("Segoe UI", 9 if K else 11),
                  bg="#00a8cc", fg="white", width=9 if K else 11,
                  command=self.next_sign).grid(row=0, column=1, padx=6)
 
        tk.Button(right, text="I got it! Mark as Learned", font=("Segoe UI", 9 if K else 11, "bold"),
                  bg="#00c853", fg="white", width=22 if K else 26,
                  command=self.mark_learned).pack(pady=3 if K else 6)
 
        tk.Label(right, text="Jump to letter / sign", font=("Segoe UI", 10),
                 fg=MUTED, bg=CARD).pack(pady=(4, 2) if K else (12, 4))
 
        self.combo = ttk.Combobox(right, values=ALPHABET, state="readonly", width=18 if K else 22)
        self.combo.set("A")
        self.combo.pack()
        self.combo.bind("<<ComboboxSelected>>", self.on_combo)
 
        self.lbl_stats = tk.Label(right, text=f"Learned: 0 / {len(ALPHABET)}",
                                  font=("Segoe UI", 10), fg=PURPLE, bg=CARD)
        self.lbl_stats.pack(pady=4 if K else 12)
 
    # ====================== SIGN REFERENCE PICTURE ======================
    def _build_reference_card(self, parent):
        """Card at the left of the camera that shows how the selected sign looks."""
        card = tk.Frame(parent, bg=CARD, highlightbackground=PURPLE, highlightthickness=1)
        card.pack(side=tk.LEFT, fill=tk.Y, padx=(6, 0), pady=6)
        tk.Label(card, text="Sign Reference", font=("Segoe UI", 10, "bold"),
                 fg=PURPLE, bg=CARD).pack(pady=(8, 4))
        box = tk.Frame(card, bg="white", width=self.photo_size, height=self.photo_size)
        box.pack(padx=10)
        box.pack_propagate(False)                      # keep the square even when there is no picture
        self.ref_label = tk.Label(box, bg="white", fg="#555555", font=("Segoe UI", 10),
                                  wraplength=self.photo_size - 24, justify="center")
        self.ref_label.pack(fill=tk.BOTH, expand=True)
        self.ref_caption = tk.Label(card, text="", font=("Segoe UI", 9), fg=MUTED, bg=CARD,
                                    wraplength=self.photo_size, justify="center")
        self.ref_caption.pack(pady=(6, 8))
 
    def _show_reference(self, sign):
        """Show the picture of `sign` (photo for letters, drawing for the other signs)."""
        if sign not in self._ref_cache:
            self._ref_cache[sign] = load_sign_image(sign, self.photo_size)
        img = self._ref_cache[sign]
        if img is None:
            self.ref_label.imgtk = None
            self.ref_label.configure(image="", text=f"No picture for\n{sign} yet.\n\nSee 'How to form it'.")
        else:
            photo = ImageTk.PhotoImage(image=img)
            self.ref_label.imgtk = photo               # keep a reference or Tk drops the image
            self.ref_label.configure(image=photo, text="")
        self.ref_caption.configure(text=sign_caption(sign))
 
    # ====================== MIKU-SENSEI PANEL ======================
    def _build_teacher_panel(self, parent):
        panel = tk.Frame(parent, bg=CARD, highlightbackground=TEAL, highlightthickness=1)
        panel.pack(side=tk.BOTTOM, fill=tk.X, padx=6, pady=(0, 6))
        panel.grid_columnconfigure(1, weight=1)
 
        self.miku_canvas = tk.Canvas(panel, width=MikuAvatar.W, height=MikuAvatar.H, bg=CARD,
                                     highlightthickness=0)
        self.miku_canvas.grid(row=0, column=0, rowspan=2, padx=(8, 4), pady=6)
        self.avatar = MikuAvatar(self.miku_canvas)
        if self.compact:                                   # shrink the avatar to 75 %
            self.miku_canvas.scale("all", 0, 0, 0.75, 0.75)
            self.miku_canvas.configure(width=int(MikuAvatar.W * 0.75), height=int(MikuAvatar.H * 0.75))
 
        head = tk.Frame(panel, bg=CARD)
        head.grid(row=0, column=1, sticky="we", pady=(8, 0))
        tk.Label(head, text=f"{TEACHER_NAME} \u266a", font=("Segoe UI", 11, "bold"),
                 fg=TEAL, bg=CARD).pack(side="left")
        self.lbl_voice_status = tk.Label(head, text=self.voice.status, font=("Segoe UI", 8),
                                         fg=MUTED, bg=CARD)
        self.lbl_voice_status.pack(side="left", padx=10)
 
        self.lbl_bubble = tk.Label(panel, text="", font=("Segoe UI", 10), fg=WHITE, bg="#2F2B48",
                                   wraplength=380 if self.compact else 430, justify="left", anchor="nw",
                                   padx=10, pady=6, height=3 if self.compact else 5)
        self.lbl_bubble.grid(row=1, column=1, sticky="we", padx=(0, 4), pady=(2, 4))
 
        side = tk.Frame(panel, bg=CARD)
        side.grid(row=0, column=2, rowspan=2, padx=8)
        self.voice_on = tk.BooleanVar(value=True)
        tk.Checkbutton(side, text="Voice", variable=self.voice_on, command=self.toggle_voice,
                       fg=WHITE, bg=CARD, selectcolor=BG, activebackground=CARD,
                       activeforeground=WHITE).pack(anchor="w")
        tk.Button(side, text="\u21bb Repeat", font=("Segoe UI", 9), bg="#333355", fg="white",
                  relief="flat", cursor="hand2", command=self.replay_miku).pack(pady=4)
 
        row = tk.Frame(panel, bg=CARD)
        row.grid(row=2, column=0, columnspan=3, sticky="we", padx=8, pady=(0, 4))
        self.ask_var = tk.StringVar(value=ASK_PLACEHOLDER)
        self.ask_entry = tk.Entry(row, textvariable=self.ask_var, font=("Segoe UI", 10),
                                  bg="#1D1A2E", fg=MUTED, insertbackground=WHITE, relief="flat")
        self.ask_entry.pack(side="left", fill="x", expand=True, ipady=2 if self.compact else 5)
        self.ask_entry.bind("<FocusIn>", self._ask_focus_in)
        self.ask_entry.bind("<FocusOut>", self._ask_focus_out)
        self.ask_entry.bind("<Return>", self.ask_miku)
        tk.Button(row, text="Ask \u266a", font=("Segoe UI", 10, "bold"), bg=TEAL, fg="#0B2B2A",
                  relief="flat", cursor="hand2", padx=12, command=self.ask_miku
                  ).pack(side="left", padx=(6, 0))
 
        self.lbl_chat_mode = tk.Label(panel, text=self.brain.mode_text, font=("Segoe UI", 8),
                                      fg=MUTED, bg=CARD)
        self.lbl_chat_mode.grid(row=3, column=0, columnspan=3, sticky="w", padx=10, pady=(0, 6))
 
    def _animate_miku(self):
        self.avatar.tick(self.voice.speaking, time.time() < self.happy_until)
        self.window.after(self.profile["avatar_ms"], self._animate_miku)
 
    def miku_say(self, text, interrupt=False, key=None, mood=None):
        """Show Miku-sensei's message in the bubble and speak it."""
        self.last_miku_text = text
        if mood == "happy":
            self.happy_until = time.time() + 2.5
        self.lbl_bubble.config(text=text)
        self.voice.say(text, key=key, interrupt=interrupt)
 
    def toggle_voice(self):
        self.voice.enabled = self.voice_on.get()
        if not self.voice.enabled:
            self.voice.stop()
 
    def replay_miku(self):
        self.voice.say(self.last_miku_text, interrupt=True)
 
    def _ask_focus_in(self, event=None):
        if self.ask_var.get() == ASK_PLACEHOLDER:
            self.ask_var.set("")
            self.ask_entry.config(fg=WHITE)
 
    def _ask_focus_out(self, event=None):
        if not self.ask_var.get().strip():
            self.ask_var.set(ASK_PLACEHOLDER)
            self.ask_entry.config(fg=MUTED)
 
    def ask_miku(self, event=None):
        question = self.ask_var.get().strip()
        if not question or question == ASK_PLACEHOLDER:
            return
        self.ask_var.set("")
        self.lbl_bubble.config(text="Hmm, let me think...")
        threading.Thread(target=self._answer_worker, args=(question, self.current_sign),
                         daemon=True).start()
 
    def _answer_worker(self, question, sign):
        # runs off the Tk thread; results come back through a queue
        try:
            result = self.brain.answer(question, sign)
        except Exception:
            result = ("Sorry, I got confused. Could you ask me again?", None)
        self._ui_queue.put(("answer", result))
 
    def _handle_answer(self, text, action):
        """Say the answer, and carry out any action Miku-sensei decided on."""
        kind = action[0] if action else None
        if kind == "repeat":
            self.replay_miku()
        elif kind == "goto":
            self.practice_queue.clear()
            self.set_sign(action[1], prefix=text + " ")
        elif kind == "queue":
            letters = action[1]
            self.practice_queue = list(letters[1:])
            self.set_sign(letters[0], prefix=text + " ")
        elif kind == "next":
            self.next_sign(prefix=text + " ")
        elif kind == "prev":
            self.prev_sign(prefix=text + " ")
        else:
            self.miku_say(text, interrupt=True)
 
    def _poll_ui(self):
        try:
            while True:
                kind, payload = self._ui_queue.get_nowait()
                if kind == "answer":
                    self._handle_answer(*payload)
        except queue.Empty:
            pass
        if time.time() - self._last_save > 20:       # keep her memory of your progress up to date
            self._last_save = time.time()
            self.brain.save()
        for label, text in ((self.lbl_voice_status, self.voice.status), (self.lbl_chat_mode, self.brain.mode_text)):
            if label.cget("text") != text:
                label.config(text=text)
        self.window.after(150, self._poll_ui)
 
    # ====================== HELP GUIDE (from mikudayo) ======================
    def open_guide(self):
        guide = tk.Toplevel(self.window)
        guide.title("Beginner Sign Language Guide")
        guide.geometry("570x640")
        guide.configure(bg=BG)
        guide.minsize(460, 500)
 
        # Centre the window
        guide.update_idletasks()
        x = self.window.winfo_x() + (self.window.winfo_width() - 570) // 2
        y = self.window.winfo_y() + (self.window.winfo_height() - 640) // 2
        guide.geometry(f"+{max(0, x)}+{max(0, y)}")
 
        header = tk.Frame(guide, bg=CARD, padx=20, pady=16)
        header.pack(fill="x", padx=14, pady=(14, 8))
 
        tk.Label(header, text="✦  SIGN LANGUAGE GUIDE  ✦",
                 font=("Segoe UI", 17, "bold"), bg=CARD, fg=PINK).pack()
        tk.Label(header, text="A simple starting guide for hand gesture recognition",
                 font=("Segoe UI", 9), bg=CARD, fg=MUTED).pack(pady=(5, 0))
 
        # Button to open A-Z gallery
        tk.Button(guide, text="✋  VIEW A–Z HAND GESTURE PICTURES",
                  font=("Segoe UI", 10, "bold"), bg="#B58AE8", fg="white",
                  activebackground=PINK, relief="flat", cursor="hand2",
                  padx=14, pady=8, command=self.open_alphabet_gallery
                  ).pack(fill="x", padx=14, pady=(0, 8))
 
        # Scrollable content
        outer = tk.Frame(guide, bg=BG)
        outer.pack(fill="both", expand=True, padx=14, pady=6)
 
        canvas = tk.Canvas(outer, bg=BG, highlightthickness=0)
        scrollbar = ttk.Scrollbar(outer, orient="vertical", command=canvas.yview)
        content = tk.Frame(canvas, bg=BG)
 
        content_window = canvas.create_window((0, 0), window=content, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)
 
        def update_scroll_region(event=None):
            canvas.configure(scrollregion=canvas.bbox("all"))
            canvas.itemconfigure(content_window, width=canvas.winfo_width())
 
        content.bind("<Configure>", update_scroll_region)
        canvas.bind("<Configure>", update_scroll_region)
        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
 
        def add_section(title, body):
            section = tk.Frame(content, bg=CARD, padx=16, pady=12,
                               highlightbackground="#45385F", highlightthickness=1)
            section.pack(fill="x", pady=6)
            tk.Label(section, text=title, font=("Segoe UI", 12, "bold"),
                     bg=CARD, fg=PURPLE, anchor="w").pack(fill="x", pady=(0, 6))
            tk.Label(section, text=body, font=("Segoe UI", 10),
                     bg=CARD, fg=WHITE, justify="left", anchor="w",
                     wraplength=470).pack(fill="x")
 
        add_section("01  |  What is sign language?",
                    "Sign languages are complete languages that use hand shapes, "
                    "movement, facial expressions and body position to communicate. "
                    "Different countries and communities use different sign languages.")
 
        add_section("02  |  Get ready for the camera",
                    "• Keep your hand inside the camera frame.\n"
                    "• Face your palm toward the camera.\n"
                    "• Keep your hand a comfortable distance from the camera.\n"
                    "• Use a plain background and good, even lighting.\n"
                    "• Keep your fingers visible and avoid covering them.")
 
        add_section("03  |  Start with these ASL handshapes",
                    "A — Make a fist with your thumb resting beside your fingers.\n\n"
                    "B — Hold your four fingers straight and together, with your "
                    "thumb folded across your palm.\n\n"
                    "C — Curve your fingers and thumb to make a C shape.\n\n"
                    "L — Extend your index finger upward and your thumb sideways "
                    "to form an L shape.\n\n"
                    "Y — Extend your thumb and little finger while the other "
                    "three fingers are folded.")
 
        add_section("04  |  Practice step by step",
                    "1. Choose one handshape to practise.\n"
                    "2. Look at the example and copy the hand position.\n"
                    "3. Hold your hand steady for a moment.\n"
                    "4. Check that every finger is visible.\n"
                    "5. Practise again until you can form the shape comfortably.\n"
                    "6. Move on to another handshape.")
 
        add_section("05  |  Tips for better recognition",
                    "• Make gestures clearly and avoid sudden movement.\n"
                    "• Keep enough space around your hand.\n"
                    "• Avoid very bright light behind your hand.\n"
                    "• If a gesture is not detected, adjust your hand position "
                    "and try again.")
 
        add_section("06  |  Important note",
                    "The handshapes above are introductory ASL examples. "
                    "ASL is different from Indian Sign Language (ISL) and other "
                    "sign languages. Use the sign language your application is "
                    "designed to recognise.")
 
        tk.Button(guide, text="♡  GOT IT!", font=("Segoe UI", 11, "bold"),
                  bg="#B58AE8", fg="white", activebackground=PINK,
                  relief="flat", cursor="hand2", padx=24, pady=8,
                  command=guide.destroy).pack(pady=(6, 14))
 
        def on_mousewheel(event):
            if event.delta:
                canvas.yview_scroll(int(-event.delta / 120), "units")
 
        canvas.bind("<MouseWheel>", on_mousewheel)
        content.bind("<MouseWheel>", on_mousewheel)
 
    def open_alphabet_gallery(self):
        gallery = tk.Toplevel(self.window)
        gallery.title("ASL Alphabet A-Z Gallery")
        gallery.geometry("620x700")
        gallery.configure(bg=BG)
        gallery.minsize(460, 500)
 
        tk.Label(gallery, text="✦  ASL ALPHABET A–Z  ✦",
                 font=("Segoe UI", 18, "bold"), bg=BG, fg=PINK).pack(pady=(16, 4))
        tk.Label(gallery, text="Look at each handshape and practise one letter at a time.",
                 font=("Segoe UI", 10), bg=BG, fg=WHITE).pack(pady=(0, 10))
 
        image_area = tk.Frame(gallery, bg=CARD, padx=8, pady=8)
        image_area.pack(fill="both", expand=True, padx=14, pady=6)
 
        canvas = tk.Canvas(image_area, bg="white", highlightthickness=0)
        scrollbar = ttk.Scrollbar(image_area, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
 
        status = tk.Label(gallery, text="J and Z use movement, shown by arrows on the chart.",
                          font=("Segoe UI", 9), bg=BG, fg=PURPLE, wraplength=560)
        status.pack(pady=(4, 10))
 
        def load_chart():
            status.config(text="Loading ASL alphabet chart...")
            gallery.update_idletasks()
            try:
                if not os.path.exists(ASL_CHART_FILE):
                    request = urllib.request.Request(
                        ASL_CHART_URL, headers={"User-Agent": "Mozilla/5.0"}
                    )
                    with urllib.request.urlopen(request, timeout=15) as response:
                        image_data = response.read()
                    with open(ASL_CHART_FILE, "wb") as image_file:
                        image_file.write(image_data)
 
                original = tk.PhotoImage(file=ASL_CHART_FILE)
                factor = max(1, (original.width() + 519) // 520)
                displayed = original.subsample(factor, factor)
 
                canvas.delete("all")
                canvas.create_image(10, 10, image=displayed, anchor="nw")
                canvas.configure(scrollregion=(0, 0, displayed.width() + 20,
                                              displayed.height() + 20))
                gallery.chart_image = displayed
                gallery.original_chart_image = original
                status.config(text="A–Z ASL fingerspelling chart loaded. J and Z require movement.")
            except Exception as error:
                canvas.delete("all")
                status.config(text="Could not load the chart. Connect to the internet "
                                   "and press RETRY. Details: " + str(error)[:110])
                tk.Button(gallery, text="↻  RETRY LOADING CHART",
                          font=("Segoe UI", 10, "bold"), bg="#B58AE8", fg="white",
                          relief="flat", cursor="hand2", command=load_chart
                          ).pack(pady=(0, 12))
 
        def on_mousewheel(event):
            if event.delta:
                canvas.yview_scroll(int(-event.delta / 120), "units")
 
        canvas.bind("<MouseWheel>", on_mousewheel)
        load_chart()
 
    # ====================== Normal app methods ======================
    def set_sign(self, sign, prefix=""):
        self.current_sign = sign
        self._detection_key = None     # the selected sign/history changed; classify again
        self._show_reference(sign)
        size = 52 if len(sign) <= 2 else (30 if len(sign) <= 8 else 22)   # long phrases get a smaller font
        self.lbl_sign.config(text=sign, font=("Segoe UI", size, "bold"), wraplength=380)
        self.lbl_guide.config(text=SIGN_GUIDE.get(sign, ""))
        self.combo.set(sign)
        self.hold_start = None
        self.tip_history.clear()
        self.wrong_since = None
        self.last_hint_time = time.time()
        self.last_success_time = 0.0
        self.brain.reset_hints(sign)
        self.progress_var.set(0)
        self.feedback = "Show the sign to the camera"
        self.feedback_color = MUTED
        self.lbl_feedback.config(text=self.feedback, fg=self.feedback_color)
        self.miku_say(prefix + self.brain.intro(sign), interrupt=True,
                      mood="happy" if prefix else None)
 
    def prev_sign(self, prefix=""):
        self.practice_queue.clear()
        idx = ALPHABET.index(self.current_sign)
        self.set_sign(ALPHABET[(idx - 1) % len(ALPHABET)], prefix=prefix)
 
    def next_sign(self, prefix=""):
        if self.practice_queue:                      # practising the letters of a word
            self.set_sign(self.practice_queue.pop(0), prefix=prefix)
            return
        idx = ALPHABET.index(self.current_sign)
        self.set_sign(ALPHABET[(idx + 1) % len(ALPHABET)], prefix=prefix)
 
    def on_combo(self, event):
        self.practice_queue.clear()
        self.set_sign(self.combo.get())
 
    def mark_learned(self):
        self.progress[self.current_sign] = 1
        self.brain.mark_learned(self.current_sign)
        learned = sum(self.progress.values())
        self.lbl_stats.config(text=f"Learned: {learned} / {len(ALPHABET)}")
        self.next_sign(prefix=self.brain.learned_line(learned, len(ALPHABET)))
 
    def _set_feedback(self):
        key = (self.feedback, self.feedback_color)
        if key != self._fb_shown:                       # touching a Tk widget every frame is slow
            self._fb_shown = key
            self.lbl_feedback.config(text=self.feedback, fg=self.feedback_color)
 
    def _set_progress(self, value):
        if abs(value - self._pg_shown) >= 0.5 or value in (0, 100):
            self._pg_shown = value
            self.progress_var.set(value)
 
    def update(self):
        t_start = time.perf_counter()
        seq, frame = self.cap.latest()                  # instant: the capture thread does the waiting
        if frame is None or seq == self._shown_seq:
            if time.time() - self._frame_time > 3:
                self.feedback, self.feedback_color = "Camera stalled - if it stays, restart the app", "#ff8a80"
                self._set_feedback()
            self.window.after(10, self.update)          # nothing new yet
            return
        self._shown_seq = seq
        self._frame_time = time.time()
 
        rseq, hand_landmarks = self.tracker.latest()    # newest result from the tracking thread
        if rseq != self._last_rseq:
            self._last_rseq = rseq
            if hand_landmarks is not None:
                p = hand_landmarks.landmark
                self.tip_history.append((time.time(), p[8].x, p[8].y, p[20].x, p[20].y))
            else:
                self.tip_history.clear()
 
        detection_key = (rseq, self.current_sign)
        if detection_key != self._detection_key:
            self._detection_result = check_hand_shape(
                hand_landmarks, self.current_sign, self.tip_history)
            self._detection_key = detection_key
        is_correct, confidence, msg = self._detection_result
        hold_needed = (self.motion_hold_time if self.current_sign in MOTION_SIGNS
                       else self.correct_hold_time)
        now = time.time()
        dt = min(now - self._last_tick, 0.25)
        self._last_tick = now
 
        # Miku-sensei: notice when the hand disappears
        if hand_landmarks is None:
            self.wrong_since = None
            if self.no_hand_since is None:
                self.no_hand_since = now
            elif now - self.no_hand_since > 6 and now - self.last_nohand_time > 15:
                self.last_nohand_time = now
                self.miku_say(self.brain.no_hand(), key="no_hand")
        else:
            self.no_hand_since = None
 
        if is_correct:
            if self.hold_start is None:
                self.hold_start = now
            held = now - self.hold_start
            self.wrong_since = None
            self._set_progress(min(held / hold_needed * 100, 100))
 
            if held >= hold_needed:
                if now - self.last_success_time > 6:
                    self.last_success_time = now
                    self.miku_say(self.brain.success(self.current_sign),
                                  interrupt=True, key="success", mood="happy")
                self.feedback = "Great job! \u2713"
                self.feedback_color = "#00e676"
            else:
                self.feedback = msg
                self.feedback_color = "#ffd600"
        else:
            self.hold_start = None
            self._set_progress(0)
            if hand_landmarks is not None:
                self.brain.add_struggle(self.current_sign, dt)
                if self.wrong_since is None:
                    self.wrong_since = now
                elif now - self.wrong_since > 5 and now - self.last_hint_time > 10:
                    self.last_hint_time = now
                    self.miku_say(self.brain.hint(self.current_sign, msg))
            self.feedback = msg
            self.feedback_color = "#ff8a80"
        self._set_feedback()
 
        # ---- picture: shrink FIRST, then convert/draw on the small image ----
        h, w = frame.shape[:2]
        avail = int(self.video_label.winfo_width())     # shrink to the room left beside the sign card
        dw, dh = self.profile["display"]
        avail_h = int(self.video_label.winfo_height())
        if self.compact:                    # fill the space that is left, never stretch beyond 1:1
            max_w = w if avail < 100 else avail - 12
            max_h = h if avail_h < 100 else avail_h - 12
            if self.profile["limit_display"]:
                max_w, max_h = min(max_w, dw), min(max_h, dh)
            scale = min(max_w / w, max_h / h, 1.0)
        else:
            max_w = dw if avail < 100 else min(dw, avail - 12)
            scale = min(max_w / w, dh / h)
        size = (max(1, int(w * scale)), max(1, int(h * scale)))
        small = frame if size == (w, h) else cv2.resize(frame, size, interpolation=cv2.INTER_AREA)
        rgb = cv2.cvtColor(small, cv2.COLOR_BGR2RGB)    # the only colour conversion for the screen
        if hand_landmarks is not None and self.profile["draw_landmarks"]:
            self.mp_draw.draw_landmarks(                # landmarks are 0-1, so any image size works
                rgb, hand_landmarks, self.mp_hands.HAND_CONNECTIONS,
                self.mp_draw.DrawingSpec(color=(120, 255, 0), thickness=2, circle_radius=2),
                self.mp_draw.DrawingSpec(color=(255, 140, 0), thickness=2))
        img = Image.fromarray(rgb)
        if self._photo is None or self._photo_size != size:
            self._photo = ImageTk.PhotoImage(image=img)
            self._photo_size = size
            self.video_label.configure(image=self._photo)
        else:
            self._photo.paste(img)                      # update the existing Tk image in place
 
        spent = int((time.perf_counter() - t_start) * 1000)
        self.window.after(max(5, 1000 // self.profile["display_fps"] - spent), self.update)
 
    def on_close(self):
        self.brain.save()
        self.voice.shutdown()
        self.tracker.stop()
        self.cap.release()
        try:
            self.hands.close()
        except Exception:
            pass
        self.window.destroy()
 