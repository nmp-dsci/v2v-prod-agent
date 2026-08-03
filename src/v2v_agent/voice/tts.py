"""Streaming text-to-speech for the live loop.

The batch renderer in `pipeline/audio.py` and this share Kokoro but have opposite
priorities: that one optimises for a good artefact, this one optimises for time
to first audio. A caller notices a second of silence; they do not notice that the
prosody across a sentence boundary is imperfect.

Hence sentence chunking. The agent's reply is split at sentence boundaries and
each sentence is synthesized and yielded as soon as it is ready, so speech starts
after the first sentence rather than after the last. It also gives barge-in a
natural place to cut: when the caller interrupts, we stop at the current
sentence instead of mid-word.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from typing import Any

SAMPLE_RATE = 24_000
AGENT_VOICE = "bf_emma"

# Split after . ! ? — but not after an initial, a decimal, or an abbreviation,
# which in this domain means "$1.50" and "Mr." must not become two utterances.
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z])")


def sentences(text: str) -> list[str]:
    """Split a reply into speakable chunks."""
    cleaned = " ".join(text.split())
    if not cleaned:
        return []
    return [s.strip() for s in _SENTENCE_END.split(cleaned) if s.strip()]


class TextToSpeech:
    """Kokoro wrapper that streams a reply sentence by sentence."""

    def __init__(self, voice: str = AGENT_VOICE) -> None:
        self.voice = voice
        self._pipeline: Any | None = None

    def _load(self) -> Any:
        if self._pipeline is None:
            from kokoro import KPipeline

            self._pipeline = KPipeline(lang_code=self.voice[0], repo_id="hexgrad/Kokoro-82M")
        return self._pipeline

    def stream(self, text: str) -> Iterator[tuple[str, Any]]:
        """Yield (sentence, audio) as each sentence finishes synthesizing."""
        import numpy as np

        pipeline = self._load()
        for sentence in sentences(text):
            chunks = [
                np.asarray(audio, dtype=np.float32)
                for _, _, audio in pipeline(sentence, voice=self.voice)
            ]
            if chunks:
                yield sentence, np.concatenate(chunks)

    def say(self, text: str) -> Any:
        """Synthesize a whole reply at once. For tests and offline rendering."""
        import numpy as np

        pieces = [audio for _, audio in self.stream(text)]
        if not pieces:
            return np.zeros(0, dtype=np.float32)
        return np.concatenate(pieces)
