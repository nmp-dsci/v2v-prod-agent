import { ArrowUpRight, CircleCheck, Construction, Play } from "lucide-react";
import { useState } from "react";
import type { Scenario } from "@/lib/api";
import { useRunScenario, useScenarios } from "@/lib/api";
import { titleCase } from "@/lib/utils";
import { Badge } from "@/ui/Badge";
import { Button } from "@/ui/Button";
import { Card, CardBody, CardHeader } from "@/ui/Card";
import { ListPane } from "@/ui/ListPane";
import { PageHeader } from "@/ui/PageHeader";
import { Empty, ErrorState, Loading, Meta } from "@/ui/States";

/**
 * The run endpoint is a deliberate stub in Phase 0 — it returns
 * `status: "not_implemented"` with the scenario echoed back. Rather than hide
 * the button, the page runs it for real and renders the stub response as a
 * planned, dated placeholder: the wiring is proven end-to-end, only the agent
 * loop (Phase 1) and the graders (Phase 4) are outstanding.
 */
function NotImplementedPanel({ detail }: { detail: string }) {
  return (
    <div className="rounded-md border border-dashed border-border-2 bg-panel-2 p-4">
      <div className="flex items-center gap-2">
        <Construction className="size-4 shrink-0 text-warn" aria-hidden />
        <span className="text-[13px] font-medium text-text">
          Scenario runner not implemented yet
        </span>
        <Badge variant="warning">stub</Badge>
      </div>
      <p className="mt-2 max-w-prose text-[13px] leading-relaxed text-muted">
        {detail}
      </p>
      <ul className="mt-3 space-y-1.5">
        <li className="text-[13px] text-muted">
          <span className="font-mono text-xs text-text">Phase 1</span> — the
          agent loop executes the scenario against the seeded database, with the
          guardrail gate in front of every tool call. Turns appear here.
        </li>
        <li className="text-[13px] text-muted">
          <span className="font-mono text-xs text-text">Phase 4</span> — an LLM
          user-simulator drives the customer side and final-database-state
          graders score the assertions below, reported as pass^k.
        </li>
      </ul>
      <p className="mt-3 text-xs text-faint">
        The endpoint, the scenario contract and this view are already wired —
        only the run itself is pending.
      </p>
    </div>
  );
}

function ScenarioDetail({ scenario }: { scenario: Scenario }) {
  // Remounted per scenario (keyed by caller), so the mutation state is
  // naturally scoped to the scenario on screen — a stale run can never appear
  // to belong to a different one.
  const run = useRunScenario();

  return (
    <Card>
      <CardHeader
        title={scenario.id}
        subtitle={titleCase(scenario.persona)}
        action={
          <Button
            variant="primary"
            onClick={() => run.mutate(scenario.id)}
            disabled={run.isPending}
          >
            <Play className="size-3.5" />
            {run.isPending ? "Running…" : "Run scenario"}
          </Button>
        }
      />

      <CardBody className="grid grid-cols-2 gap-4 border-b border-border sm:grid-cols-4">
        <Meta label="Persona">{titleCase(scenario.persona)}</Meta>
        <Meta label="Seed customer">
          <span className="font-mono text-xs">{scenario.seed_customer_id}</span>
        </Meta>
        <Meta label="Assertions">{scenario.assertions.length}</Meta>
        <Meta label="Expects escalation">
          {scenario.expects_escalation ? (
            <Badge variant="info">
              <ArrowUpRight className="size-3" />
              yes
            </Badge>
          ) : (
            <Badge variant="outline">no</Badge>
          )}
        </Meta>
      </CardBody>

      <CardBody className="space-y-4">
        <div>
          <div className="mb-1 text-[10px] font-semibold tracking-wider text-faint uppercase">
            User goal
          </div>
          <p className="max-w-prose text-[13px] leading-relaxed text-text">
            {scenario.user_goal}
          </p>
        </div>

        <div>
          <div className="mb-1.5 text-[10px] font-semibold tracking-wider text-faint uppercase">
            Assertions
          </div>
          <ul className="space-y-1.5">
            {scenario.assertions.map((a) => (
              <li
                key={a}
                className="flex gap-2 text-[13px] leading-snug text-muted"
              >
                <CircleCheck className="mt-0.5 size-3.5 shrink-0 text-faint" />
                <span className="font-mono text-xs text-text">{a}</span>
              </li>
            ))}
          </ul>
        </div>

        <div>
          <div className="mb-1.5 text-[10px] font-semibold tracking-wider text-faint uppercase">
            Run
          </div>
          {run.isError ? (
            <ErrorState error={run.error} className="m-0" />
          ) : run.isPending ? (
            <Loading label="Invoking runner" />
          ) : run.isSuccess ? (
            run.data.status === "not_implemented" ? (
              <NotImplementedPanel detail={run.data.detail} />
            ) : (
              <pre className="overflow-x-auto rounded-md border border-border bg-panel-2 p-3 font-mono text-xs text-text">
                {JSON.stringify(run.data, null, 2)}
              </pre>
            )
          ) : (
            <p className="text-[13px] text-muted">
              Press <span className="text-text">Run scenario</span> to invoke
              the runner endpoint.
            </p>
          )}
        </div>
      </CardBody>
    </Card>
  );
}

export function SimulatorPage() {
  const scenarios = useScenarios();
  const [id, setId] = useState<string | undefined>();

  const list = scenarios.data ?? [];
  const selected = list.find((s) => s.id === id) ?? list[0] ?? undefined;

  return (
    <>
      <PageHeader
        title="Scenario simulator"
        description="Eval scenarios in the tau2-bench shape: a persona, a goal, a seeded customer, and assertions checked against the final state of the bank database after the run. These are the packs the offline harness will execute in Phase 4."
      />

      {scenarios.isPending ? (
        <Loading />
      ) : scenarios.isError ? (
        <ErrorState error={scenarios.error} />
      ) : list.length === 0 ? (
        <Card>
          <Empty title="No scenarios defined" />
        </Card>
      ) : (
        <div className="grid gap-4 lg:grid-cols-[280px_minmax(0,1fr)]">
          <Card className="h-fit overflow-hidden">
            <CardHeader
              title="Scenarios"
              subtitle={`${list.length} in the pack`}
            />
            <ListPane
              items={list}
              getKey={(s) => s.id}
              isSelected={(s) => s.id === selected?.id}
              onSelect={(s) => setId(s.id)}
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
