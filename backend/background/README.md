# background

Makes the sound track that plays under the dub: the original audio without speech.

- **Input:** video id, playback position, speaker turns from `diarization`.
- **Output:** `cache/background/<id>_<index>.mp3`, one file per 60 s of video.
- **Flow:** `AudioSource` (stereo range from the stream) → `separator` (Spleeter 2 stems, own process) → `mixer` (keeps laughter and singing where nobody speaks) → mp3.
- **Lazy:** only the current minute and the next two are prepared.
- **Fallback:** without the model or the audio, the extension lowers the original sound instead.
- **Model:** `models/separation/`, downloaded by `install.py`.
