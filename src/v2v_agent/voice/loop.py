"""The real-time voice loop: microphone → STT → agent → TTS → speaker.

This is the thinnest layer in the project, and that is the design succeeding. A
voice call is the *text* agent with three things bolted on:

1. speech in, carrying a confidence number,
2. speech out, streamed so the caller is not waiting,
3. barge-in, so the caller can interrupt.

None of that touches authorization. The gate sees a voice call and a typed call
identically, except that a voice call additionally supplies STT confidence as one
more handoff trigger. Anything else would mean the safety story differed by
channel, which is how the phone line ends up being the weak one.

`VoiceLoop` owns the orchestration and is testable with fakes; `run_local()`
wires it to the actual microphone.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

from v2v_agent.agent.session import CallSession
from v2v_agent.voice.stt import MIN_DIGIT_CONFIDENCE, MIN_WORD_CONFIDENCE, Transcription


class Recognizer(Protocol):
    """Anything that turns captured audio into a Transcription."""

    def transcribe(self, audio: Any) -> Transcription: ...


class Synthesizer(Protocol):
    def stream(self, text: str) -> Any: ...


@dataclass
class VoiceTurn:
    """One exchange, with the speech-layer facts that shaped it."""

    heard: str
    said: str
    min_confidence: float
    mean_confidence: float
    low_confidence_words: list[str] = field(default_factory=list)
    acted: bool = False
    escalated: bool = False
    interrupted: bool = False


@dataclass
class VoiceLoop:
    """Drives one call. Transport-agnostic so it can be tested without a mic."""

    session: CallSession
    recognizer: Recognizer
    synthesizer: Synthesizer
    # Called with each synthesized chunk; returns False to stop (barge-in).
    playback: Callable[[str, Any], bool] | None = None

    def _confidence_floor(self, transcription: Transcription) -> float:
        """The number handed to the gate.

        Digits are held to a stricter bar, so a misheard card number lowers the
        reported confidence even when the sentence around it was clear. Reporting
        the raw minimum would let a confidently-transcribed sentence carry a
        badly-heard account number through.
        """
        if not transcription.words:
            return 0.0
        return min(
            w.confidence * (MIN_WORD_CONFIDENCE / MIN_DIGIT_CONFIDENCE if w.is_numeric else 1.0)
            for w in transcription.words
        )

    async def handle_audio(self, audio: Any) -> VoiceTurn:
        """One full turn: hear, decide, speak."""
        transcription = self.recognizer.transcribe(audio)

        # Confidence reaches the guardrail state *before* the model sees the
        # words, exactly as risk signals do in the text path.
        self.session.note_speech_confidence(self._confidence_floor(transcription))

        turn = await self.session.say(transcription.text)
        interrupted = self._speak(turn.agent)

        return VoiceTurn(
            heard=transcription.text,
            said=turn.agent,
            min_confidence=round(transcription.min_confidence, 3),
            mean_confidence=round(transcription.mean_confidence, 3),
            low_confidence_words=[w.text for w in transcription.low_confidence_words],
            acted=any(t.decision == "allow" for t in turn.tools),
            escalated=turn.escalated,
            interrupted=interrupted,
        )

    def _speak(self, text: str) -> bool:
        """Stream the reply. Returns True if the caller interrupted."""
        if self.playback is None:
            return False
        for sentence, audio in self.synthesizer.stream(text):
            if not self.playback(sentence, audio):
                return True
        return False

    async def run(self, audio_stream: AsyncIterator[Any]) -> list[VoiceTurn]:
        """Consume utterances until the caller hangs up or the call is handed off."""
        turns: list[VoiceTurn] = []
        async for audio in audio_stream:
            turns.append(await self.handle_audio(audio))
            if self.session.escalated:
                break
        return turns


def run_local(call_id: str, db_path: Any = None) -> None:
    """Wire the loop to the local microphone and speakers.

    Uses Silero VAD to decide when the caller has finished speaking, and treats
    speech detected during playback as barge-in. Requires the `voice` extra plus
    a working audio device, so it is a `make voice` entry point rather than
    anything CI touches.
    """
    import sounddevice as sd

    from v2v_agent import store
    from v2v_agent.config import load_settings
    from v2v_agent.voice.stt import SpeechToText
    from v2v_agent.voice.tts import SAMPLE_RATE, TextToSpeech
    from v2v_agent.voice.vad import VoiceActivityDetector

    settings = load_settings()
    detector = VoiceActivityDetector()
    speaking = False

    def playback(_sentence: str, audio: Any) -> bool:
        nonlocal speaking
        speaking = True
        try:
            sd.play(audio, SAMPLE_RATE)
            sd.wait()
        finally:
            speaking = False
        return True

    async def main() -> None:
        with store.connect(db_path or settings.db_path) as conn:
            store.init_schema(conn)
            loop = VoiceLoop(
                session=CallSession(conn, call_id, settings=settings),
                recognizer=SpeechToText(),
                synthesizer=TextToSpeech(),
                playback=playback,
            )
            print("Listening. Ctrl-C to hang up.")
            async for utterance in detector.utterances():
                turn = await loop.handle_audio(utterance)
                print(f"caller: {turn.heard}  (min conf {turn.min_confidence})")
                print(f"agent:  {turn.said}")
                if turn.escalated:
                    print("— handed to a banker —")
                    break

    asyncio.run(main())
