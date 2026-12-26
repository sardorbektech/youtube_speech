"""Bitta video böyiça yiğiladigan natija: suxandonlar, navbatlar va ohang."""

from dataclasses import asdict, dataclass, field

import numpy as np

from .voice_profile import classify_gender

CHUNK_SECONDS = 120
# Ölçangan: bir odamning ikki gapi 0.43–0.53, har xil odamlar kamida 95% holatda 0.23 dan past.
# Uzun gapda iz aniq, qisqasida esa öz odamidan ham uzoqlaşadi
SAME_SPEAKER_SIMILARITY = 0.34
SHORT_SPEECH_SIMILARITY = 0.24
SHORT_SPEECH_FRAMES = 150
# Şunça ovozli kadrdan keyin jins faqat aniq dalil bilan özgaradi: ovoz u yoqdan-bu yoqqa almaşmaydi,
# lekin boşidagi hayajonli gapdan kelgan xato ham butun videoga qolib ketmaydi
GENDER_SETTLED_FRAMES = 400
GENDER_CHANGE_MARGIN_HZ = 7.0
NEAREST_TURN_SECONDS = 1.0


@dataclass(frozen=True)
class SegmentVoice:
    """Bitta gapni aytgan odam: jinsi, jinsi içidagi tartib raqami va ohang farqi."""

    speaker: int
    gender: str
    rank: int
    semitones: float
    decibels: float


@dataclass
class Turn:
    """Bitta odamning uzluksiz gapirgan oraliği."""

    start: float
    end: float
    speaker: int
    semitones: float = 0.0
    decibels: float = 0.0


@dataclass
class Speaker:
    """Butun video davomida tanib boriladigan suxandon."""

    embedding: list[float]
    histogram: list[int]
    gender: str = "unknown"
    rank: int = 0


@dataclass
class SpeakerMap:
    """Videoning qayta işlangan böliklari böyiça suxandonlar xaritasi."""

    speakers: list[Speaker] = field(default_factory=list)
    turns: list[Turn] = field(default_factory=list)
    chunks: list[int] = field(default_factory=list)
    complete: bool = False

    def match_speaker(self, embedding: np.ndarray, histogram: list[int]) -> int:
        """Ovoz izi böyiça tanilgan suxandon raqamini qaytaradi, yangi bölsa qöşadi."""
        vector = embedding / (np.linalg.norm(embedding) + 1e-9)
        scores = [float(np.dot(vector, s.embedding)) for s in self.speakers]
        frames = sum(histogram)
        needed = SHORT_SPEECH_SIMILARITY if frames < SHORT_SPEECH_FRAMES else SAME_SPEAKER_SIMILARITY
        if scores and max(scores) >= needed:
            index = int(np.argmax(scores))
            speaker = self.speakers[index]
            # Kamida 0.05: böş gistogrammalarda ham vektor nolga aylanmasin
            share = min(0.5, max(0.05, frames / (frames + sum(speaker.histogram) + 1)))
            blended = np.asarray(speaker.embedding) * (1 - share) + vector * share
            speaker.embedding = (blended / np.linalg.norm(blended)).tolist()
            speaker.histogram = [a + b for a, b in zip(speaker.histogram, histogram)]
        else:
            index = len(self.speakers)
            self.speakers.append(Speaker(vector.tolist(), histogram))
        self._update_gender(index)
        return index

    def _update_gender(self, index: int) -> None:
        speaker = self.speakers[index]
        settled = speaker.gender != "unknown" and sum(speaker.histogram) >= GENDER_SETTLED_FRAMES
        gender = classify_gender(speaker.histogram, GENDER_CHANGE_MARGIN_HZ if settled else 0.0)
        if gender != speaker.gender and not (settled and gender == "unknown"):
            others = [s.rank for i, s in enumerate(self.speakers) if i != index and s.gender == gender]
            speaker.gender = gender
            speaker.rank = max(others, default=-1) + 1

    def covers(self, start: float, end: float) -> bool:
        """Şu oraliq allaqaçon tahlil qilinganmi."""
        if self.complete:
            return True
        # Oxirgi böliğga ozgina kirgan gap uçun keyingi bölikni kutiş şart emas
        last = max(start, end - 0.5)
        return {int(start // CHUNK_SECONDS), int(last // CHUNK_SECONDS)} <= set(self.chunks)

    def voice_for(self, start: float, end: float) -> SegmentVoice | None:
        """Oraliqda eng köp gapirgan odamni topadi; heç kim bölmasa None."""
        overlap: dict[int, float] = {}
        for turn in self.turns:
            shared = min(end, turn.end) - max(start, turn.start)
            if shared > 0:
                overlap[turn.speaker] = overlap.get(turn.speaker, 0.0) + shared
        if overlap:
            speaker = max(overlap, key=overlap.__getitem__)
            turns = [t for t in self.turns if t.speaker == speaker and t.end > start and t.start < end]
        else:
            near = [(max(t.start - end, start - t.end), t) for t in self.turns]
            gap, closest = min(near, key=lambda item: item[0], default=(99.0, None))
            if closest is None or gap > NEAREST_TURN_SECONDS:
                return None
            speaker, turns = closest.speaker, [closest]
        info = self.speakers[speaker]
        weights = [max(0.05, min(end, t.end) - max(start, t.start)) for t in turns]
        return SegmentVoice(
            speaker=speaker,
            gender=info.gender,
            rank=info.rank,
            semitones=float(np.average([t.semitones for t in turns], weights=weights)),
            decibels=float(np.average([t.decibels for t in turns], weights=weights)),
        )

    def to_dict(self) -> dict:
        """JSON keşga yoziladigan körinişi."""
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "SpeakerMap":
        """Keşdagi JSON'dan tiklaydi."""
        return cls(
            speakers=[Speaker(**s) for s in data["speakers"]],
            turns=[Turn(**t) for t in data["turns"]],
            chunks=list(data["chunks"]),
            complete=bool(data["complete"]),
        )
