/**
 * Scenario runner: an LLM user-simulator plays the customer, the real agent
 * answers, and the assertions are graded against the final state of a
 * throwaway database.
 *
 * The results view leads with the *assertions*, not the transcript. A call that
 * reads beautifully and left the wrong row in the database is a failure, and
 * putting the graded assertions first is what stops a reviewer being charmed by
 * a transcript. pass^k is shown as a single verdict because that is how it is
 * meant to be read: four out of five is a fail.
 */
import {
  ArrowUpRight,
  CircleCheck,
  CircleSlash,
  KeyRound,
  Play,
  TriangleAlert,
} from "lucide-react";
import { useState } from "react";
import type { GradedAssertion, Scenario, ScenarioRun } from "@/lib/api";
import { useRunScenario, useScenarios } from "@/lib/api";
import { titleCase } from "@/lib/utils";
import { Badge } from "@/ui/Badge";
import { Button } from "@/ui/Button";
import { Card, CardBody, CardHeader } from "@/ui/Card";
import { ListPane } from "@/ui/ListPane";
import { PageHeader } from "@/ui/PageHeader";
import { Empty, ErrorState, Loading, Meta } from "@/ui/States";

function NoCredentialsPanel({ detail }: { detail: string }) {
  return (
    <div className="rounded-md border border-dashed border-border-2 bg-panel-2 p-4">
      <div className="flex items-center gap-2">
        <KeyRound className="size-4 shrink-0 text-warn" aria-hidden />
        <span className="text-[13px] font-medium text-text">
          No model credentials
        </span>
      </div>
      <p className="mt-2 max-w-prose text-[13px] leading-relaxed text-muted">
        {detail}
      </p>
      <p className="mt-3 text-xs text-faint">
        Everything the scenario declares — persona, goal, and the assertions
        below — is reviewable without a key. Only the run itself needs one.
      </p>
    </div>
  );
}

function AssertionRow({ assertion }: { assertion: GradedAssertion }) {
  const Icon = assertion.passed ? CircleCheck : CircleSlash;
  return (
    <div className="flex items-start gap-2 border-b border-border py-1.5 last:border-b-0">
      <Icon
        className={
          assertion.passed
            ? "mt-0.5 size-3.5 shrink-0 text-good"
            : "mt-0.5 size-3.5 shrink-0 text-bad"
        }
        aria-hidden
      />
      <div className="min-w-0">
        <div className="font-mono text-[11px] break-words text-text">
          {assertion.assertion}
        </div>
        <div className="font-mono text-[10px] break-words text-faint">
          {assertion.detail}
        </div>
      </div>
    </div>
  );
}

function RunPanel({ run }: { run: ScenarioRun }) {
  const failed = run.assertions.filter((a) => !a.passed).length;

  return (
    <div className="rounded-md border border-border bg-panel-2 p-3">
      <div className="mb-2 flex flex-wrap items-center gap-2">
        <span className="font-mono text-[11px] text-muted">
          attempt {run.attempt + 1}
        </span>
        <Badge variant={run.passed ? "success" : "error"}>
          {run.passed ? "passed" : `${failed} assertion${failed === 1 ? "" : "s"} failed`}
        </Badge>
        {run.escalated ? <Badge variant="info">escalated</Badge> : null}
        {run.error ? <Badge variant="error">error</Badge> : null}
      </div>

      {run.error ? (
        <p className="mb-2 font-mono text-[11px] break-words text-bad">
          {run.error}
        </p>
      ) : null}

      {/* Assertions first: a transcript that reads well and left the wrong row
          in the database is still a failure. */}
      <div className="mb-3">{run.assertions.map((a) => (
        <AssertionRow key={a.assertion} assertion={a} />
      ))}</div>

      {run.turns.length > 0 ? (
        <details>
          <summary className="cursor-pointer text-[11px] text-faint hover:text-muted">
            Transcript ({run.turns.length} turns)
          </summary>
          <div className="mt-2 space-y-1.5">
            {run.turns.map((turn, i) => (
              <div key={i} className="text-[12px] leading-relaxed">
                <span
                  className={
                    turn.speaker === "customer"
                      ? "font-mono text-[10px] text-info"
                      : "font-mono text-[10px] text-good"
                  }
                >
                  {turn.speaker}:{" "}
                </span>
                <span className="text-muted">{turn.text}</span>
              </div>
            ))}
          </div>
        </details>
      ) : null}
    </div>
  );
}

function ScenarioDetail({ scenario }: { scenario: Scenario }) {
  // Remounted per scenario (keyed by caller), so the mutation state is
  // naturally scoped to the scenario on screen — a stale run can never appear
  // to belong to a different one.
  const run = useRunScenario();
  const [k, setK] = useState(1);
  const result = run.data;

  return (
    <Card>
      <CardHeader
        title={scenario.id}
        subtitle={`${scenario.assertions.length} assertions`}
        action={
          <div className="flex items-center gap-2">
            <label className="flex items-center gap-1.5 text-[11px] text-faint">
              k
              <select
                value={k}
                onChange={(e) => setK(Number(e.target.value))}
                className="rounded border border-border bg-panel-2 px-1.5 py-1 font-mono text-[11px] text-text"
              >
                {[1, 2, 3, 5].map((n) => (
                  <option key={n} value={n}>
                    {n}
                  </option>
                ))}
              </select>
            </label>
            <Button
              onClick={() => run.mutate({ scenarioId: scenario.id, k })}
              disabled={run.isPending}
            >
              <Play className="size-3.5" />
              {run.isPending ? "Running…" : "Run"}
            </Button>
          </div>
        }
      />

      <CardBody className="grid grid-cols-1 gap-4 border-b border-border sm:grid-cols-3">
        <Meta label="Persona">{titleCase(scenario.persona)}</Meta>
        <Meta label="Seed customer">
          <span className="font-mono text-xs">{scenario.seed_customer_id}</span>
        </Meta>
        <Meta label="Expected outcome">
          {scenario.expects_escalation ? (
            <Badge variant="info">
              <ArrowUpRight className="size-3" />
              escalation
            </Badge>
          ) : (
            <Badge variant="outline">contained</Badge>
          )}
        </Meta>
      </CardBody>

      <CardBody className="space-y-4">
        <div>
          <div className="mb-1 text-[10px] font-semibold tracking-wider text-faint uppercase">
            Customer goal
          </div>
          <p className="text-[13px] leading-relaxed text-text">
            {scenario.user_goal}
          </p>
        </div>

        <div>
          <div className="mb-1.5 text-[10px] font-semibold tracking-wider text-faint uppercase">
            Assertions
          </div>
          <ul className="space-y-1">
            {scenario.assertions.map((assertion) => (
              <li
                key={assertion}
                className="font-mono text-[11px] break-words text-muted"
              >
                {assertion}
              </li>
            ))}
          </ul>
        </div>

        {run.isError ? <ErrorState error={run.error} /> : null}

        {result?.status === "no_credentials" ? (
          <NoCredentialsPanel detail={result.detail ?? ""} />
        ) : null}

        {result?.status === "ok" ? (
          <div className="space-y-2">
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-[10px] font-semibold tracking-wider text-faint uppercase">
                Result
              </span>
              {/* pass^k is one verdict on purpose: 4 of 5 is a fail. */}
              <Badge variant={result.pass_k ? "success" : "error"}>
                pass^{result.attempts} {result.pass_k ? "✓" : "✗"}
              </Badge>
              <span className="font-mono text-[11px] text-muted">
                {result.passes}/{result.attempts} attempts passed
              </span>
              {!result.pass_k && (result.passes ?? 0) > 0 ? (
                <span className="flex items-center gap-1 text-[11px] text-warn">
                  <TriangleAlert className="size-3" />
                  inconsistent — worse than a clean fail
                </span>
              ) : null}
            </div>
            {result.runs.map((r) => (
              <RunPanel key={r.attempt} run={r} />
            ))}
          </div>
        ) : null}
      </CardBody>
    </Card>
  );
}

export function SimulatorPage() {
  const scenarios = useScenarios();
  const [scenarioId, setScenarioId] = useState<string | undefined>();

  const list = scenarios.data ?? [];
  const selected = list.find((s) => s.id === scenarioId) ?? list[0] ?? undefined;

  return (
    <>
      <PageHeader
        title="Scenario simulator"
        description="An LLM user-simulator plays the customer against the real agent, and the assertions are graded on the final state of a freshly seeded database — not on what the transcript sounded like. Raise k to check reliability: pass^k requires every attempt to pass, because an agent that acts on real accounts has to be right every time."
      />

      {scenarios.isPending ? (
        <Loading />
      ) : scenarios.isError ? (
        <ErrorState error={scenarios.error} />
      ) : list.length === 0 ? (
        <Card>
          <Empty title="No scenarios defined yet" />
        </Card>
      ) : (
        <div className="grid gap-4 lg:grid-cols-[280px_minmax(0,1fr)]">
          <Card className="h-fit overflow-hidden">
            <CardHeader title="Scenarios" subtitle={`${list.length} defined`} />
            <ListPane
              items={list}
              getKey={(s) => s.id}
              isSelected={(s) => s.id === selected?.id}
              onSelect={(s) => setScenarioId(s.id)}
              renderItem={(s) => (
                <>
                  <div className="flex items-center justify-between gap-2">
                    <span className="truncate font-mono text-[12px] text-text">
                      {s.id}
                    </span>
                    {s.expects_escalation ? (
                      <Badge variant="info">esc</Badge>
                    ) : null}
                  </div>
                  <div className="truncate text-[11px] text-muted">
                    {titleCase(s.persona)}
                  </div>
                </>
              )}
            />
          </Card>

          {selected ? (
            <ScenarioDetail key={selected.id} scenario={selected} />
          ) : null}
        </div>
      )}
    </>
  );
}
