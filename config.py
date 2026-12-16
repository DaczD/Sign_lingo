"""
config.py - Settings: colours, file locations, and the teacher / voice options.
Edit the values here to change the look, the voice, or where files are stored.
"""
 
import os
 
# Everything the app saves (voice clips, cache, memory, chart) lives next to these files.
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
 
 
# ====================== COLOURS (from mikudayo) ======================
BG = "#171522"
CARD = "#252137"
PINK = "#F2A6CA"
PURPLE = "#C5A3FF"
WHITE = "#F8F4FF"
MUTED = "#C8C1D8"
TEAL = "#39C5BB"      # Miku teal
 
 
# ASL Chart
ASL_CHART_URL = (
    "https://images.squarespace-cdn.com/content/v1/"
    "5a80e159dc2b4aba126c2702/1567271828881-"
    "5TPGBD9QZUUB3HVCONLV/sign-language-alphabet.png"
)
ASL_CHART_FILE = os.path.join(BASE_DIR, "asl_alphabet_chart.png")
 
# Reference pictures shown at the left of the window (one PNG per sign, e.g. A.png, I_LOVE_YOU.png).
# Made by make_sign_photos.py from the chart above; you can drop in your own pictures too.
SIGN_PHOTO_DIR = os.path.join(BASE_DIR, "sign_photos")
SIGN_PHOTO_SIZE = 210        # size (pixels) of the picture on screen
 
 
# ====================== MIKU-SENSEI (AI TEACHER + VOICE) ======================
# Everything here is optional - the app still runs (silently / with built-in
# answers) if these extras are missing.
#
#   FISH_API_KEY                  -> uses the custom voice model below (Fish Audio account + API key)
#   (nothing)                     -> on Windows a built-in voice is used, pitched up
#   pip install edge-tts pygame   -> backup: bright neural voice (needs internet)
#   pip install pyttsx3           -> offline voice for macOS / Linux
#   set ANTHROPIC_API_KEY         -> lets you chat freely with Miku-sensei (needs internet)
#
# Voice order: custom Fish Audio voice -> edge-tts -> Windows built-in -> pyttsx3.
# NOTE: the official Hatsune Miku voicebank is Crypton's licensed product and can't be bundled.
# Drop your own licensed recordings in voice_clips/success.wav, voice_clips/no_hand.wav, ...
# and they will be played instead of generated speech.
TEACHER_NAME = "Miku-sensei"
TEACHER_MODEL = "claude-sonnet-5-5"     # model used when ANTHROPIC_API_KEY is set
EDGE_VOICE = "en-CA-ClaraNeural"         # English (Canada) female voice; other options: "ja-JP-NanamiNeural", "en-US-AriaNeural"
EDGE_PITCH = "+0Hz"                     # same settings as your RVC tool log: speed +0%, volume +0%, pitch +0Hz
EDGE_RATE = "+0%"
OFFLINE_PITCH_FACTOR = 0.93             # offline voices: <1 = lower / more mature, >1 = higher / younger
ASK_PLACEHOLDER = "Ask Miku-sensei anything... (e.g. how do I sign K?)"
CLIP_DIR = os.path.join(BASE_DIR, "voice_clips")
 
# Custom voice model on Fish Audio (https://fish.audio). Needs an API key: set the FISH_API_KEY
# environment variable, or put the key on the first line of fish_api_key.txt next to this script.
FISH_VOICE_ID = "6717a74323274cb296ea9a0da654c977"
FISH_MODEL = "s2-pro"
FISH_API_URL = "https://api.fish.audio/v1/tts"
CACHE_DIR = os.path.join(BASE_DIR, "voice_cache")  # saves API credits
CACHE_MAX_FILES = 400
 
 
MEMORY_FILE = os.path.join(BASE_DIR, "miku_memory.json")
 
# ====================== CAMERA / LITE MODE ======================
CAMERA_BACKEND = "auto"       # "auto" | "opencv"  (Pi Camera ribbon works through libcamerify; USB webcams work directly)
CAMERA_INDEX = 0             # first USB camera to try; the others are tried automatically
CAMERA_SIZE = (640, 480)     # lower (e.g. (480, 360)) = faster on a Raspberry Pi
CAMERA_FPS = 30
LITE_MODE = "auto"           # "auto" = lite on a Raspberry Pi only | True | False
 
# ====================== SCREEN ======================
SCREEN_MODE = "auto"         # "auto" = compact full-screen layout on screens smaller than 1280x720 | "compact" | "normal"
 