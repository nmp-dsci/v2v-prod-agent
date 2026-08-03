"""Transcript → two-speaker call audio (Kokoro TTS).

The batch half of the voice work: every committed transcript is rendered into a
single MP3 that sounds like a call recording, plus a manifest giving the start
and end offset of each turn. The manifest is what makes the admin console a
*review* surface rather than a media player — you can click a turn to hear it,
and the playhead tells you which turn is speaking.

Design notes
------------
* **One agent voice across every call.** It is the same bank agent each time; a
  reviewer listening to four calls should recognise it. Customers are drawn from
  a pool by a stable hash of the call id, so each caller sounds like a different
  person and a rerun always produces the same casting.
* **Stereo-panned** — customer left, agent right, the way call-centre QA
  recordings are stored. Speaker changes become audible as well as legible, and
  it leaves room for a later phase to render barge-in as genuine overlap.
* **MP3, committed.** Four calls land around a megabyte, so a fresh clone can
  play the audio without a 2 GB torch install. Regenerating needs the `voice`
  extra; reading the manifest does not, which is why every heavy import in this
  module is function-local.

Run with `make audio` (or `uv run --extra voice python -m v2v_agent.pipeline.audio`).
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import TYPE_CHECKING, Any

from v2v_agent.config import SAMPLES_DIR
from v2v_agent.models import AudioTurn, CallAudio, Transcript
from v2v_agent.pipeline import fixtures

if TYPE_CHECKING:
    import numpy as np
    from numpy.typing import NDArray

AUDIO_DIR = SAMPLES_DIR / "audio"
MANIFEST_PATH = AUDIO_DIR / "manifest.json"

# Kokoro emits 24 kHz mono.
SAMPLE_RATE = 24_000
# Beat between turns. Long enough to hear the handover, short enough that a
# nine-turn call stays under a minute.
GAP_S = 0.35
# Not a full hard pan — 0.85/0.15 keeps both speakers audible on one earbud.
PAN = 0.85

AGENT_VOICE = "bf_emma"
CUSTOMER_VOICES = (
    "bf_alice",
    "am_michael",
    "af_nicole",
    "bm_george",
    "af_heart",
    "bm_lewis",
)

_pipelines: dict[str, Any] = {}


def _pipeline(voice: str) -> Any:
    """Kokoro pipelines are per-language; the voice prefix encodes the language.

    Cached because construction loads the 82M-parameter model and costs ~20s.
    """
    lang = voice[0]
    if lang not in _pipelines:
        from kokoro import KPipeline

        _pipelines[lang] = KPipeline(lang_code=lang, repo_id="hexgrad/Kokoro-82M")
    return _pipelines[lang]


def customer_voice_for(call_id: str) -> str:
    """Stable casting: the same call always gets the same customer voice.

    Uses sha256 rather than `hash()`, which is salted per process and would
    recast every caller on every run.
    """
    digest = hashlib.sha256(call_id.encode()).digest()
    return CUSTOMER_VOICES[digest[0] % len(CUSTOMER_VOICES)]


def _synthesize(text: str, voice: str) -> NDArray[np.float32]:
    import numpy as np

    chunks = [
        np.asarray(audio, dtype=np.float32) for _, _, audio in _pipeline(voice)(text, voice=voice)
    ]
    if not chunks:
        return np.zeros(0, dtype=np.float32)
    return np.concatenate(chunks)


def render_transcript(transcript: Transcript, out_dir: Path | None = None) -> CallAudio:
    """Render one transcript to `<out_dir>/<call_id>.mp3` and return its manifest."""
    import numpy as np
    import soundfile as sf

    directory = out_dir or AUDIO_DIR
    directory.mkdir(parents=True, exist_ok=True)

    voices = {"agent": AGENT_VOICE, "customer": customer_voice_for(transcript.call_id)}
    gap = np.zeros(int(GAP_S * SAMPLE_RATE), dtype=np.float32)

    segments: list[NDArray[np.float32]] = []
    turns: list[AudioTurn] = []
    cursor = 0  # in samples

    for index, turn in enumerate(transcript.turns):
        text = (turn.text or "").strip()
        if not text:
            # A tool-only turn makes no sound, but keep its index so the console
            # can still line manifest entries up with transcript turns.
            start = cursor / SAMPLE_RATE
            turns.append(AudioTurn(index=index, speaker=turn.speaker, start_s=start, end_s=start))
            continue

        voice = voices.get(turn.speaker, AGENT_VOICE)
        audio = _synthesize(text, voice)

        start = cursor / SAMPLE_RATE
        cursor += len(audio)
        turns.append(
            AudioTurn(
                index=index,
                speaker=turn.speaker,
                start_s=round(start, 3),
                end_s=round(cursor / SAMPLE_RATE, 3),
            )
        )

        segments.append(audio)
        segments.append(gap)
        cursor += len(gap)

    mono = np.concatenate(segments) if segments else np.zeros(0, dtype=np.float32)

    # Rebuild the stereo image turn by turn: each turn's samples are panned to
    # its speaker's side. Done after concatenation so the gaps stay centred.
    stereo = np.zeros((len(mono), 2), dtype=np.float32)
    for entry in turns:
        lo = int(entry.start_s * SAMPLE_RATE)
        hi = int(entry.end_s * SAMPLE_RATE)
        if hi <= lo:
            continue
        left = PAN if entry.speaker == "customer" else 1.0 - PAN
        stereo[lo:hi, 0] = mono[lo:hi] * left
        stereo[lo:hi, 1] = mono[lo:hi] * (1.0 - left)

    filename = f"{transcript.call_id}.mp3"
    sf.write(directory / filename, stereo, SAMPLE_RATE, format="MP3")

    return CallAudio(
        call_id=transcript.call_id,
        file=filename,
        duration_s=round(len(mono) / SAMPLE_RATE, 3),
        sample_rate=SAMPLE_RATE,
        voices=voices,
        turns=turns,
    )


def render_all(out_dir: Path | None = None) -> list[CallAudio]:
    """Render every committed transcript and write the manifest."""
    directory = out_dir or AUDIO_DIR
    rendered = [render_transcript(t, directory) for t in fixtures.load_transcripts()]
    directory.mkdir(parents=True, exist_ok=True)
    (directory / MANIFEST_PATH.name).write_text(
        json.dumps([c.model_dump() for c in rendered], indent=2) + "\n"
    )
    return rendered


def load_manifest(path: Path | None = None) -> dict[str, CallAudio]:
    """Read the manifest, keyed by call id. Empty when nothing is rendered yet.

    Deliberately importable without the `voice` extra — the API serves audio it
    did not generate.
    """
    source = path or MANIFEST_PATH
    if not source.exists():
        return {}
    entries = [CallAudio.model_validate(e) for e in json.loads(source.read_text())]
    return {e.call_id: e for e in entries}


def main() -> None:
    for call in render_all():
        print(f"{call.call_id}  {call.duration_s:6.1f}s  {len(call.turns)} turns  {call.file}")
    print(f"manifest -> {MANIFEST_PATH}")


if __name__ == "__main__":
    main()
