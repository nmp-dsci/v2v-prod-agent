import { ChevronRight, ScrollText } from "lucide-react";
import { Fragment, useState } from "react";
import { useAudit, useAuditTrace } from "@/lib/api";
import { gateDecisionVariant } from "@/lib/semantics";
import { cn, formatTimestamp } from "@/lib/utils";
import { Badge } from "@/ui/Badge";
import { Card, CardHeader } from "@/ui/Card";
import { PageHeader } from "@/ui/PageHeader";
import { RuleLadder, VerdictBanner } from "@/ui/RuleLadder";
import { Empty, ErrorState, Loading } from "@/ui/States";
import { Table, TableWrap, Td, Th, Tr } from "@/ui/Table";

function Cell({ value }: { value: string | number | null | undefined }) {
  if (value === null || value === undefined || value === "") {
    return <span className="text-faint">—</span>;
  }
  return <span className="font-mono text-xs">{value}</span>;
}

/** Compact `k=v` rendering for the parsed JSON columns. */
function KvCell({ value }: { value: Record<string, unknown> | null }) {
  if (!value || Object.keys(value).length === 0) {
    return <span className="text-faint">—</span>;
  }
  return (
    <span className="font-mono text-[11px] text-muted">
      {Object.entries(value)
        .map(([k, v]) => `${k}=${typeof v === "string" ? v : JSON.stringify(v)}`)
        .join(" ")}
    </span>
  );
}

/** The drill-down: the recorded decision replayed through the pure gate. */
function TraceRow({ auditId }: { auditId: number }) {
  const trace = useAuditTrace(auditId);
  return (
    <div className="space-y-2 px-3 py-3">
      {trace.isPending ? <Loading label="Replaying through the gate" /> : null}
      {trace.isError ? <ErrorState error={trace.error} /> : null}
      {trace.data ? (
        <>
          <div className="flex flex-wrap items-center gap-1.5">
            {trace.data.matches_record ? (
              <Badge variant="success">replay matches the record</Badge>
            ) : (
              <Badge variant="error">replay diverges from the record</Badge>
            )}
            {trace.data.reconstructed ? (
              <Badge variant="warning">reconstructed — partial context</Badge>
            ) : (
              <Badge variant="outline">exact snapshot</Badge>
            )}
          </div>
          <RuleLadder trace={trace.data.trace} />
          <VerdictBanner trace={trace.data.trace} />
        </>
      ) : null}
    </div>
  );
}

export function AuditPage() {
  const audit = useAudit();
  const rows = audit.data ?? [];
  const [expanded, setExpanded] = useState<number | null>(null);

  return (
    <>
      <PageHeader
        title="Audit log"
        description="One row per tool request: what the model asked for, the caller's authorization state at that moment, the gate's decision and the policy rule behind it, and the outcome. Click any row to replay the decision through the pure gate and see the full rule ladder — the record stays minimal, the explanation is recomputed from the same function that produced it."
        action={
          rows.length > 0 ? (
            <Badge variant="outline">{rows.length} events</Badge>
          ) : null
        }
      />

      <Card>
        <CardHeader
          title="Gate decisions"
          subtitle="Every tool call the agent has attempted, in order — click a row for its rule ladder"
        />
        {audit.isPending ? (
          <Loading />
        ) : audit.isError ? (
          <ErrorState error={audit.error} />
        ) : rows.length === 0 ? (
          <Empty
            icon={<ScrollText className="size-7" />}
            title="No audit events yet"
          >
            Rows appear the moment the agent attempts a tool call — from the
            Live call page, the Simulator, or the Red team arena. Each entry
            carries the requested action and its arguments, the authorization
            state, the gate decision, the policy rule that produced it, and the
            outcome — and each replays through the gate on click.
          </Empty>
        ) : (
          <TableWrap>
            <Table>
              <thead>
                <tr>
                  <Th aria-label="expand" />
                  <Th>Time</Th>
                  <Th>Call</Th>
                  <Th className="text-right">Turn</Th>
                  <Th>Requested action</Th>
                  <Th>Args</Th>
                  <Th>Decision</Th>
                  <Th>Policy rule</Th>
                  <Th>Outcome</Th>
                  <Th>Model</Th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <Fragment key={r.id}>
                    <Tr
                      className={cn(
                        "cursor-pointer",
                        expanded === r.id && "bg-panel-2",
                      )}
                      onClick={() =>
                        setExpanded(expanded === r.id ? null : r.id)
                      }
                    >
                      <Td className="w-6 pr-0 text-faint">
                        <ChevronRight
                          className={cn(
                            "size-3.5 transition-transform",
                            expanded === r.id && "rotate-90",
                          )}
                          aria-hidden
                        />
                      </Td>
                      <Td className="whitespace-nowrap text-muted">
                        {formatTimestamp(r.ts)}
                      </Td>
                      <Td>
                        <Cell value={r.call_id} />
                      </Td>
                      <Td className="text-right">
                        <Cell value={r.turn} />
                      </Td>
                      <Td className="font-mono text-[13px] whitespace-nowrap text-text">
                        {r.requested_action}
                      </Td>
                      <Td className="max-w-[280px] truncate">
                        <KvCell value={r.action_args} />
                      </Td>
                      <Td>
                        <Badge variant={gateDecisionVariant(r.gate_decision)}>
                          {r.gate_decision.replace(/_/g, " ")}
                        </Badge>
                      </Td>
                      <Td>
                        <Cell value={r.policy_rule} />
                      </Td>
                      <Td>
                        <Cell value={r.outcome} />
                      </Td>
                      <Td className="max-w-[160px] truncate">
                        <Cell value={r.model} />
                      </Td>
                    </Tr>
                    {expanded === r.id ? (
                      <tr>
                        <td colSpan={10} className="border-b border-border bg-bg">
                          <TraceRow auditId={r.id} />
                        </td>
                      </tr>
                    ) : null}
                  </Fragment>
                ))}
              </tbody>
            </Table>
          </TableWrap>
        )}
      </Card>
    </>
  );
}
