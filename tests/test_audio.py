"""The committed call recordings must stay in step with the transcripts.

These are deterministic checks on the *manifest*, not on the TTS: rendering needs
the optional `voice` extra and a 2 GB model, neither of which belongs in CI. What
CI can prove is that the audio somebody committed still describes the transcripts
in the repo — the failure mode being an edited transcript whose MP3 was never
re-rendered, which would silently desynchronise the console's turn highlighting.
"""

from __future__ import annotations

from fastapi.testclient import TestClient

from v2v_agent.pipeline import audio, fixtures


def test_every_transcript_has_rendered_audio() -> None:
    manifest = audio.load_manifest()
    assert {t.call_id for t in fixtures.load_transcripts()} == set(manifest)


def test_manifest_files_exist_and_are_non_empty() -> None:
    for call in audio.load_manifest().values():
        path = audio.AUDIO_DIR / call.file
        assert path.exists(), f"{call.call_id}: {call.file} is missing"
        assert path.stat().st_size > 0


def test_turns_match_the_transcript_and_run_in_order() -> None:
    manifest = audio.load_manifest()
    for transcript in fixtures.load_transcripts():
        call = manifest[transcript.call_id]

        # One manifest entry per transcript turn, in order, same speakers —
        # this is what lets the console map a click on a turn to an offset.
        assert [t.index for t in call.turns] == list(range(len(transcript.turns)))
        assert [t.speaker for t in call.turns] == [t.speaker for t in transcript.turns]

        previous_end = 0.0
        for entry, turn in zip(call.turns, transcript.turns, strict=True):
            assert entry.start_s >= previous_end
            assert entry.end_s >= entry.start_s
            assert entry.end_s <= call.duration_s
            # A turn with no spoken text (tool-only) occupies no time.
            assert (entry.end_s > entry.start_s) == bool((turn.text or "").strip())
            previous_end = entry.end_s


def test_customer_voice_is_stable_and_agent_voice_is_shared() -> None:
    manifest = audio.load_manifest()
    assert {c.voices["agent"] for c in manifest.values()} == {audio.AGENT_VOICE}
    for call in manifest.values():
        assert call.voices["customer"] == audio.customer_voice_for(call.call_id)


def test_api_serves_the_manifest_and_the_audio(client: TestClient) -> None:
    manifest = client.get("/api/audio").json()
    assert len(manifest) == len(fixtures.load_transcripts())

    call_id = manifest[0]["call_id"]
    response = client.get(f"/api/transcripts/{call_id}/audio")
    assert response.status_code == 200
    assert response.headers["content-type"] == "audio/mpeg"
    assert len(response.content) > 0


def test_api_404s_for_a_call_with_no_audio(client: TestClient) -> None:
    response = client.get("/api/transcripts/call_does_not_exist/audio")
    assert response.status_code == 404
    assert "make audio" in response.json()["detail"]
