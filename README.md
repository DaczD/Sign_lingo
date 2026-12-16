# Sign Teacher (Miku-sensei)

Start the app:  `python main.py`

| File | What is inside | Edit it when you want to... |
|---|---|---|
| `main.py` | starts the window | (rarely) |
| `config.py` | colours, file locations, teacher + voice settings | change colours, the voice, the model |
| `signs.py` | sign list, how-to text, coaching tips, look-alike pairs | add or reword a sign |
| `detection.py` | hand-shape rules (A-Z and the static signs) | make a sign stricter / looser |
| `voice.py` | speech output (Fish Audio, edge-tts, Windows, pyttsx3) | change how Miku-sensei speaks |
| `avatar.py` | the drawn Miku-sensei face | change how she looks |
| `brain.py` | personality, lesson lines, progress memory, answers | change what she says |
| `app.py` | the window, camera loop and practice screen | change the layout or behaviour |
| `test_static_signs.py` | optional self-test for `detection.py` (no camera) | after changing a rule |

Adding a new sign: put it in `SIGN_GUIDE` and `ALPHABET` (signs.py), write `_rule_xxx` and register it in `RULES` (detection.py).

Files the app creates (voice_clips/, voice_cache/, miku_memory.json, the ASL chart) are stored in this same folder.
If you already have a `miku_memory.json` from the old single file, copy it into this folder to keep your progress.
