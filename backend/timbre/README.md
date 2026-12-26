# timbre

Makes the dub sound closer to the person speaking in the video. Optional, off by default.

- **Input:** speaker spans (`diarization`), the original audio, a finished Edge TTS line.
- **Output:** the same line in the speaker's timbre. Intonation stays as Edge produced it.
- **Flow:** `service` picks up to 15 s of a speaker, removes the music, stores a voice print in `cache/timbre/`, then `backend/timbre_queue.py` converts upcoming lines ahead of playback in a separate process (`model`, OpenVoice V2 in ONNX, about 2.6x real time on 4 threads).
- **Failure rule:** a missing print, an error or an unfinished conversion always leaves the plain Edge voice, never silence.
- **Model:** `models/timbre/`, built by `scripts/build_timbre_model.py` (131 MB download, MIT).
- **Use:** private viewing only; do not publish a real person's converted voice without their consent.
