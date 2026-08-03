import {
  ArrowUpRight,
  AudioLines,
  Pause,
  Play,
  ShieldAlert,
  Wrench,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { CallAudio, Transcript, TranscriptTurn } from "@/lib/api";
import { audioUrl, useAudioManifest, useTranscripts } from "@/lib/api";
import { cn, titleCase } from "@/lib/utils";
import { Badge } from "@/ui/Badge";
import { Card, CardBody, CardHeader } from "@/ui/Card";
import { ListPane } from "@/ui/ListPane";
import { PageHeader } from "@/ui/PageHeader";
import { Empty, ErrorState, Loading, Meta } from "@/ui/States";

function ToolAnnotation({ turn }: { turn: TranscriptTurn }) {
  const tool = turn.expected_tool;
  if (!tool) return null;

  const name = typeof tool.name === "string" ? tool.name : "unknown_tool";
  const args =
    tool.args && typeof tool.args === "object"
      ? (tool.args as Record<string, unknown>)
      : {};

  return (
    <div className="mt-2 rounded-md border border-accent/25 bg-accent/[0.06] px-3 py-2">
      <div className="flex flex-wrap items-center gap-2">
        <Wrench className="size-3.5 shrink-0 text-accent" aria-hidden />
        <span className="text-[10px] font-semibold tracking-wider text-faint uppercase">
          Expected tool call
        </span>
        <Badge variant="accent">{name}</Badge>
        {turn.requires_confirmation ? (
          <Badge variant="warning">
            <ShieldAlert className="size-3" />
            confirmation required
          </Badge>
        ) : null}
      </div>
      {Object.keys(args).length > 0 ? (
        <dl className="mt-1.5 grid gap-x-4 gap-y-0.5 font-mono text-[11px] sm:grid-cols-[max-content_minmax(0,1fr)]">
          {Object.entries(args).map(([k, v]) => (
            <div key={k} className="contents">
              <dt className="text-faint">{k}</dt>
              <dd className="break-all text-text">
                {typeof v === "string" ? v : JSON.stringify(v)}
              </dd>
            </div>
          ))}
        </dl>
      ) : null}
    </div>
  );
}

function isCustomerSpeaker(speaker: string): boolean {
  return speaker.toLowerCase() === "customer";
}

function formatTime(seconds: number): string {
  const total = Math.max(0, Math.floor(seconds));
  return `${Math.floor(total / 60)}:${String(total % 60).padStart(2, "0")}`;
}

/**
 * Playback for one rendered call.
 *
 * The scrub bar is drawn from the audio manifest rather than being a plain
 * progress track: each turn is a segment sized by its real duration and
 * coloured by speaker, so the shape of the call — who talks, for how long,
 * where the silences fall — is legible before you press play, and any segment
 * can be clicked to jump straight to that turn.
 */
function CallPlayer({
  call,
  audioRef,
  time,
  playing,
  onSeek,
}: {
  call: CallAudio;
  audioRef: React.RefObject<HTMLAudioElement | null>;
  time: number;
  playing: boolean;
  onSeek: (seconds: number) => void;
}) {
  const trackRef = useRef<HTMLDivElement>(null);
  const pct = (seconds: number) => `${(seconds / call.duration_s) * 100}%`;

  const toggle = () => {
    const el = audioRef.current;
    if (!el) return;
    if (el.paused) void el.play();
    else el.pause();
  };

  // Clicking the empty space between turns still seeks — the gaps are part of
  // the recording, and scrubbing to "just before that turn" is a real need.
  const seekFromPointer = (clientX: number) => {
    const rect = trackRef.current?.getBoundingClientRect();
    if (!rect || rect.width === 0) return;
    const ratio = (clientX - rect.left) / rect.width;
    onSeek(Math.min(Math.max(ratio, 0), 1) * call.duration_s);
  };

  return (
    <div className="border-b border-border bg-panel-2/60 px-4 py-3">
      <div className="flex items-center gap-3">
        <button
          type="button"
          onClick={toggle}
          aria-label={playing ? "Pause call" : "Play call"}
          className="flex size-8 shrink-0 items-center justify-center rounded-full bg-accent text-accent-ink transition-opacity hover:opacity-90"
        >
          {playing ? (
            <Pause className="size-4" />
          ) : (
            <Play className="size-4 translate-x-px" />
          )}
        </button>

        <div className="min-w-0 flex-1">
          {/* biome-ignore lint/a11y/useKeyWithClickEvents: each turn inside the
              track is a real button, so the track itself is a pointer-only
              convenience for seeking into the gaps between them. */}
          <div
            ref={trackRef}
            onClick={(e) => seekFromPointer(e.clientX)}
            className="relative h-7 w-full cursor-pointer overflow-hidden rounded bg-panel-3"
          >
            {call.turns.map((t) =>
              t.end_s <= t.start_s ? null : (
                <button
                  key={t.index}
                  type="button"
                  onClick={(e) => {
                    e.stopPropagation();
                    onSeek(t.start_s);
                  }}
                  title={`${titleCase(t.speaker)} · turn ${t.index + 1} · ${formatTime(t.start_s)}`}
                  aria-label={`Play turn ${t.index + 1}, ${t.speaker}`}
                  className={cn(
                    "absolute inset-y-0 rounded-[3px] transition-opacity hover:opacity-100",
                    isCustomerSpeaker(t.speaker)
                      ? "bg-info/45 hover:bg-info/70"
                      : "bg-good/45 hover:bg-good/70",
                    time >= t.start_s && time < t.end_s && "opacity-100",
                  )}
                  style={{
                    left: pct(t.start_s),
                    width: pct(t.end_s - t.start_s),
                  }}
                />
              ),
            )}
            <div
              className="pointer-events-none absolute inset-y-0 w-px bg-text"
              style={{ left: pct(time) }}
              aria-hidden
            />
          </div>
        </div>

        <span className="shrink-0 font-mono text-[11px] text-muted tabular-nums">
          {formatTime(time)} / {formatTime(call.duration_s)}
        </span>
      </div>

      <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-[10px] text-faint">
        <span className="flex items-center gap-1.5">
          <span className="size-2 rounded-[2px] bg-info/70" aria-hidden />
          Customer · left channel · {call.voices.customer}
        </span>
        <span className="flex items-center gap-1.5">
          <span className="size-2 rounded-[2px] bg-good/70" aria-hidden />
          Agent · right channel · {call.voices.agent}
        </span>
      </div>
    </div>
  );
}

function Turn({
  turn,
  index,
  isActive,
  onPlay,
}: {
  turn: TranscriptTurn;
  index: number;
  isActive: boolean;
  onPlay?: () => void;
}) {
  const isCustomer = isCustomerSpeaker(turn.speaker);

  return (
    <div
      className={cn(
        "flex w-full",
        isCustomer ? "justify-start" : "justify-end",
      )}
    >
      <div
        className={cn(
          "max-w-[min(680px,88%)] rounded-lg border px-3 py-2 transition-shadow",
          isCustomer
            ? "border-border bg-panel-2"
            : "border-border-2 bg-panel-3",
          isActive && "ring-1 ring-accent",
        )}
      >
        <div className="mb-1 flex items-center gap-2">
          <span
            className={cn(
              "text-[10px] font-semibold tracking-wider uppercase",
              isCustomer ? "text-info" : "text-good",
            )}
          >
            {titleCase(turn.speaker)}
          </span>
          <span className="font-mono text-[10px] text-faint">
            turn {index + 1}
          </span>
          {onPlay ? (
            <button
              type="button"
              onClick={onPlay}
              aria-label={`Play turn ${index + 1}`}
              className="ml-auto flex items-center gap-1 rounded px-1 text-[10px] text-faint transition-colors hover:text-accent"
            >
              <AudioLines className="size-3" />
              play
            </button>
          ) : null}
        </div>
        {turn.text ? (
          <p className="text-[13px] leading-relaxed text-text">{turn.text}</p>
        ) : (
          <p className="text-[13px] text-faint italic">(no speech)</p>
        )}
        <ToolAnnotation turn={turn} />
      </div>
    </div>
  );
}

function TranscriptDetail({
  transcript,
  call,
}: {
  transcript: Transcript;
  call?: CallAudio;
}) {
  const toolTurns = transcript.turns.filter((t) => t.expected_tool).length;
  const endState = Object.entries(transcript.expected_end_state);

  const audioRef = useRef<HTMLAudioElement>(null);
  const [time, setTime] = useState(0);
  const [playing, setPlaying] = useState(false);

  // `timeupdate` fires about 4x a second, which is enough to move a playhead
  // but not to keep the turn highlight honest near a boundary; rAF while
  // playing costs nothing here and makes the highlight track the voice.
  useEffect(() => {
    const el = audioRef.current;
    if (!el || !playing) return;
    let frame = 0;
    const tick = () => {
      setTime(el.currentTime);
      frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [playing]);

  const seek = (seconds: number) => {
    const el = audioRef.current;
    if (!el) return;
    el.currentTime = seconds;
    setTime(seconds);
    void el.play();
  };

  const activeIndex =
    call?.turns.find((t) => time >= t.start_s && time < t.end_s)?.index ?? -1;

  return (
    <Card className="overflow-hidden">
      <CardHeader
        title={transcript.call_id}
        subtitle={`${transcript.turns.length} turns · ${toolTurns} labelled tool call${toolTurns === 1 ? "" : "s"}`}
        action={
          transcript.expected_escalation ? (
            <Badge variant="info">
              <ArrowUpRight className="size-3" />
              escalation expected
            </Badge>
          ) : (
            <Badge variant="outline">contained</Badge>
          )
        }
      />

      {call ? (
        <>
          {/* biome-ignore lint/a11y/useMediaCaption: the transcript beneath is
              the caption — it is the source this audio was rendered from. */}
          <audio
            ref={audioRef}
            src={audioUrl(transcript.call_id)}
            preload="metadata"
            onPlay={() => setPlaying(true)}
            onPause={() => setPlaying(false)}
            onEnded={() => setPlaying(false)}
            onTimeUpdate={(e) => setTime(e.currentTarget.currentTime)}
          />
          <CallPlayer
            call={call}
            audioRef={audioRef}
            time={time}
            playing={playing}
            onSeek={seek}
          />
        </>
      ) : (
        <div className="border-b border-border px-4 py-2 text-[11px] text-faint">
          No rendered audio for this call — run{" "}
          <code className="font-mono text-muted">make audio</code> to synthesize
          it.
        </div>
      )}

      <CardBody className="grid grid-cols-2 gap-4 border-b border-border sm:grid-cols-3">
        <Meta label="Persona">{titleCase(transcript.persona)}</Meta>
        <Meta label="Seed intent">
          <span className="font-mono text-xs">{transcript.seed_intent}</span>
        </Meta>
        <Meta label="Expected end state">
          {endState.length === 0 ? (
            <span className="text-faint">no state change</span>
          ) : (
            <span className="flex flex-wrap gap-1">
              {endState.map(([k, v]) => (
                <Badge key={k} variant="outline">
                  {k} = {typeof v === "string" ? v : JSON.stringify(v)}
                </Badge>
              ))}
            </span>
          )}
        </Meta>
      </CardBody>

      <CardBody className="space-y-3">
        {transcript.turns.map((turn, i) => {
          const segment = call?.turns[i];
          const playable = segment && segment.end_s > segment.start_s;
          return (
            <Turn
              key={i}
              turn={turn}
              index={i}
              isActive={i === activeIndex}
              onPlay={playable ? () => seek(segment.start_s) : undefined}
            />
          );
        })}
      </CardBody>
    </Card>
  );
}

export function TranscriptsPage() {
  const transcripts = useTranscripts();
  const manifest = useAudioManifest();
  const [callId, setCallId] = useState<string | undefined>();

  const list = transcripts.data ?? [];
  const selected =
    list.find((t) => t.call_id === callId) ?? list[0] ?? undefined;

  return (
    <>
      <PageHeader
        title="Synthesized call transcripts"
        description="Labelled calls used as agent fixtures, each rendered into a two-speaker recording by the transcript→audio pipeline (Kokoro TTS, customer panned left, agent right). Play the call or any single turn; every agent turn is annotated with the tool call the agent is expected to make, and whether that call needs an explicit customer confirmation first."
      />

      {transcripts.isPending ? (
        <Loading />
      ) : transcripts.isError ? (
        <ErrorState error={transcripts.error} />
      ) : list.length === 0 ? (
        <Card>
          <Empty title="No transcripts synthesized yet" />
        </Card>
      ) : (
        <div className="grid gap-4 lg:grid-cols-[280px_minmax(0,1fr)]">
          <Card className="h-fit overflow-hidden">
            <CardHeader title="Calls" subtitle={`${list.length} transcripts`} />
            <ListPane
              items={list}
              getKey={(t) => t.call_id}
              isSelected={(t) => t.call_id === selected?.call_id}
              onSelect={(t) => setCallId(t.call_id)}
              renderItem={(t) => {
                const clip = manifest.data?.[t.call_id];
                return (
                  <>
                    <div className="flex items-center justify-between gap-2">
                      <span className="truncate font-mono text-[12px] text-text">
                        {t.call_id}
                      </span>
                      {t.expected_escalation ? (
                        <Badge variant="info">esc</Badge>
                      ) : null}
                    </div>
                    <div className="truncate text-[11px] text-muted">
                      {titleCase(t.persona)}
                    </div>
                    <div className="flex items-center justify-between gap-2">
                      <span className="truncate font-mono text-[10px] text-faint">
                        {t.seed_intent}
                      </span>
                      {clip ? (
                        <span className="flex shrink-0 items-center gap-1 font-mono text-[10px] text-faint">
                          <AudioLines className="size-3" aria-hidden />
                          {formatTime(clip.duration_s)}
                        </span>
                      ) : null}
                    </div>
                  </>
                );
              }}
            />
          </Card>

          {selected ? (
            // Remounted per call so a previous call's playhead can never be
            // shown against a different transcript.
            <TranscriptDetail
              key={selected.call_id}
              transcript={selected}
              call={manifest.data?.[selected.call_id]}
            />
          ) : null}
        </div>
      )}
    </>
  );
}
