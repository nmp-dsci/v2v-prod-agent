"""Voice activity detection — deciding when the caller has finished a sentence.

VAD is what makes a voice agent feel human or infuriating, and the whole game is
the end-of-speech timeout. Too short and the agent talks over someone who paused
to think; too long and every exchange has a beat of dead air. 700 ms is the
usual compromise for phone banking, where callers pause mid-sentence to read a
card number off the card.

Silero VAD via torch.hub, because it is small, runs on CPU in real time, and is
the same detector Pipecat uses — so swapping this for a Pipecat transport later
does not change the timing behaviour callers experience.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any

SAMPLE_RATE = 16_000
# Silero operates on fixed 32 ms frames at 16 kHz.
FRAME_SAMPLES = 512

# Above this the frame is speech.
SPEECH_THRESHOLD = 0.5
# Silence this long ends the utterance. The single most consequential number in
# the whole voice layer.
END_OF_SPEECH_MS = 700
# Ignore blips shorter than this — a cough should not start a turn.
MIN_UTTERANCE_MS = 250


@dataclass
class VoiceActivityDetector:
    """Frame-level speech detection with hysteresis around the endpoint."""

    threshold: float = SPEECH_THRESHOLD
    end_of_speech_ms: int = END_OF_SPEECH_MS
    min_utterance_ms: int = MIN_UTTERANCE_MS
    _model: Any | None = field(default=None, repr=False)

    @property
    def frame_ms(self) -> float:
        return FRAME_SAMPLES / SAMPLE_RATE * 1000

    def _load(self) -> Any:
        if self._model is None:
            import torch

            # torch.hub.load is untyped; torch is an optional dependency here.
            model, _ = torch.hub.load(  # type: ignore[no-untyped-call]
                repo_or_dir="snakers4/silero-vad", model="silero_vad", trust_repo=True
            )
            self._model = model
        return self._model

    def is_speech(self, frame: Any) -> bool:
        import torch

        model = self._load()
        tensor = frame if isinstance(frame, torch.Tensor) else torch.from_numpy(frame)
        return float(model(tensor, SAMPLE_RATE).item()) >= self.threshold

    def segment(self, frames: list[Any]) -> list[tuple[int, int]]:
        """Group frames into (start, end) utterance spans.

        Pure and synchronous so the endpointing logic — the part with the
        judgement calls in it — is unit-testable without audio hardware or a
        model: pass it a list of booleans-as-frames and assert on the spans.
        """
        silence_frames = int(self.end_of_speech_ms / self.frame_ms)
        minimum_frames = int(self.min_utterance_ms / self.frame_ms)

        spans: list[tuple[int, int]] = []
        start: int | None = None
        trailing_silence = 0

        for index, frame in enumerate(frames):
            if self.is_speech(frame):
                if start is None:
                    start = index
                trailing_silence = 0
                continue

            if start is None:
                continue
            trailing_silence += 1
            if trailing_silence >= silence_frames:
                end = index - trailing_silence + 1
                if end - start >= minimum_frames:
                    spans.append((start, end))
                start = None
                trailing_silence = 0

        if start is not None and len(frames) - start >= minimum_frames:
            spans.append((start, len(frames)))
        return spans

    async def utterances(self) -> AsyncIterator[Any]:
        """Yield captured utterances from the default microphone."""
        import asyncio

        import numpy as np
        import sounddevice as sd

        queue: asyncio.Queue[Any] = asyncio.Queue()
        loop = asyncio.get_running_loop()

        def on_audio(indata: Any, _frames: int, _time: Any, _status: Any) -> None:
            loop.call_soon_threadsafe(queue.put_nowait, indata.copy().squeeze())

        buffer: list[Any] = []
        trailing_silence = 0
        silence_frames = int(self.end_of_speech_ms / self.frame_ms)

        with sd.InputStream(
            samplerate=SAMPLE_RATE,
            channels=1,
            dtype="float32",
            blocksize=FRAME_SAMPLES,
            callback=on_audio,
        ):
            while True:
                frame = await queue.get()
                if self.is_speech(frame):
                    buffer.append(frame)
                    trailing_silence = 0
                elif buffer:
                    buffer.append(frame)
                    trailing_silence += 1
                    if trailing_silence >= silence_frames:
                        yield np.concatenate(buffer)
                        buffer = []
                        trailing_silence = 0
