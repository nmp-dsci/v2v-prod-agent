/**
 * Operational dashboard, computed from the audit log.
 *
 * The layout encodes a position: containment is never the headline. It sits
 * beside the escalation rate with an explicit note that a high number is a
 * symptom rather than a win — the Klarna lesson from AGENTS.md, rendered rather
 * than merely documented. The tile that *is* prominent is the gate's block
 * rate, because a rise there is the earliest signal that a prompt or model
 * change has regressed.
 */
import {
  Activity,
  ArrowUpRight,
  CircleSlash,
  PhoneCall,
  TriangleAlert,
  Wrench,
} from "lucide-react";
import type { ComponentType } from "react";
import type { Alert, Metrics } from "@/lib/api";
import { useMetrics } from "@/lib/api";
import { gateDecisionVariant } from "@/lib/semantics";
import { formatNumber } from "@/lib/utils";
import { Badge } from "@/ui/Badge";
import { Card, CardBody, CardHeader } from "@/ui/Card";
import { PageHeader } from "@/ui/PageHeader";
import { Empty, ErrorState, Loading } from "@/ui/States";

function percent(value: number | null): string {
  return value === null ? "—" : `${(value * 100).toFixed(1)}%`;
}

function Tile({
  label,
  value,
  icon: Icon,
  note,
}: {
  label: string;
  value: string;
  icon: ComponentType<{ className?: string }>;
  note?: string;
}) {
  return (
    <Card>
      <CardBody className="space-y-1">
        <div className="flex items-center gap-2 text-[11px] text-muted">
          <Icon className="size-3.5 shrink-0" />
          <span className="truncate">{label}</span>
        </div>
        <div className="font-mono text-xl text-text tabular-nums">{value}</div>
        {note ? (
          <p className="text-[11px] leading-snug text-faint">{note}</p>
        ) : null}
      </CardBody>
    </Card>
  );
}

function AlertRow({ alert }: { alert: Alert }) {
  return (
    <div className="flex items-start gap-2.5 border-b border-border px-4 py-2.5 last:border-b-0">
      <TriangleAlert
        className={
          alert.level === "critical"
            ? "mt-0.5 size-4 shrink-0 text-bad"
            : "mt-0.5 size-4 shrink-0 text-warn"
        }
      />
      <div className="min-w-0 space-y-0.5">
        <div className="flex flex-wrap items-center gap-2">
          <Badge variant={alert.level === "critical" ? "error" : "warning"}>
            {alert.level}
          </Badge>
          <span className="font-mono text-[11px] text-muted">
            {alert.metric}
          </span>
        </div>
        <p className="text-[13px] leading-relaxed text-text">{alert.message}</p>
      </div>
    </div>
  );
}

function RuleTable({
  title,
  subtitle,
  rows,
  total,
}: {
  title: string;
  subtitle: string;
  rows: { rule: string; count: number }[];
  total: number;
}) {
  return (
    <Card className="overflow-hidden">
      <CardHeader title={title} subtitle={subtitle} />
      {rows.length === 0 ? (
        <Empty title="Nothing recorded yet" />
      ) : (
        <div>
          {rows.map((row) => (
            <div
              key={row.rule}
              className="flex items-center gap-3 border-b border-border px-4 py-2 last:border-b-0"
            >
              <span className="min-w-0 flex-1 truncate font-mono text-[11px] text-text">
                {row.rule}
              </span>
              {/* Bar rather than a chart library: one dependency-free glance at
                  relative frequency is all this needs. */}
              <span className="hidden h-1.5 w-24 shrink-0 overflow-hidden rounded-full bg-panel-3 sm:block">
                <span
                  className="block h-full rounded-full bg-accent/60"
                  style={{ width: `${(row.count / Math.max(total, 1)) * 100}%` }}
                />
              </span>
              <span className="w-10 shrink-0 text-right font-mono text-[11px] text-muted tabular-nums">
                {formatNumber(row.count)}
              </span>
            </div>
          ))}
        </div>
      )}
    </Card>
  );
}

function Decisions({ metrics }: { metrics: Metrics }) {
  const entries = Object.entries(metrics.decisions).sort((a, b) => b[1] - a[1]);
  const total = entries.reduce((sum, [, count]) => sum + count, 0);

  return (
    <Card className="overflow-hidden">
      <CardHeader
        title="Gate decisions"
        subtitle={`${formatNumber(total)} tool requests`}
      />
      {entries.length === 0 ? (
        <Empty title="No tool requests yet" />
      ) : (
        <CardBody className="flex flex-wrap gap-2">
          {entries.map(([decision, count]) => (
            <span key={decision} className="flex items-center gap-1.5">
              <Badge variant={gateDecisionVariant(decision)}>
                {decision.replace(/_/g, " ")}
              </Badge>
              <span className="font-mono text-[11px] text-muted tabular-nums">
                {formatNumber(count)}
              </span>
            </span>
          ))}
        </CardBody>
      )}
    </Card>
  );
}

export function MonitoringPage() {
  const { data, isPending, isError, error } = useMetrics();

  return (
    <>
      <PageHeader
        title="Monitoring"
        description="Computed from the audit log, not emitted alongside it — so the dashboard and the compliance record cannot disagree about what happened. Traces export to Langfuse over OTLP when an endpoint is configured."
      />

      {isPending ? (
        <Loading label="Reading the audit log" />
      ) : isError ? (
        <ErrorState error={error} />
      ) : (
        <div className="space-y-4">
          {data.alerts.length > 0 ? (
            <Card className="overflow-hidden">
              <CardHeader
                title="Alerts"
                subtitle="Few by design — an alert set nobody trusts is one nobody reads"
              />
              <div>
                {data.alerts.map((alert) => (
                  <AlertRow key={alert.metric} alert={alert} />
                ))}
              </div>
            </Card>
          ) : null}

          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
            <Tile
              label="Calls"
              value={formatNumber(data.calls)}
              icon={PhoneCall}
            />
            <Tile
              label="Gate block rate"
              value={percent(data.block_rate)}
              icon={CircleSlash}
              note="Share of requested actions the gate refused. A rise here is the earliest sign of a prompt or model regression."
            />
            <Tile
              label="Escalation rate"
              value={percent(data.escalation_rate)}
              icon={ArrowUpRight}
              note="Calls that reached a human. Target is a healthy fraction, not zero."
            />
            <Tile
              label="Containment"
              value={percent(data.containment_rate)}
              icon={Activity}
              note="Reported, never optimised. Above 95% usually means the handoff triggers stopped firing."
            />
          </div>

          <Decisions metrics={data} />

          <div className="grid gap-4 lg:grid-cols-2">
            <RuleTable
              title="Policy rules fired"
              subtitle="Which rule decided each request"
              rows={data.top_rules}
              total={data.tool_requests}
            />
            <RuleTable
              title="Why calls escalated"
              subtitle="The reason a human was needed"
              rows={data.escalation_reasons}
              total={data.tool_requests}
            />
          </div>

          <Card className="overflow-hidden">
            <CardHeader
              title="Completed actions"
              subtitle="Tool calls that actually changed something"
            />
            {Object.keys(data.actions).length === 0 ? (
              <Empty title="No actions completed yet" />
            ) : (
              <CardBody className="flex flex-wrap gap-2">
                {Object.entries(data.actions)
                  .sort((a, b) => b[1] - a[1])
                  .map(([action, count]) => (
                    <span key={action} className="flex items-center gap-1.5">
                      <Badge variant="outline">
                        <Wrench className="size-3" />
                        {action}
                      </Badge>
                      <span className="font-mono text-[11px] text-muted tabular-nums">
                        {formatNumber(count)}
                      </span>
                    </span>
                  ))}
              </CardBody>
            )}
          </Card>
        </div>
      )}
    </>
  );
}
