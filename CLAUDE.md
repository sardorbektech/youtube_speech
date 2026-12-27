# YouTube Uzbek Speaker

@AGENTS.md
@GEMINI.md

Uzbek alphabet: converted 2026-12-26

## Stack
FastAPI backend (`backend/`, Python 3.12, `127.0.0.1:8000`) and a Manifest V3 Chrome extension (`extension/`). Edge TTS for speech (English: local Supertonic 3 or Chatterbox by quality level, `backend/emotive/`), FFmpeg for audio.

## Rules
- Free first: every feature must work without a paid API and, where possible, without any key. Paid engines are optional and never the default.
- The extension must never change YouTube's own volume or mute state; dub volume comes only from the popup.
- No NVIDIA GPU: local models must run on CPU.
- English dubbing never falls back to Edge by itself: the video stays paused until the user allows it, for that video only.
- `sherpa-onnx` holds the GIL: run it only through a `WorkerProcess` (`backend/diarization/worker.py`), never in the server process.
- Uzbek LLM prompts in `backend/translator.py` and the tables in `backend/uzbek_normalizer.py` keep the old spelling on purpose: Edge TTS needs `oʻ`, `gʻ`, `sh`, `ch` as input.

## Commands
- Run: `run_backend.bat`
- Test: `.venv/Scripts/python.exe -m pytest -q`
- Test (extension): `node --test tests/speech_sync.test.js tests/background_sound.test.js tests/ready_gate.test.js tests/popup_model.test.js tests/local_voice.test.js`
- Lint: `.venv/Scripts/python.exe -m ruff check .`
- JS syntax: `node --check extension/content/content.js`
