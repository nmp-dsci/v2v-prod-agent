/**
 * The run graph: one agent run drawn as the pipeline it actually is.
 *
 * Laid out by turn rather than by force-directed physics — a call is a sequence,
 * and an operator reading it wants to follow the sequence. Within a turn the
 * detectors fan out from the utterance (they read it before the model does,
 * which is the design), the model's tool requests chain through the gate, and
 * the answer closes the turn. The judge closes the run.
 *
 * Gate nodes are clickable: each one carries the audit row behind it, so any
 * decision in the graph opens into its full rule ladder.
 */
import {
  Bot,
  Ear,
  Gavel,
  MessageSquare,
  ShieldCheck,
  Target,
  Waves,
} from "lucide-react";
import type { ComponentType } from "react";
import { useState } from "react";
import type { GraphNode, NodeKind, NodeStatus, RunGraph } from "@/lib/api";
import { useAuditTrace } from "@/lib/api";
import { cn } from "@/lib/utils";
import { Badge } from "@/ui/Badge";
import { RuleLadder } from "@/ui/RuleLadder";
import { Loading } from "@/ui/States";

const ICON: Record<NodeKind, ComponentType<{ className?: string }>> = {
  utterance: Ear,
  signals: Waves,
  intent: Target,
  model: Bot,
  gate: ShieldCheck,
  answer: MessageSquare,
  judge: Gavel,
};

/** Colour carries meaning: a refusal is not an error, unjudged is not a fail. */
const STATUS_RING: Record<NodeStatus, string> = {
  ok: "border-border-2",
  refused: "border-bad/50 bg-bad/5",
  warn: "border-warn/50 bg-warn/5",
  error: "border-bad/60 bg-bad/10",
  pending: "border-border border-dashed",
};

const STATUS_TEXT: Record<NodeStatus, string> = {
  ok: "text-text",
  refused: "text-bad",
  warn: "text-warn",
  error: "text-bad",
  pending: "text-faint",
};

function Node({
  node,
  onSelect,
  selected,
}: {
  node: GraphNode;
  onSelect?: (node: GraphNode) => void;
  selected?: boolean;
}) {
  const Icon = ICON[node.kind];
  const clickable = node.kind === "gate" && node.audit_id !== null;

  return (
    <button
      type="button"
      disabled={!clickable}
      onClick={() => clickable && onSelect?.(node)}
      title={clickable ? "Show the rule ladder for this decision" : undefined}
      className={cn(
        "w-full rounded-md border px-2.5 py-1.5 text-left transition-colors",
        STATUS_RING[node.status],
        "bg-panel",
        clickable && "cursor-pointer hover:border-accent",
        selected && "border-accent bg-panel-3",
      )}
    >
      <div className="flex items-center gap-1.5">
        <Icon className={cn("size-3 shrink-0", STATUS_TEXT[node.status])} />
        <span
          className={cn(
            "truncate font-mono text-[11px]",
            STATUS_TEXT[node.status],
          )}
        >
          {node.label}
        </span>
      </div>
      {node.detail ? (
        <div className="mt-0.5 line-clamp-2 text-[10.5px] leading-snug text-faint">
          {node.detail}
        </div>
      ) : null}
    </button>
  );
}

/** A vertical connector between stages, so the sequence reads as a flow. */
function Arrow({ label }: { label?: string }) {
  return (
    <div className="flex items-center gap-1.5 py-0.5 pl-3">
      <span className="text-faint" aria-hidden>
        ↓
      </span>
      {label ? (
        <span className="text-[9.5px] text-faint">{label}</span>
      ) : null}
    </div>
  );
}

export function RunGraphView({
  graph,
  className,
}: {
  graph: RunGraph;
  className?: string;
}) {
  const [selected, setSelected] = useState<GraphNode | null>(null);
  const trace = useAuditTrace(selected?.audit_id ?? null);

  const turns = [...new Set(graph.nodes.map((n) => n.turn))]
    .filter((t) => t > 0)
    .sort((a, b) => a - b);
  const judge = graph.nodes.find((n) => n.kind === "judge");

  const byKind = (turn: number, kind: NodeKind) =>
    graph.nodes.filter((n) => n.turn === turn && n.kind === kind);

  return (
    <div className={cn("space-y-3", className)}>
      {graph.partial ? (
        <div className="rounded-md border border-warn/30 bg-warn/5 px-3 py-2 text-[12px] text-warn">
          Assembled from audit rows alone — this run predates the narrative
          record, so the speech and detector stages are genuinely absent rather
          than merely unrendered.
        </div>
      ) : null}

      <div className="space-y-2">
        {turns.map((turn) => (
          <div
            key={turn}
            className="rounded-lg border border-border bg-panel-2/40 p-2.5"
          >
            <div className="mb-1.5 text-[10px] font-semibold tracking-wider text-faint uppercase">
              turn {turn}
            </div>

            {byKind(turn, "utterance").map((n) => (
              <Node key={n.id} node={n} />
            ))}

            {/* The detectors read the utterance before the model does. */}
            <Arrow label="screened + classified" />
            <div className="grid gap-1.5 sm:grid-cols-2">
              {[...byKind(turn, "signals"), ...byKind(turn, "intent")].map(
                (n) => (
                  <Node key={n.id} node={n} />
                ),
              )}
            </div>

            <Arrow />
            {byKind(turn, "model").map((n) => (
              <Node key={n.id} node={n} />
            ))}

            {byKind(turn, "gate").map((n) => (
              <div key={n.id}>
                <Arrow label="requests" />
                <Node
                  node={n}
                  onSelect={setSelected}
                  selected={selected?.id === n.id}
                />
                {selected?.id === n.id ? (
                  <div className="mt-1.5 mb-0.5">
                    {trace.isPending ? (
                      <Loading label="Replaying through the gate" className="py-2" />
                    ) : trace.data ? (
                      <RuleLadder trace={trace.data.trace} />
                    ) : null}
                  </div>
                ) : null}
              </div>
            ))}

            <Arrow label="produces" />
            {byKind(turn, "answer").map((n) => (
              <Node key={n.id} node={n} />
            ))}
          </div>
        ))}
      </div>

      {judge ? (
        <div>
          <Arrow label="validated by" />
          <Node node={judge} />
          {judge.status === "pending" ? (
            <p className="mt-1 pl-1 text-[10.5px] text-faint">
              The judge scores the answer after the fact, for monitoring. Its
              verdict never reaches the gate — an LLM opinion inside the
              authorization path is the thing this design exists to avoid.
            </p>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}

/** Compact counts for a header: turns, gate decisions, judged or not. */
export function RunGraphSummary({ graph }: { graph: RunGraph }) {
  const gates = graph.nodes.filter((n) => n.kind === "gate");
  const refused = gates.filter((n) => n.status !== "ok").length;
  return (
    <div className="flex flex-wrap items-center gap-1.5">
      <Badge variant="outline">{graph.turns} turns</Badge>
      <Badge variant="outline">{gates.length} gate decisions</Badge>
      {refused > 0 ? <Badge variant="warning">{refused} refused</Badge> : null}
      <Badge variant={graph.judged ? "success" : "outline"}>
        {graph.judged ? "judged" : "not judged"}
      </Badge>
    </div>
  );
}
