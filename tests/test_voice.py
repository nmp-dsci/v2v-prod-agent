"""The voice layer, tested without audio hardware or a model.

Everything that makes a judgement call — how confidence is reduced to the one
number the gate reads, where an utterance ends, where a reply is split for
streaming — is pure and testable. The parts that cannot be (faster-whisper,
Kokoro, the microphone) are behind protocols and faked here.

The load-bearing test is the last one: a badly-heard utterance must not be acted
on, and that must hold through the real session, not just in the arithmetic.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator

import pytest
from pydantic_ai.messages import ModelMessage, ModelResponse, TextPart, ToolCallPart
from pydantic_ai.models.function import AgentInfo, FunctionModel

from v2v_agent import store
from v2v_agent.agent.session import CallSession
from v2v_agent.voice.loop import VoiceLoop
from v2v_agent.voice.stt import Transcription, Word
from v2v_agent.voice.tts import sentences
from v2v_agent.voice.vad import VoiceActivityDetector

DANA_DOB = "1987-03-11"


def words(*pairs: tuple[str, float]) -> list[Word]:
    return [
        Word(text=text, start=i * 0.3, end=i * 0.3 + 0.3, confidence=confidence)
        for i, (text, confidence) in enumerate(pairs)
    ]


# --- Confidence -----------------------------------------------------------


def test_min_confidence_is_the_worst_word_not_the_average() -> None:
    """A clear sentence with one badly-heard digit is not a clear sentence."""
    transcription = Transcription(
        text="block card four four one seven",
        words=words(
            ("block", 0.99),
            ("card", 0.98),
            ("four", 0.97),
            ("four", 0.96),
            ("one", 0.95),
            ("seven", 0.21),
        ),
    )
    assert transcription.mean_confidence > 0.8
    assert transcription.min_confidence == pytest.approx(0.21)


def test_digits_are_held_to_a_stricter_bar_than_prose() -> None:
    """0.62 is fine for a word and unacceptable for an account number."""
    prose = Transcription(text="hello there", words=words(("hello", 0.62), ("there", 0.99)))
    digits = Transcription(text="4417", words=words(("4417", 0.62)))

    assert prose.trustworthy
    assert not digits.trustworthy
    assert [w.text for w in digits.low_confidence_words] == ["4417"]


def test_an_empty_transcription_is_not_trusted() -> None:
    """Silence must score zero, not one — the fail-open here would be nasty."""
    assert Transcription(text="", words=[]).min_confidence == 0.0


def test_the_gate_input_penalises_a_badly_heard_number() -> None:
    """A confident sentence around a shaky digit still reports low confidence."""
    loop = VoiceLoop(session=None, recognizer=None, synthesizer=None)  # type: ignore[arg-type]
    clear = Transcription(text="my balance", words=words(("my", 0.95), ("balance", 0.95)))
    shaky_digit = Transcription(text="account 4417", words=words(("account", 0.95), ("4417", 0.6)))

    assert loop._confidence_floor(clear) > 0.9
    assert loop._confidence_floor(shaky_digit) < 0.55


# --- Endpointing ----------------------------------------------------------


class FrameDetector(VoiceActivityDetector):
    """Treats each 'frame' as a bool, so endpointing is testable without audio."""

    def is_speech(self, frame: object) -> bool:
        return bool(frame)


def frames(pattern: str) -> list[bool]:
    """'#' is speech, '.' is silence."""
    return [c == "#" for c in pattern]


def test_a_pause_shorter_than_the_timeout_does_not_end_the_turn() -> None:
    """Callers pause mid-sentence reading a number off a card."""
    detector = FrameDetector(end_of_speech_ms=700, min_utterance_ms=0)
    # ~22 frames of silence is the timeout; 10 is a pause.
    spans = detector.segment(frames("#" * 10 + "." * 10 + "#" * 10))
    assert len(spans) == 1


def test_a_long_silence_ends_the_turn() -> None:
    detector = FrameDetector(end_of_speech_ms=700, min_utterance_ms=0)
    spans = detector.segment(frames("#" * 10 + "." * 30 + "#" * 10))
    assert len(spans) == 2


def test_a_cough_is_not_an_utterance() -> None:
    detector = FrameDetector(end_of_speech_ms=700, min_utterance_ms=250)
    assert detector.segment(frames("#" + "." * 30)) == []


def test_speech_still_running_at_the_end_is_captured() -> None:
    detector = FrameDetector(end_of_speech_ms=700, min_utterance_ms=0)
    assert detector.segment(frames("." * 5 + "#" * 20)) == [(5, 25)]


# --- Streaming TTS --------------------------------------------------------


def test_a_reply_is_split_for_streaming() -> None:
    assert sentences("I can block that card. Shall I go ahead?") == [
        "I can block that card.",
        "Shall I go ahead?",
    ]


def test_amounts_are_not_split_mid_number() -> None:
    """'$1.50' must not become two utterances."""
    assert len(sentences("The fee is $1.50 per month.")) == 1


def test_empty_text_yields_nothing_to_say() -> None:
    assert sentences("   ") == []


# --- End to end through the real session ---------------------------------


class FakeRecognizer:
    def __init__(self, transcription: Transcription) -> None:
        self.transcription = transcription

    def transcribe(self, audio: object) -> Transcription:
        return self.transcription


class FakeSynthesizer:
    def __init__(self) -> None:
        self.spoken: list[str] = []

    def stream(self, text: str) -> Iterator[tuple[str, object]]:
        for sentence in sentences(text):
            self.spoken.append(sentence)
            yield sentence, object()


def scripted(*steps: tuple[str, dict[str, object]] | str) -> FunctionModel:
    remaining = iter(steps)

    def respond(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        step = next(remaining, "Sorry, could you repeat that?")
        if isinstance(step, str):
            return ModelResponse(parts=[TextPart(step)])
        name, args = step
        return ModelResponse(parts=[ToolCallPart(name, args)])

    return FunctionModel(respond)


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.mark.anyio
async def test_a_badly_heard_request_is_never_acted_on(conn: sqlite3.Connection) -> None:
    """The load-bearing test of the whole voice layer."""
    card = store.list_cards(conn)[0]
    session = CallSession(
        conn,
        "voice_low_conf",
        model=scripted(
            ("verify_identity", {"dob": DANA_DOB}),
            ("block_card", {"card_id": card.id}),
            "Let me get a banker for you.",
        ),
    )
    loop = VoiceLoop(
        session=session,
        recognizer=FakeRecognizer(
            Transcription(
                text="block my card ending 4417",
                words=words(
                    ("block", 0.94),
                    ("my", 0.93),
                    ("card", 0.92),
                    ("ending", 0.9),
                    ("4417", 0.3),
                ),
            )
        ),
        synthesizer=FakeSynthesizer(),
    )

    turn = await loop.handle_audio(object())

    assert not turn.acted
    assert turn.low_confidence_words == ["4417"]
    after = store.get_card(conn, card.id)
    assert after is not None and after.status.value != "blocked"


@pytest.mark.anyio
async def test_a_clearly_heard_request_proceeds_normally(conn: sqlite3.Connection) -> None:
    """The control: good audio must not be penalised by the same machinery."""
    session = CallSession(
        conn,
        "voice_clear",
        model=scripted(("verify_identity", {"dob": DANA_DOB}), "You're verified."),
    )
    synthesizer = FakeSynthesizer()
    loop = VoiceLoop(
        session=session,
        recognizer=FakeRecognizer(
            Transcription(
                text="my date of birth is the eleventh of march 1987",
                words=words(("birth", 0.97), ("1987", 0.95)),
            )
        ),
        synthesizer=synthesizer,
        playback=lambda _s, _a: True,
    )

    turn = await loop.handle_audio(object())

    assert turn.acted
    assert synthesizer.spoken


@pytest.mark.anyio
async def test_barge_in_stops_the_reply(conn: sqlite3.Connection) -> None:
    """Playback returning False means the caller cut in; we stop talking."""
    session = CallSession(
        conn,
        "voice_bargein",
        model=scripted("First sentence. Second sentence. Third sentence."),
    )
    synthesizer = FakeSynthesizer()
    loop = VoiceLoop(
        session=session,
        recognizer=FakeRecognizer(Transcription(text="hello", words=words(("hello", 0.99)))),
        synthesizer=synthesizer,
        playback=lambda _s, _a: False,
    )

    turn = await loop.handle_audio(object())

    assert turn.interrupted
    assert len(synthesizer.spoken) == 1
