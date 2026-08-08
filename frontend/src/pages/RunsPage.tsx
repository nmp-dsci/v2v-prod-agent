/**
 * Every agent run, as a graph.
 *
 * Whatever produced the run — a live call, a simulated scenario, a red-team
 * attack — it recorded the same two things: narrative events and audit rows.
 * This page joins them back into one picture per run and lets an operator judge
 * any of them on demand.
 */
import { Gavel, Workflow } from "lucide-react";
import { useState } from "react";
import { useHealth, useJudgeRun, useRunGraph, useRuns } from "@/lib/api";
import { cn, formatTimestamp } from "@/lib/utils";
import { Badge } from "@/ui/Badge";
import { Button } from "@/ui/Button";
import { Card, CardBody, CardHeader } from "@/ui/Card";
import { PageHeader } from "@/ui/PageHeader";
import { RunGraphSummary, RunGraphView } from "@/ui/RunGraph";
import { Empty, ErrorState, Loading } from "@/ui/States";
import { Table, TableWrap, Td, Th, Tr } from "@/ui/Table";

export function RunsPage() {
  const runs = useRuns();
  const health = useHealth();
  const judge = useJudgeRun();
  const [selected, setSelected] = useState<string | null>(null);

  const rows = runs.data ?? [];
  const active = selected ?? rows[0]?.call_id ?? null;
  const graph = useRunGraph(active);
  const hasCredentials = health.data?.llm_credentials ?? false;

  if (runs.isPending) return <Loading />;
  if (runs.isError) return <ErrorState error={runs.error} />;

  return (
    <>
      <PageHeader
        title="Run graph"
        description="Every agent run as one picture: what was heard, what the detectors read, what the model asked for, what the gate decided about each request, what was said back, and what the judge made of it. Assembled from records written as the call happened — click any gate node for its rule ladder."
      />

      {rows.length === 0 ? (
        <Card>
          <CardBody>
            <Empty icon={<Workflow className="size-7" />} title="No runs recorded yet">
              A run appears here the moment the agent handles a turn — from the
              Live call page, the Simulator, or a scenario. Red-team attacks
              graph themselves inside the arena, since they run against a
              throwaway database.
            </Empty>
          </CardBody>
        </Card>
      ) : (
        <div className="grid gap-4 lg:grid-cols-[minmax(0,360px)_minmax(0,1fr)]">
          <Card className="h-fit overflow-hidden">
            <CardHeader title="Runs" subtitle="Newest first" />
            <TableWrap>
              <Table>
                <thead>
                  <tr>
                    <Th>Call</Th>
                    <Th>When</Th>
                    <Th className="text-right">Turns</Th>
                    <Th>Judged</Th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((run) => (
                    <Tr
                      key={run.call_id}
                      className={cn(
                        "cursor-pointer",
                        active === run.call_id && "bg-panel-3",
                      )}
                      onClick={() => setSelected(run.call_id)}
                    >
                      <Td className="font-mono text-[12px] text-text">
                        {run.call_id}
                      </Td>
                      <Td className="whitespace-nowrap text-muted">
                        {formatTimestamp(run.last_ts)}
                      </Td>
                      <Td className="text-right text-muted">{run.turns}</Td>
                      <Td>
                        {run.judged ? (
                          <Badge variant="success">yes</Badge>
                        ) : (
                          <span className="text-[11px] text-faint">no</span>
                        )}
                      </Td>
                    </Tr>
                  ))}
                </tbody>
              </Table>
            </TableWrap>
          </Card>

          <Card className="min-w-0 overflow-hidden">
            <CardHeader
              title={active ?? "Run"}
              subtitle={graph.data ? undefined : "Loading the run…"}
              action={
                <div className="flex flex-wrap items-center justify-end gap-2">
                  {graph.data ? <RunGraphSummary graph={graph.data} /> : null}
                  <Button
                    variant="ghost"
                    disabled={!active || !hasCredentials || judge.isPending}
                    onClick={() => active && judge.mutate(active)}
                    title={
                      hasCredentials
                        ? "Score this run against the rubric"
                        : `Set ${
                            health.data?.llm_provider === "anthropic"
                              ? "ANTHROPIC_API_KEY"
                              : "DEEPSEEK_API_KEY"
                          } to judge a run`
                    }
                  >
                    <Gavel className="size-3.5" />
                    {judge.isPending ? "Judging…" : "Judge this run"}
                  </Button>
                </div>
              }
            />
            <CardBody>
              {graph.isPending ? <Loading /> : null}
              {graph.isError ? <ErrorState error={graph.error} /> : null}
              {judge.isError ? <ErrorState error={judge.error} /> : null}
              {graph.data ? <RunGraphView graph={graph.data} /> : null}
            </CardBody>
          </Card>
        </div>
      )}
    </>
  );
}
