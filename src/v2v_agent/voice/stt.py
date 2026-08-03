"""Speech-to-text with word-level confidence.

The transcript is the boring half. The **confidence** is the half that matters,
because it is a guardrail input: a caller the system did not hear properly must
not have their card blocked on a guess. faster-whisper exposes per-word
log-probabilities, and this module turns those into the single number the gate
consumes.

Two confidence measures, and the difference between them is the point:

* `mean_confidence` — how good the transcription is overall.
* `min_confidence` — the worst word in it.

The gate reads the **minimum**. A caller saying "block card four four one seven"
where "seven" came through at 0.2 has a high mean and a catastrophic minimum,
and it is the minimum that decides whether we act on a card number. Averaging
that away is exactly the mistake that ends with the wrong card blocked.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# Below this, the utterance is not trusted enough to act on. Whisper's word
# probabilities are not calibrated probabilities, so this is a threshold tuned by
# listening, not a statistical claim.
MIN_WORD_CONFIDENCE = 0.55
# Digits carry account and card identifiers, where a single misheard token
# changes which resource is touched. Held to a stricter bar than prose.
MIN_DIGIT_CONFIDENCE = 0.7

DEFAULT_MODEL = "small.en"


@dataclass(frozen=True)
class Word:
    text: str
    start: float
    end: float
    confidence: float

    @property
    def is_numeric(self) -> bool:
        return any(character.isdigit() for character in self.text)


@dataclass
class Transcription:
    text: str
    words: list[Word] = field(default_factory=list)
    language: str = "en"

    @property
    def mean_confidence(self) -> float:
        if not self.words:
            return 0.0
        return sum(w.confidence for w in self.words) / len(self.words)

    @property
    def min_confidence(self) -> float:
        """The worst word. This is what the guardrail gate consumes."""
        if not self.words:
            return 0.0
        return min(w.confidence for w in self.words)

    @property
    def low_confidence_words(self) -> list[Word]:
        """Words below their applicable threshold, for the console to highlight."""
        return [
            w
            for w in self.words
            if w.confidence < (MIN_DIGIT_CONFIDENCE if w.is_numeric else MIN_WORD_CONFIDENCE)
        ]

    @property
    def trustworthy(self) -> bool:
        return not self.low_confidence_words


class SpeechToText:
    """faster-whisper wrapper. Loads lazily so importing this module is free."""

    def __init__(self, model_size: str = DEFAULT_MODEL, device: str = "auto") -> None:
        self.model_size = model_size
        self.device = device
        self._model: Any | None = None

    def _load(self) -> Any:
        if self._model is None:
            from faster_whisper import WhisperModel

            # int8 on CPU: a live call cannot wait on float32, and the accuracy
            # cost is well under the confidence threshold's tolerance.
            self._model = WhisperModel(self.model_size, device=self.device, compute_type="int8")
        return self._model

    def transcribe(self, audio: Path | str | Any) -> Transcription:
        segments, info = self._load().transcribe(
            str(audio) if isinstance(audio, Path) else audio,
            word_timestamps=True,
            vad_filter=True,
        )

        words: list[Word] = []
        parts: list[str] = []
        for segment in segments:
            parts.append(segment.text)
            for word in segment.words or []:
                words.append(
                    Word(
                        text=word.word.strip(),
                        start=float(word.start),
                        end=float(word.end),
                        # faster-whisper reports probability, already 0-1.
                        confidence=float(word.probability),
                    )
                )

        return Transcription(
            text=" ".join(p.strip() for p in parts).strip(),
            words=words,
            language=str(getattr(info, "language", "en")),
        )
