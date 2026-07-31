import { ArrowUpRight, ShieldAlert, Wrench } from "lucide-react";
import { useState } from "react";
import type { Transcript, TranscriptTurn } from "@/lib/api";
import { useTranscripts } from "@/lib/api";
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

function Turn({ turn, index }: { turn: TranscriptTurn; index: number }) {
  const isCustomer = turn.speaker.toLowerCase() === "customer";

  return (
    <div
      className={cn(
        "flex w-full",
        isCustomer ? "justify-start" : "justify-end",
      )}
    >
      <div
        className={cn(
          "max-w-[min(680px,88%)] rounded-lg border px-3 py-2",
          isCustomer
            ? "border-border bg-panel-2"
            : "border-border-2 bg-panel-3",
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

function TranscriptDetail({ transcript }: { transcript: Transcript }) {
  const toolTurns = transcript.turns.filter((t) => t.expected_tool).length;
  const endState = Object.entries(transcript.expected_end_state);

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
        {transcript.turns.map((turn, i) => (
          <Turn key={i} turn={turn} index={i} />
        ))}
      </CardBody>
    </Card>
  );
}

export function TranscriptsPage() {
  const transcripts = useTranscripts();
  const [callId, setCallId] = useState<string | undefined>();

  const list = transcripts.data ?? [];
  const selected =
    list.find((t) => t.call_id === callId) ?? list[0] ?? undefined;

  return (
    <>
      <PageHeader
        title="Synthesized call transcripts"
        description="Labelled calls used as agent fixtures and as the source for the Phase 5 transcript→audio pipeline. Each agent turn is annotated with the tool call the agent is expected to make, and whether that call needs an explicit customer confirmation first."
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
              renderItem={(t) => (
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
                  <div className="truncate font-mono text-[10px] text-faint">
                    {t.seed_intent}
                  </div>
                </>
              )}
            />
          </Card>

          {selected ? (
            <TranscriptDetail key={selected.call_id} transcript={selected} />
          ) : null}
        </div>
      )}
    </>
  );
}
