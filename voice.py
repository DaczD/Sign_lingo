"""
voice.py - Miku-sensei's voice: speech output (Fish Audio / edge-tts / Windows / pyttsx3) and audio helpers.
"""
import hashlib
import json
import math
import numpy as np  # type: ignore[reportMissingImports]
import os
import queue
import re
import shutil
import sys
import tempfile
import threading
import time
import wave
from config import BASE_DIR, CACHE_DIR, CACHE_MAX_FILES, CLIP_DIR, EDGE_PITCH, EDGE_RATE, EDGE_VOICE, FISH_API_URL, FISH_MODEL, FISH_VOICE_ID, OFFLINE_PITCH_FACTOR


def _read_fish_key():
    key = os.environ.get("FISH_API_KEY", "").strip()
    if key:
        return key
    try:
        with open(os.path.join(BASE_DIR, "fish_api_key.txt"),
                  "r", encoding="utf-8") as f:
            return f.readline().strip()
    except OSError:
        return ""


def clean_for_speech(text):
    """Strip decorations so the voice doesn't read symbols aloud."""
    text = re.sub(r"[♪♫♡✦✧★☆✓→←~]", " ", text)
    text = text.replace(" + ", " and ").replace(" - ", ", ").replace("—", ", ").replace("–", " to ")
    return re.sub(r"\s+", " ", text).strip()


def _pitch_up_wav(src, dst, factor):
    """Raise pitch by resampling (also makes the voice sound smaller / younger)."""
    with wave.open(src, "rb") as w:
        params = w.getparams()
        raw = w.readframes(w.getnframes())
    if params.sampwidth != 2:
        shutil.copyfile(src, dst)
        return
    data = np.frombuffer(raw, dtype=np.int16).astype(np.float32)
    ch = params.nchannels
    data = data.reshape(-1, ch)
    idx = np.arange(0, data.shape[0] - 1, factor)
    out = np.stack([np.interp(idx, np.arange(data.shape[0]), data[:, c]) for c in range(ch)], axis=1)
    out = np.clip(out, -32768, 32767).astype(np.int16)
    with wave.open(dst, "wb") as w:
        w.setparams(params)
        w.writeframes(out.tobytes())


def _mci(command):
    """Windows built-in audio player (no extra packages needed)."""
    import ctypes
    buf = ctypes.create_unicode_buffer(255)
    ctypes.windll.winmm.mciSendStringW(command, buf, 254, 0)
    return buf.value


class MikuVoice:
    """Speaks in a background thread so the camera never freezes.

    Voice sources, best first:
      0. custom Fish Audio voice model        (needs FISH_API_KEY + internet)
      1. edge-tts neural voice, pitched up   (pip install edge-tts, needs internet)
      2. Windows' built-in speech, pitched up (nothing to install)
      3. pyttsx3, pitched up                  (macOS / Linux offline fallback)
    Problems are printed to the console and shown in the panel's status line.
    """

    def __init__(self):
        self.enabled = True
        self.speaking = False
        self.status = "Voice: starting..."
        self.last_error = ""
        self._q = queue.Queue()
        self._stop = threading.Event()
        self._tmp = tempfile.mkdtemp(prefix="miku_voice_")
        self._player = None        # "pygame" or "mci" (used for mp3 / fallback)
        self._pygame = None
        self._winsound = None      # Windows built-in wav player
        self._edge = None
        self._pyttsx3 = None
        self._edge_down_until = 0.0
        self._fish_key = _read_fish_key()
        self._fish_down_until = 0.0
        self._fish_err = ""
        self._thread = threading.Thread(target=self._worker, daemon=True)
        self._thread.start()

    # ---- public API (safe to call from the Tk thread) ----
    def say(self, text, key=None, interrupt=False):
        text = clean_for_speech(text)
        if not text or not self.enabled:
            return
        if interrupt:
            self.stop()
        elif self._q.qsize() >= 2:
            return          # don't let speech pile up
        self._q.put((text, key))

    def stop(self):
        self._drain()
        self._stop.set()
        if self._winsound:
            try:
                self._winsound.PlaySound(None, self._winsound.SND_PURGE)
            except Exception:
                pass

    def shutdown(self):
        self.stop()
        self._q.put(None)
        shutil.rmtree(self._tmp, ignore_errors=True)

    # ---- internals ----
    def _log(self, message):
        self.last_error = message
        print("[Miku voice]", message, file=sys.stderr)

    def _drain(self):
        try:
            while True:
                self._q.get_nowait()
        except queue.Empty:
            pass

    def _init_backends(self):
        win = sys.platform == "win32"
        if win:
            try:
                import winsound
                self._winsound = winsound
            except Exception as e:
                self._log(f"winsound unavailable: {e!r}")
        try:
            os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
            pygame = __import__("pygame")
            pygame.mixer.init()
            self._pygame, self._player = pygame, "pygame"
        except Exception as e:
            self._log(f"pygame audio unavailable: {e!r}")
            if win:
                self._player = "mci"
        try:
            self._edge = __import__("edge_tts")
        except Exception:
            pass
        try:
            self._pyttsx3 = __import__("pyttsx3")
        except Exception:
            pass
        if self._edge and self._player:
            base = "Voice: Miku-style (online)"
        elif self._winsound or (self._pyttsx3 and self._player):
            base = "Voice: Miku-style (offline)"
        else:
            base = "Voice off - run: pip install edge-tts pygame pyttsx3"
        if self._fish_key and self._player:
            self.status = "Voice: custom voice (Fish Audio)"
        elif self._fish_key:
            self._log("custom voice needs an audio player: pip install pygame")
            self.status = base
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
        if clip and (self._player or self._winsound):
            self._play(clip)
            return
        # 0) custom voice model on Fish Audio
        if self._fish_key and self._player and time.time() >= self._fish_down_until:
            try:
                path = self._fish_cached(text)
                self.status = "Voice: custom voice (Fish Audio)"
                self._play(path)
                return
            except Exception as e:
                self._fish_down_until = time.time() + 60   # retry in a minute
                self._fish_err = str(e)[:80]
                self._log(f"custom voice failed, using a backup voice: {e!r}")
        # 1) online neural voice
        if self._edge and self._player and time.time() >= self._edge_down_until:
            try:
                path = self._cached(text, "edge", ".mp3", self._synth_edge)
                self.status = "Voice: Miku-style (online)" + self._backup_note()
                self._play(path)
                return
            except Exception as e:
                self._edge_down_until = time.time() + 60   # offline? retry in a minute
                self._log(f"online voice failed, using offline voice: {e!r}")
        # 2) Windows built-in speech (nothing to install)
        if self._winsound:
            try:
                path = self._cached(text, "win", ".wav", self._synth_windows)
                self.status = "Voice: Miku-style (offline)" + self._backup_note()
                self._play(path)
                return
            except Exception as e:
                self._log(f"Windows speech failed: {e!r}")
                if not (self._pyttsx3 and self._player):
                    raise
        # 3) pyttsx3
        if self._pyttsx3 and self._player:
            path = self._cached(text, "offline", ".wav", self._synth_offline)
            self.status = "Voice: Miku-style (offline)" + self._backup_note()
            self._play(path)
            return
        if self._fish_err and time.time() < self._fish_down_until:
            raise RuntimeError(f"custom voice failed: {self._fish_err}")
        raise RuntimeError("no voice engine available")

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
        """Custom-voice audio is kept on disk so repeated lines don't use up API credits."""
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
                files = sorted((os.path.join(cache_dir, f) for f in os.listdir(cache_dir) if f.endswith(".mp3")),
                               key=os.path.getmtime)
                for old in files[:-CACHE_MAX_FILES]:
                    os.remove(old)
            except OSError:
                pass
        return path

    def _synth_fish(self, text, path):
        import urllib.error
        body = json.dumps({"text": text, "reference_id": FISH_VOICE_ID, "format": "mp3"}).encode("utf-8")
        req = urllib.request.Request(
            FISH_API_URL, data=body,
            headers={"Authorization": f"Bearer {self._fish_key}", "Content-Type": "application/json",
                     "model": FISH_MODEL})
        try:
            with urllib.request.urlopen(req, timeout=40) as resp:
                audio = resp.read()
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "ignore").strip().replace("\n", " ")[:100]
            raise RuntimeError(f"Fish Audio error {e.code}: {detail}")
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

    _PS_SCRIPT = (
        "param([int]$Rate, [string]$OutFile, [string]$TextFile)\r\n"
        "Add-Type -AssemblyName System.Speech\r\n"
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer\r\n"
        "try {\r\n"
        "  $v = $s.GetInstalledVoices() | Where-Object { $_.Enabled -and $_.VoiceInfo.Gender -eq 'Female' } | Select-Object -First 1\r\n"
        "  if ($v) { $s.SelectVoice($v.VoiceInfo.Name) }\r\n"
        "} catch {}\r\n"
        "$s.Rate = $Rate\r\n"
        "$s.SetOutputToWaveFile($OutFile)\r\n"
        "$s.Speak([System.IO.File]::ReadAllText($TextFile, [System.Text.Encoding]::UTF8))\r\n"
        "$s.Dispose()\r\n"
    )

    def _synth_windows(self, text, path):
        """Use the speech engine built into Windows, then pitch it up."""
        import subprocess
        script = os.path.join(self._tmp, "speak.ps1")
        if not os.path.exists(script):
            with open(script, "w", encoding="ascii") as f:
                f.write(self._PS_SCRIPT)
        txt, raw = path + ".txt", path + ".raw.wav"
        with open(txt, "w", encoding="utf-8") as f:
            f.write(text)
        # pitching by resampling also changes speed, so pre-compensate the speaking rate
        rate = max(-10, min(10, round(-math.log(OFFLINE_PITCH_FACTOR) / math.log(1.1))))
        result = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", script,
             str(rate), raw, txt],
            capture_output=True, timeout=40, creationflags=0x08000000)   # no console window
        if not os.path.exists(raw) or os.path.getsize(raw) < 100:
            err = (result.stderr or b"").decode(errors="ignore").strip()[:150]
            raise RuntimeError("Windows speech produced no audio. " + err)
        try:
            _pitch_up_wav(raw, path, OFFLINE_PITCH_FACTOR)
        except Exception:
            shutil.copyfile(raw, path)      # still audible, just not pitched up
        for p in (raw, txt):
            try:
                os.remove(p)
            except OSError:
                pass

    def _synth_offline(self, text, path):
        raw = path + ".raw.wav"
        engine = self._pyttsx3.init()
        try:
            for v in engine.getProperty("voices"):
                name = (v.name or "").lower()
                if any(k in name for k in ("zira", "hazel", "susan", "samantha", "aria", "jenny", "female")):
                    engine.setProperty("voice", v.id)
                    break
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
        os.remove(raw)

    def _play(self, path):
        if self._stop.is_set():
            return
        self.speaking = True
        try:
            if path.lower().endswith(".wav") and self._winsound:
                # blocks until finished (or stop() purges it)
                self._winsound.PlaySound(path, self._winsound.SND_FILENAME)
            elif self._player == "pygame":
                m = self._pygame.mixer.music
                m.load(path)
                m.play()
                while m.get_busy() and not self._stop.is_set():
                    time.sleep(0.05)
                m.stop()
            elif self._player == "mci":
                kind = " type mpegvideo" if path.lower().endswith(".mp3") else ""
                _mci('close mikuvoice')
                _mci(f'open "{path}"{kind} alias mikuvoice')
                try:
                    length_ms = int(_mci('status mikuvoice length') or 0)
                except ValueError:
                    length_ms = 0
                _mci('play mikuvoice')
                start = time.time()
                while not self._stop.is_set():
                    elapsed = time.time() - start
                    if length_ms and elapsed > length_ms / 1000 + 1.0:
                        break
                    # ignore the mode for the first moments - it can lag behind 'play'
                    if elapsed > 0.6 and _mci('status mikuvoice mode') != "playing":
                        break
                    time.sleep(0.05)
                _mci('stop mikuvoice')
                _mci('close mikuvoice')
            else:
                raise RuntimeError("no audio player available")
        finally:
            self.speaking = False
