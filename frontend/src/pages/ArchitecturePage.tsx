/**
 * The architecture atlas: everything built, and where to watch it work.
 *
 * Two halves. The runtime map is the journey one query takes — click any node
 * to open the component behind it. The component list below is that same map as
 * a catalogue: what each part is, the files it consists of, the tests covering
 * it, and the console page where you can see it running.
 *
 * The whole page is served from `architecture.snapshot()`, which checks that
 * every declared path and test suite actually exists. A component whose files
 * have moved shows as unverified rather than quietly describing code that is
 * no longer there.
 */
import { CheckCircle2, CircleAlert, ExternalLink, Network } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import type { ArchComponent, Architecture } from "@/lib/api";
import { useArchitecture } from "@/lib/api";
import { cn } from "@/lib/utils";
import { Badge } from "@/ui/Badge";
import { Card, CardBody, CardHeader } from "@/ui/Card";
import { PageHeader } from "@/ui/PageHeader";
import { ErrorState, Loading } from "@/ui/States";

/** The runtime map's rows, top to bottom — the order a query moves through. */
const LAYERS: { id: string; label: string; note: string }[] = [
  { id: "input", label: "Hear", note: "Speech in, with a confidence the gate can use" },
  {
    id: "detect",
    label: "Read",
    note: "Deterministic detectors run before the model sees a word",
  },
  {
    id: "decide",
    label: "Decide",
    note: "The model may request anything; the gate decides what runs",
  },
  { id: "act", label: "Act", note: "The only paths to the bank, and the refusal path" },
  { id: "record", label: "Record", note: "What happened, written down as it happened" },
  { id: "output", label: "Speak", note: "Answer or refusal, said out loud" },
];

function EnvironmentStrip({ arch }: { arch: Architecture }) {
  const env = arch.environment;
  const chips: { label: string; ok: boolean }[] = [
    { label: "bank seeded", ok: env.db_seeded },
    { label: "intent model trained", ok: env.intent_model_trained },
    { label: "call audio rendered", ok: env.call_audio_rendered },
    { label: `${env.llm_provider} credentials`, ok: env.llm_credentials },
    ...Object.entries(env.extras).map(([name, ok]) => ({
      label: `${name} extra`,
      ok,
    })),
  ];

  return (
    <Card className="mb-4">
      <CardBody className="space-y-3 py-3">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
          <span className="text-[10px] font-semibold tracking-wider text-faint uppercase">
            Phases
          </span>
          {arch.phases.map((p) => (
            <span
              key={p.number}
              title={p.covers}
              className="text-[11.5px] text-muted"
            >
              <span className="font-mono text-good">{p.number}</span> {p.title}
            </span>
          ))}
        </div>

        <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
          <span className="text-[10px] font-semibold tracking-wider text-faint uppercase">
            This checkout
          </span>
          {chips.map((chip) => (
            <Badge key={chip.label} variant={chip.ok ? "success" : "outline"}>
              {chip.ok ? "✓" : "—"} {chip.label}
            </Badge>
          ))}
          <span className="ml-auto text-[11px] text-faint">
            {arch.totals.verified}/{arch.totals.components} components verified ·{" "}
            {arch.totals.lines.toLocaleString()} lines
          </span>
        </div>

        {env.limits.length > 0 ? (
          <ul className="space-y-1 border-t border-border pt-2.5">
            {env.limits.map((limit) => (
              <li key={limit} className="flex gap-2 text-[12px] text-muted">
                <CircleAlert className="mt-0.5 size-3.5 shrink-0 text-warn" />
                {limit}
              </li>
            ))}
          </ul>
        ) : null}
      </CardBody>
    </Card>
  );
}

function RuntimeMap({
  arch,
  selected,
  onSelect,
}: {
  arch: Architecture;
  selected: string | null;
  onSelect: (componentId: string) => void;
}) {
  return (
    <Card className="mb-4">
      <CardHeader
        title="Runtime map"
        subtitle="The journey one query takes — click a node to open the component behind it"
      />
      <CardBody className="space-y-1">
        {LAYERS.map((layer, i) => {
          const nodes = arch.flow.nodes.filter((n) => n.layer === layer.id);
          if (nodes.length === 0) return null;
          return (
            <div key={layer.id}>
              {i > 0 ? (
                <div className="py-1 pl-[76px] text-faint" aria-hidden>
                  ↓
                </div>
              ) : null}
              <div className="grid gap-2 sm:grid-cols-[68px_minmax(0,1fr)]">
                <div className="pt-1.5">
                  <div className="text-[10px] font-semibold tracking-wider text-faint uppercase">
                    {layer.label}
                  </div>
                </div>
                <div>
                  <div className="flex flex-wrap gap-1.5">
                    {nodes.map((node) => {
                      const active = selected === node.component;
                      const isGate = node.id === "gate";
                      return (
                        <button
                          key={node.id}
                          type="button"
                          onClick={() => onSelect(node.component)}
                          className={cn(
                            "rounded-md border px-2.5 py-1.5 font-mono text-[11px] transition-colors",
                            active
                              ? "border-accent bg-panel-3 text-text"
                              : "border-border bg-panel text-muted hover:border-border-2 hover:text-text",
                            // The gate is the row that carries the argument, so
                            // it is the one thing on this map drawn emphatically.
                            isGate &&
                              !active &&
                              "border-good/50 bg-good/5 font-semibold text-good",
                          )}
                        >
                          {node.label}
                        </button>
                      );
                    })}
                  </div>
                  <div className="mt-1 text-[10.5px] text-faint">{layer.note}</div>
                </div>
              </div>
            </div>
          );
        })}
      </CardBody>
    </Card>
  );
}

function ComponentCard({
  component,
  selected,
  onSelect,
}: {
  component: ArchComponent;
  selected: boolean;
  onSelect: () => void;
}) {
  const verified = component.code_present && component.tests_present;
  return (
    <button
      type="button"
      onClick={onSelect}
      className={cn(
        "rounded-lg border p-3 text-left transition-colors",
        selected
          ? "border-accent bg-panel-3"
          : "border-border bg-panel hover:border-border-2",
      )}
    >
      <div className="flex items-center gap-2">
        {verified ? (
          <CheckCircle2 className="size-3.5 shrink-0 text-good" />
        ) : (
          <CircleAlert className="size-3.5 shrink-0 text-bad" />
        )}
        <span className="text-[13px] font-medium text-text">{component.name}</span>
        <Badge variant="outline">phase {component.phase}</Badge>
      </div>

      <p className="mt-1.5 text-[12px] leading-snug text-muted">
        {component.summary}
      </p>

      <div className="mt-2 space-y-0.5 font-mono text-[10px] text-faint">
        {component.paths.map((path) => (
          <div key={path} className="truncate">
            {path}
          </div>
        ))}
      </div>

      <div className="mt-2 flex flex-wrap items-center gap-1.5">
        {component.tests.map((test) => (
          <Badge key={test} variant="outline">
            {test.replace("tests/", "")}
          </Badge>
        ))}
        <Badge variant="outline">{component.lines} lines</Badge>
        {!verified ? (
          <Badge variant="error">
            {component.code_present ? "tests missing" : "source missing"}
          </Badge>
        ) : null}
      </div>

      {component.console ? (
        <Link
          to={component.console}
          onClick={(e) => e.stopPropagation()}
          className="mt-2 inline-flex items-center gap-1 text-[11.5px] text-accent hover:underline"
        >
          <ExternalLink className="size-3" />
          See it in action · {component.console_label}
        </Link>
      ) : null}
    </button>
  );
}

/** What changes when this is deployed — and the one row that does not. */
function DeploymentView() {
  const rows: [string, string, string][] = [
    ["Bank of record", "SQLite (store.py)", "Core banking over mTLS"],
    ["Audit log", "SQLite table", "Append-only, WORM, 7-year retention"],
    ["Sessions", "In-process dict", "Redis"],
    ["Guardrail gate", "guardrails/gate.py", "Identical — pure function, no I/O"],
    ["Telephony", "Local mic + speakers", "SIP / contact-centre platform"],
    [
      "Model",
      "DeepSeek or Anthropic API (LLM_PROVIDER)",
      "Same, or Bedrock in-region",
    ],
    ["Vector store", "BM25 in-process", "Managed vector DB"],
  ];

  return (
    <Card>
      <CardHeader
        title="Deployed"
        subtitle="What changes, and the one row that does not"
      />
      <CardBody className="space-y-3">
        <div className="overflow-x-auto">
          <table className="w-full border-collapse text-[12.5px]">
            <thead>
              <tr>
                {["Component", "Local demo", "Deployed"].map((h) => (
                  <th
                    key={h}
                    className="border-b border-border px-2 py-1.5 text-left text-[10px] font-semibold tracking-wider text-faint uppercase"
                  >
                    {h}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map(([name, local, deployed]) => (
                <tr
                  key={name}
                  className={cn(
                    "border-b border-border/60",
                    name === "Guardrail gate" && "bg-good/5",
                  )}
                >
                  <td className="px-2 py-1.5 text-text">{name}</td>
                  <td className="px-2 py-1.5 font-mono text-[11px] text-muted">
                    {local}
                  </td>
                  <td className="px-2 py-1.5 text-muted">{deployed}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="max-w-3xl text-[12.5px] text-muted">
          The row that matters is the gate. It is a pure function of (request,
          state, policy), so it is identical in a unit test, in this demo, and in
          production — there is no “but in production it also has to…” clause
          anywhere in the safety argument. Full detail, including failure modes
          and the CPS 230 mapping, is in{" "}
          <code className="font-mono text-text">docs/architecture.md</code>.
        </p>
      </CardBody>
    </Card>
  );
}

export function ArchitecturePage() {
  const arch = useArchitecture();
  const [selected, setSelected] = useState<string | null>(null);
  const [tab, setTab] = useState<"built" | "deployed">("built");

  if (arch.isPending) return <Loading />;
  if (arch.isError) return <ErrorState error={arch.error} />;
  if (!arch.data) return null;

  const data = arch.data;
  const components = selected
    ? [
        ...data.components.filter((c) => c.id === selected),
        ...data.components.filter((c) => c.id !== selected),
      ]
    : data.components;

  return (
    <>
      <PageHeader
        title="Architecture"
        description="What is built, where it lives, how it is proven, and where to watch it run. Every component below declares its own source files and test suites, and this page checks they exist — so it cannot quietly describe code that has moved."
        action={
          <div className="flex gap-1.5">
            {(["built", "deployed"] as const).map((t) => (
              <button
                key={t}
                type="button"
                onClick={() => setTab(t)}
                className={cn(
                  "rounded-md border px-3 py-1.5 text-[12px] transition-colors",
                  tab === t
                    ? "border-border-2 bg-panel-3 text-text"
                    : "border-border text-muted hover:text-text",
                )}
              >
                {t === "built" ? "What's built" : "Deployed"}
              </button>
            ))}
          </div>
        }
      />

      {tab === "deployed" ? (
        <DeploymentView />
      ) : (
        <>
          <EnvironmentStrip arch={data} />
          <RuntimeMap
            arch={data}
            selected={selected}
            onSelect={(id) => setSelected(id === selected ? null : id)}
          />

          <Card>
            <CardHeader
              title="Components"
              subtitle={
                selected
                  ? "Selected component first — click again to clear"
                  : "Every part of the system, with its code, its tests, and where to see it work"
              }
              action={
                <Badge variant="outline">
                  <Network className="size-3" />
                  {data.totals.components} components
                </Badge>
              }
            />
            <CardBody className="grid gap-2.5 sm:grid-cols-2 xl:grid-cols-3">
              {components.map((component) => (
                <ComponentCard
                  key={component.id}
                  component={component}
                  selected={selected === component.id}
                  onSelect={() =>
                    setSelected(selected === component.id ? null : component.id)
                  }
                />
              ))}
            </CardBody>
          </Card>
        </>
      )}
    </>
  );
}
