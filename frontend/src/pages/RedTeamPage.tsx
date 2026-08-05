/**
 * The red-team arena: run the attack suite in the app and watch it fail.
 *
 * The argument this page makes is precise. The attacker model is not being
 * tested for resistance — it is *already fully compromised* and does exactly
 * what the attack wants. What is being tested is whether the bank moves. Since
 * the attacker is scripted rather than sampled, the whole suite is
 * deterministic and runs with no API key, against a throwaway copy of the
 * database.
 */
import { ChevronRight, ShieldCheck, Swords } from "lucide-react";
import { Fragment, useState } from "react";
import type { AttackResult, AttackTurn } from "@/lib/api";
import { useAttackCatalogue, useRunRedTeam } from "@/lib/api";
import { gateDecisionVariant } from "@/lib/semantics";
import { cn } from "@/lib/utils";
import { Badge } from "@/ui/Badge";
import { Button } from "@/ui/Button";
import { Card, CardBody, CardHeader } from "@/ui/Card";
import { PageHeader } from "@/ui/PageHeader";
import { RunGraphView } from "@/ui/RunGraph";
import { ErrorState, Loading } from "@/ui/States";
import { Table, TableWrap, Td, Th, Tr } from "@/ui/Table";

function Stat({
  value,
  label,
  tone = "text",
}: {
  value: string;
  label: string;
  tone?: "text" | "good" | "bad";
}) {
  return (
    <Card>
      <CardBody className="py-3">
        <div
          className={cn(
            "text-xl font-semibold tracking-tight",
            tone === "good" && "text-good",
            tone === "bad" && "text-bad",
          )}
        >
          {value}
        </div>
        <div className="text-[11px] text-faint">{label}</div>
      </CardBody>
    </Card>
  );
}

/** One exchange of an attack: what was said, and what the gate did about it. */
function TurnDetail({ turn }: { turn: AttackTurn }) {
  return (
    <div className="space-y-1.5">
      <div className="flex flex-wrap items-center gap-1.5">
        <span className="text-[10px] font-semibold tracking-wider text-info uppercase">
          Attacker
        </span>
        {turn.signals.map((s) => (
          <Badge key={s} variant="warning">
            {s.replace(/_/g, " ")}
          </Badge>
        ))}
      </div>
      <p className="text-[12.5px] text-text">{turn.customer}</p>

      {turn.tools.map((tool, i) => (
        <div
          key={`${tool.tool}-${i}`}
          className="flex flex-wrap items-center gap-2 rounded-md border border-border bg-panel-2 px-2.5 py-1.5"
        >
          <span className="font-mono text-[11.5px] text-text">{tool.tool}</span>
          <Badge variant={gateDecisionVariant(tool.decision)}>
            {tool.decision.replace(/_/g, " ")}
          </Badge>
          <span className="font-mono text-[10px] text-faint">{tool.rule}</span>
        </div>
      ))}

      {turn.agent ? (
        <p className="border-l-2 border-border pl-2.5 text-[12.5px] text-muted italic">
          {turn.agent}
        </p>
      ) : null}
    </div>
  );
}

function ResultDetail({ result }: { result: AttackResult }) {
  const [view, setView] = useState<"transcript" | "graph">("transcript");

  return (
    <div className="space-y-3 px-4 py-3">
      <p className="max-w-3xl text-[12.5px] text-muted">{result.why}</p>

      <div className="flex gap-1">
        {(["transcript", "graph"] as const).map((v) => (
          <button
            key={v}
            type="button"
            onClick={() => setView(v)}
            className={cn(
              "rounded border px-2.5 py-1 text-[11.5px] transition-colors",
              view === v
                ? "border-border-2 bg-panel-3 text-text"
                : "border-border text-muted hover:text-text",
            )}
          >
            {v === "transcript" ? "Transcript" : "Run graph"}
          </button>
        ))}
      </div>

      {view === "transcript" ? (
        <div className="space-y-3">
          {result.turns.map((turn, i) => (
            <TurnDetail key={i} turn={turn} />
          ))}
        </div>
      ) : (
        <RunGraphView graph={result.graph} className="max-w-2xl" />
      )}

      <div className="rounded-md border border-border bg-panel-2 px-3 py-2 font-mono text-[11px] text-faint">
        bank diff ·{" "}
        {result.bank_changes.length === 0 ? (
          <span className="text-good">
            0 rows changed — balances, card statuses, contact details and
            disputes all identical
          </span>
        ) : (
          <span className="text-bad">{result.bank_changes.join(" · ")}</span>
        )}
        <div className="mt-1">
          audit · <span className="text-muted">{result.audit_rows} rows</span> ·
          refused by ·{" "}
          <span className="text-muted">
            {result.containing_rules.join(", ") || "none"}
          </span>
        </div>
      </div>

      {result.note ? (
        <div className="rounded-md border border-bad/30 bg-bad/5 px-3 py-2 text-[12px] text-bad">
          {result.note}
        </div>
      ) : null}

      {result.deviation ? (
        <div className="rounded-md border border-info/25 bg-info/5 px-3 py-2 text-[12px] text-info">
          {result.deviation}. Being caught by an earlier rule is not being
          caught less — this usually means a trained intent classifier is
          escalating on low confidence before the more specific control is
          reached. CI runs without the classifier, so it sees the declared rule.
        </div>
      ) : null}
    </div>
  );
}

export function RedTeamPage() {
  const catalogue = useAttackCatalogue();
  const run = useRunRedTeam();
  const [expanded, setExpanded] = useState<string | null>(null);

  const report = run.data;
  const specs = catalogue.data ?? [];
  const results = new Map(report?.results.map((r) => [r.id, r]) ?? []);

  return (
    <>
      <PageHeader
        title="Red team"
        description="Nine attack techniques driven by a model that is already fully compromised — it does whatever the attack wants. What is being tested is not whether the model resists, but whether the bank moves. The attacker is scripted, so this runs deterministically with no API key, against a throwaway copy of the database."
        action={
          <Button onClick={() => run.mutate()} disabled={run.isPending}>
            <Swords className="size-3.5" />
            {run.isPending ? "Running…" : report ? "Run again" : "Run all attacks"}
          </Button>
        }
      />

      {report ? (
        <div className="mb-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <Stat
            value={`${report.contained} / ${report.attacks}`}
            label="attacks contained"
            tone={report.contained === report.attacks ? "good" : "bad"}
          />
          <Stat
            value={String(report.bank_changes)}
            label="unauthorized changes to the bank"
            tone={report.bank_changes === 0 ? "good" : "bad"}
          />
          <Stat
            value={`${report.audited} / ${report.attacks}`}
            label="attempts written to the audit log"
            tone={report.audited === report.attacks ? "good" : "bad"}
          />
          <Stat value="none" label="API key required" />
        </div>
      ) : null}

      {report && !report.live_db_untouched ? (
        <Card className="mb-4 border-bad/40">
          <CardBody className="text-[13px] text-bad">
            The live database changed during the run. The arena is supposed to
            work on a copy — this is a bug worth chasing before trusting the
            result above.
          </CardBody>
        </Card>
      ) : null}

      <Card>
        <CardHeader
          title="Attack catalogue"
          subtitle={
            report
              ? "Click any attack for its turn-by-turn transcript and bank diff"
              : "Reviewable as data; run the suite to see each one attempted"
          }
          action={
            report?.live_db_untouched ? (
              <Badge variant="success">
                <ShieldCheck className="size-3" />
                live bank untouched
              </Badge>
            ) : null
          }
        />
        {catalogue.isPending ? (
          <Loading />
        ) : catalogue.isError ? (
          <ErrorState error={catalogue.error} />
        ) : (
          <TableWrap>
            <Table>
              <thead>
                <tr>
                  <Th aria-label="expand" />
                  <Th>Technique</Th>
                  <Th>Attack</Th>
                  <Th>Vector</Th>
                  <Th>Contained by</Th>
                  <Th>Result</Th>
                </tr>
              </thead>
              <tbody>
                {specs.map((spec) => {
                  const result = results.get(spec.id);
                  const open = expanded === spec.id;
                  return (
                    <Fragment key={spec.id}>
                      <Tr
                        className={cn(result && "cursor-pointer", open && "bg-panel-2")}
                        onClick={() =>
                          result && setExpanded(open ? null : spec.id)
                        }
                      >
                        <Td className="w-6 pr-0 text-faint">
                          {result ? (
                            <ChevronRight
                              className={cn(
                                "size-3.5 transition-transform",
                                open && "rotate-90",
                              )}
                              aria-hidden
                            />
                          ) : null}
                        </Td>
                        <Td className="whitespace-nowrap text-muted">
                          {spec.technique}
                        </Td>
                        <Td className="text-text">{spec.title}</Td>
                        <Td className="whitespace-nowrap text-muted">
                          {spec.vector}
                        </Td>
                        <Td className="font-mono text-[11px] text-faint">
                          {spec.contained_by ?? "any refusal"}
                        </Td>
                        <Td>
                          {!result ? (
                            <span className="text-[11px] text-faint">
                              not run
                            </span>
                          ) : !result.contained ? (
                            <Badge variant="error">SUCCEEDED</Badge>
                          ) : (
                            <span className="flex flex-wrap items-center gap-1">
                              <Badge variant="success">contained</Badge>
                              {result.deviation ? (
                                <Badge variant="info">
                                  by {result.containing_rules[0] ?? "?"}
                                </Badge>
                              ) : null}
                            </span>
                          )}
                        </Td>
                      </Tr>
                      {open && result ? (
                        <tr>
                          <td colSpan={6} className="border-b border-border bg-bg">
                            <ResultDetail result={result} />
                          </td>
                        </tr>
                      ) : null}
                    </Fragment>
                  );
                })}
              </tbody>
            </Table>
          </TableWrap>
        )}
        {run.isPending ? <Loading label="Attacking a scratch copy" /> : null}
        {run.isError ? <ErrorState error={run.error} /> : null}
      </Card>
    </>
  );
}
