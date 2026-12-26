# diarization

Finds who speaks when in a video, with gender and tone, on the local CPU and without any API key.

- **Input:** video id and playback position (`speaker_service.start`).
- **Output:** `voice_for(video_id, start, end)` → `SegmentVoice`; `status(video_id)` for the UI.
- **Flow:** `audio_source` (shared per video; `remote_audio` reads 512 KB ranges with retries; full download only as a fallback) → `diarizer` (sherpa-onnx, 120 s chunks, in a separate process via `worker`: it holds the GIL) → `speaker_map` (matches speakers across chunks) → `cache/speakers/v2/<id>.json`.
- **Gender** comes from the 40th percentile of pitch (`voice_profile`); children and noisy audio can be misjudged.
- **Models:** `models/diarization/`, downloaded by `install.py`.
