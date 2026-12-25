"""Lokal modellar yordamida audio böligidagi suxandonlarni ajratiş (CPU, API kalitsiz)."""

import os

import numpy as np
import sherpa_onnx

from .speaker_map import SpeakerMap, Turn
from .voice_profile import SAMPLE_RATE, loudness_db, pitch_histogram, pitch_track

MODEL_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "models", "diarization"))
SEGMENTATION_MODEL = os.path.join(MODEL_DIR, "segmentation-3-0.int8.onnx")
EMBEDDING_MODEL = os.path.join(MODEL_DIR, "nemo_en_titanet_small.onnx")

NUM_THREADS = 3
CLUSTER_THRESHOLD = 0.8
EMBEDDING_SECONDS = 20
MIN_SPEAKER_SECONDS = 0.8
# Ohang uzun gapirişda özgaradi, şuning uçun navbat şunday mayda böliklarda ölçanadi
PROSODY_SECONDS = 3.0


def models_available() -> bool:
    """Ikkala model fayli ham yuklab olinganmi."""
    return os.path.exists(SEGMENTATION_MODEL) and os.path.exists(EMBEDDING_MODEL)


class Diarizer:
    """Segmentatsiya va ovoz izi modellarini bir marta yuklab, böliklarga qöllaydi."""

    def __init__(self) -> None:
        embedding = sherpa_onnx.SpeakerEmbeddingExtractorConfig(model=EMBEDDING_MODEL, num_threads=NUM_THREADS)
        segmentation = sherpa_onnx.OfflineSpeakerSegmentationModelConfig(
            pyannote=sherpa_onnx.OfflineSpeakerSegmentationPyannoteModelConfig(model=SEGMENTATION_MODEL),
            num_threads=NUM_THREADS,
        )
        self._diarization = sherpa_onnx.OfflineSpeakerDiarization(
            sherpa_onnx.OfflineSpeakerDiarizationConfig(
                segmentation=segmentation,
                embedding=embedding,
                clustering=sherpa_onnx.FastClusteringConfig(num_clusters=-1, threshold=CLUSTER_THRESHOLD),
            )
        )
        self._extractor = sherpa_onnx.SpeakerEmbeddingExtractor(embedding)

    def _embedding(self, samples: np.ndarray) -> np.ndarray:
        stream = self._extractor.create_stream()
        stream.accept_waveform(SAMPLE_RATE, samples[: EMBEDDING_SECONDS * SAMPLE_RATE])
        stream.input_finished()
        return np.asarray(self._extractor.compute(stream))

    def process(self, samples: np.ndarray, offset: float, result: SpeakerMap) -> None:
        """Audio böligini tahlil qilib, natijani xaritaga qöşadi.

        Args:
            samples: 16 kHz mono audio, [-1, 1].
            offset: Bölikning videodagi boşlaniş vaqti (soniya).
            result: Töldiriladigan xarita.
        """
        if len(samples) < SAMPLE_RATE:
            return
        by_speaker: dict[int, list[tuple[float, float]]] = {}
        for turn in self._diarization.process(samples).sort_by_start_time():
            by_speaker.setdefault(turn.speaker, []).append((turn.start, turn.end))
        for spans in by_speaker.values():
            if sum(end - start for start, end in spans) >= MIN_SPEAKER_SECONDS:
                self._add_speaker(samples, offset, spans, result)
        result.turns.sort(key=lambda t: t.start)

    def _add_speaker(
        self, samples: np.ndarray, offset: float, spans: list[tuple[float, float]], result: SpeakerMap
    ) -> None:
        pieces = [(a, b, samples[int(a * SAMPLE_RATE) : int(b * SAMPLE_RATE)]) for a, b in _split_spans(spans)]
        pitches = [pitch_track(piece) for _, _, piece in pieces]
        levels = [loudness_db(piece) for _, _, piece in pieces]
        voiced = np.concatenate(pitches)
        baseline_pitch = float(np.median(voiced)) if len(voiced) else 0.0
        baseline_level = float(np.median(levels))
        speaker = result.match_speaker(self._embedding(np.concatenate([p[2] for p in pieces])), pitch_histogram(voiced))
        for (start, end, _), pitch, level in zip(pieces, pitches, levels):
            semitones = 12 * float(np.log2(np.median(pitch) / baseline_pitch)) if len(pitch) >= 10 else 0.0
            result.turns.append(
                Turn(round(offset + start, 2), round(offset + end, 2), speaker,
                     round(semitones, 2), round(level - baseline_level, 2))
            )


def _split_spans(spans: list[tuple[float, float]]) -> list[tuple[float, float]]:
    pieces = []
    for start, end in spans:
        count = max(1, round((end - start) / PROSODY_SECONDS))
        step = (end - start) / count
        pieces.extend((start + i * step, start + (i + 1) * step) for i in range(count))
    return pieces
