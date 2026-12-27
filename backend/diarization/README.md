# diarization

Finds who speaks when in a video, with gender and tone, on the local CPU and without any API key.

- **Input:** video id and playback position (`speaker_service.start`).
- **Output:** `voice_for(video_id, start, end)` → `SegmentVoice`; `status(video_id)` for the UI.
- **Flow:** `audio_source` (shared per video; `remote_audio` reads 512 KB ranges with retries; full download only as a fallback) → `diarizer` (sherpa-onnx, 120 s chunks, in a separate process via `worker`: it holds the GIL) → `speaker_map` (matches speakers across chunks) → `cache/speakers/v3/<id>.json`.
- **Gender** comes from a small ECAPA model (`gender`), averaged per person. Pitch is not used: shouting men reach 200–300 Hz. Children can be misjudged.
- Analysis stays at most 30 minutes ahead of the viewer, so the CPU is free for speech.
- **Models:** `models/diarization/`, downloaded by `install.py`.
