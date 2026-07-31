import { ScrollText } from "lucide-react";
import { useAudit } from "@/lib/api";
import { gateDecisionVariant } from "@/lib/semantics";
import { formatTimestamp } from "@/lib/utils";
import { Badge } from "@/ui/Badge";
import { Card, CardHeader } from "@/ui/Card";
import { PageHeader } from "@/ui/PageHeader";
import { Table, TableWrap, Td, Th, Tr } from "@/ui/Table";
import { Empty, ErrorState, Loading } from "@/ui/States";

function Cell({ value }: { value: string | number | null }) {
  if (value === null || value === "") {
    return <span className="text-faint">—</span>;
  }
  return <span className="font-mono text-xs">{value}</span>;
}

export function AuditPage() {
  const audit = useAudit();
  const rows = audit.data ?? [];

  return (
    <>
      <PageHeader
        title="Audit log"
        description="One row per tool request: what the model asked for, the caller's authorization state at that moment, the gate's decision and the policy rule behind it, and the outcome. This is the CPS 230-shaped record — action, authorization, outcome — and it is written by the gate, not by the model."
        action={
          rows.length > 0 ? (
            <Badge variant="outline">{rows.length} events</Badge>
          ) : null
        }
      />

      <Card>
        <CardHeader
          title="Gate decisions"
          subtitle="Every tool call the agent has attempted, in order"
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
            The audit table is created and queried, but nothing writes to it in
            Phase 0 — there is no agent taking actions yet. Rows appear from
            Phase 1, once the tool loop runs and every request passes through the
            guardrail gate. Each entry will carry the requested action and its
            arguments, the authorization state, the gate decision, the policy
            rule that produced it, the outcome, the model that asked, and the
            OpenTelemetry trace ID linking it to the full call.
          </Empty>
        ) : (
          <TableWrap>
            <Table>
              <thead>
                <tr>
                  <Th>Time</Th>
                  <Th>Call</Th>
                  <Th className="text-right">Turn</Th>
                  <Th>Requested action</Th>
                  <Th>Args</Th>
                  <Th>Authorization</Th>
                  <Th>Decision</Th>
                  <Th>Policy rule</Th>
                  <Th>Outcome</Th>
                  <Th>Model</Th>
                  <Th>Trace</Th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <Tr key={String(r.id)}>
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
                      <Cell value={r.action_args} />
                    </Td>
                    <Td>
                      <Cell value={r.authorization} />
                    </Td>
                    <Td>
                      <Badge variant={gateDecisionVariant(r.gate_decision)}>
                        {r.gate_decision}
                      </Badge>
                    </Td>
                    <Td>
                      <Cell value={r.policy_rule} />
                    </Td>
                    <Td>
                      <Cell value={r.outcome} />
                    </Td>
                    <Td>
                      <Cell value={r.model} />
                    </Td>
                    <Td className="max-w-[160px] truncate">
                      <Cell value={r.trace_id} />
                    </Td>
                  </Tr>
                ))}
              </tbody>
            </Table>
          </TableWrap>
        )}
      </Card>
    </>
  );
}
