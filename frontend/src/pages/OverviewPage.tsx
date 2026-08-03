import {
  AudioLines,
  BookOpen,
  CircleCheck,
  CircleDashed,
  CreditCard,
  FlaskConical,
  MessagesSquare,
  Receipt,
  ScrollText,
  ShieldCheck,
  Users,
  Wallet,
} from "lucide-react";
import type { ComponentType, ReactNode } from "react";
import { useHealth, useOverview, type Overview } from "@/lib/api";
import { formatNumber } from "@/lib/utils";
import { Badge } from "@/ui/Badge";
import { Card, CardBody, CardHeader } from "@/ui/Card";
import { PageHeader } from "@/ui/PageHeader";
import { ErrorState, Loading } from "@/ui/States";

const STATS: {
  key: keyof Overview;
  label: string;
  icon: ComponentType<{ className?: string }>;
}[] = [
  { key: "customers", label: "Customers", icon: Users },
  { key: "accounts", label: "Accounts", icon: Wallet },
  { key: "cards", label: "Cards", icon: CreditCard },
  { key: "transactions", label: "Transactions", icon: Receipt },
  { key: "transcripts", label: "Transcripts", icon: MessagesSquare },
  { key: "calls_with_audio", label: "Calls with audio", icon: AudioLines },
  { key: "kb_docs", label: "KB docs", icon: BookOpen },
  { key: "scenarios", label: "Scenarios", icon: FlaskConical },
  { key: "tools", label: "Tools", icon: ShieldCheck },
  { key: "audit_events", label: "Audit events", icon: ScrollText },
];

const DONE = [
  "Repo scaffold, uv toolchain, ruff + mypy strict, pytest",
  "Mock core-banking schema (customers, accounts, cards, transactions, audit) on SQLite",
  "Deterministic fixture seed + reseed endpoint",
  "Synthesized knowledge-base docs and labelled call transcripts",
  "Permissible-action matrix declared as typed tool specs",
  "Eval scenario packs in the tau2-bench shape",
  "FastAPI admin API + this review console",
];

const NEXT = [
  ["Phase 1", "Text agent core: tool loop, bank tools, guardrail gate v1, escalation"],
  ["Phase 2", "RAG: KB ingestion, retrieval, search_kb tool, grounding checks"],
  ["Phase 3", "Intent classifier + out-of-scope detector feeding gate confidence"],
  ["Phase 4", "Offline evals: user simulator, final-state graders, pass^k, red team"],
  ["Phase 5", "Voice: transcript→audio pipeline, then the realtime STT/TTS loop"],
  ["Phase 6", "Online: OTel → Langfuse, nightly judge sampling, dashboards, Docker"],
];

function StatCard({
  label,
  value,
  icon: Icon,
}: {
  label: string;
  value: number;
  icon: ComponentType<{ className?: string }>;
}) {
  return (
    <Card className="p-3">
      <div className="flex items-center gap-2 text-[11px] font-medium tracking-wide text-muted uppercase">
        <Icon className="size-3.5 shrink-0" />
        <span className="truncate">{label}</span>
      </div>
      <div className="mt-1.5 font-mono text-2xl leading-none text-text tabular-nums">
        {formatNumber(value)}
      </div>
    </Card>
  );
}

function HealthPanel() {
  const { data, isPending, isError, error } = useHealth();

  if (isPending) return <Loading label="Checking API" />;
  if (isError) return <ErrorState error={error} />;

  const rows: [string, ReactNode][] = [
    [
      "API",
      <Badge key="s" variant={data.status === "ok" ? "success" : "warning"}>
        {data.status}
      </Badge>,
    ],
    ["Version", <span key="v" className="font-mono text-xs">{data.version}</span>],
    [
      "Database",
      <span key="db" className="flex items-center gap-2">
        <Badge variant={data.db_exists ? "success" : "error"}>
          {data.db_exists ? "present" : "missing"}
        </Badge>
        <span className="truncate font-mono text-xs text-muted">
          {data.db_path}
        </span>
      </span>,
    ],
    [
      "LLM credentials",
      <Badge key="c" variant={data.llm_credentials ? "success" : "warning"}>
        {data.llm_credentials ? "configured" : "absent"}
      </Badge>,
    ],
    ["Agent model", <span key="m1" className="font-mono text-xs">{data.models.agent}</span>],
    ["Judge model", <span key="m2" className="font-mono text-xs">{data.models.judge}</span>],
    ["Fast model", <span key="m3" className="font-mono text-xs">{data.models.fast}</span>],
  ];

  return (
    <dl className="divide-y divide-border/60">
      {rows.map(([label, value]) => (
        <div
          key={label}
          className="flex items-center justify-between gap-4 px-4 py-2"
        >
          <dt className="shrink-0 text-[13px] text-muted">{label}</dt>
          <dd className="min-w-0 text-right text-[13px] text-text">{value}</dd>
        </div>
      ))}
    </dl>
  );
}

export function OverviewPage() {
  const { data, isPending, isError, error } = useOverview();

  return (
    <>
      <PageHeader
        title="Overview"
        description="Phase 0 review console for the voice-to-voice banking agent. Everything below is data the agent will act on in Phase 1 — the mock core-banking database, the synthesized knowledge base and call transcripts, and the permissible-action matrix the guardrail gate enforces."
        action={<Badge variant="accent">Phase 0 · data foundation</Badge>}
      />

      <Card className="mb-4">
        <CardHeader
          title="Data foundation"
          subtitle="Row counts straight from the seeded SQLite database and the committed fixtures"
        />
        {isPending ? (
          <Loading />
        ) : isError ? (
          <ErrorState error={error} />
        ) : (
          <CardBody className="grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-5">
            {STATS.map((s) => (
              <StatCard
                key={s.key}
                label={s.label}
                value={data[s.key]}
                icon={s.icon}
              />
            ))}
          </CardBody>
        )}
      </Card>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader
            title="Runtime"
            subtitle="Health and configured model routing"
          />
          <HealthPanel />
        </Card>

        <Card>
          <CardHeader
            title="Build status"
            subtitle="What Phase 0 delivers, and what comes next"
          />
          <CardBody className="space-y-4">
            <div>
              <div className="mb-2 text-[11px] font-semibold tracking-wider text-good uppercase">
                Shipped
              </div>
              <ul className="space-y-1.5">
                {DONE.map((item) => (
                  <li
                    key={item}
                    className="flex gap-2 text-[13px] leading-snug text-text"
                  >
                    <CircleCheck className="mt-0.5 size-3.5 shrink-0 text-good" />
                    {item}
                  </li>
                ))}
              </ul>
            </div>
            <div>
              <div className="mb-2 text-[11px] font-semibold tracking-wider text-faint uppercase">
                Next
              </div>
              <ul className="space-y-1.5">
                {NEXT.map(([phase, item]) => (
                  <li
                    key={phase}
                    className="flex gap-2 text-[13px] leading-snug text-muted"
                  >
                    <CircleDashed className="mt-0.5 size-3.5 shrink-0 text-faint" />
                    <span>
                      <span className="font-mono text-xs text-text">
                        {phase}
                      </span>{" "}
                      — {item}
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          </CardBody>
        </Card>
      </div>
    </>
  );
}
