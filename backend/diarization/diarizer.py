"""Lokal modellar yordamida audio böligidagi suxandonlarni ajratiş (CPU, API kalitsiz)."""

import numpy as np
import sherpa_onnx

from .gender import GenderModel
from .models import EMBEDDING_MODEL, SEGMENTATION_MODEL
from .speaker_map import SpeakerMap, Turn
from .voice_profile import SAMPLE_RATE, loudness_db, pitch_track

NUM_THREADS = 3
# Kattaroq qiymatda bir jinsdagi odamlar qöşilib ketadi (donghuada 0.7 hamma erkakni bitta qildi)
CLUSTER_THRESHOLD = 0.5
EMBEDDING_SECONDS = 20
MIN_SPEAKER_SECONDS = 0.8
# Ohang uzun gapirişda özgaradi, şuning uçun navbat şunday mayda böliklarda ölçanadi
PROSODY_SECONDS = 3.0
# Odam gap orasida ovozini bunçalik özgartirmaydi: bu musiqadan kelgan notöğri ölçov
MAX_REAL_SEMITONES = 7.0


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
        self._gender = GenderModel()

    def _embedding(self, samples: np.ndarray) -> np.ndarray:
        stream = self._extractor.create_stream()
        stream.accept_waveform(SAMPLE_RATE, samples)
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
        speech = np.concatenate([piece for _, _, piece in pieces])[: EMBEDDING_SECONDS * SAMPLE_RATE]
        seconds = sum(end - start for start, end, _ in pieces)
        speaker = result.match_speaker(self._embedding(speech), seconds, self._gender.femininity(speech))
        for (start, end, _), pitch, level in zip(pieces, pitches, levels):
            semitones = 12 * float(np.log2(np.median(pitch) / baseline_pitch)) if len(pitch) >= 10 else 0.0
            if abs(semitones) > MAX_REAL_SEMITONES:
                semitones = 0.0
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
