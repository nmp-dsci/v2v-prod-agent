import {
  AudioLines,
  BookOpen,
  CircleDashed,
  CreditCard,
  FlaskConical,
  MessagesSquare,
  Network,
  Receipt,
  ScrollText,
  ShieldCheck,
  Swords,
  Users,
  Wallet,
  Workflow,
} from "lucide-react";
import type { ComponentType, ReactNode } from "react";
import { Link } from "react-router-dom";
import {
  useArchitecture,
  useHealth,
  useOverview,
  type Overview,
} from "@/lib/api";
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

/** Where to go to watch each capability actually work. */
const INVENTORY: {
  to: string;
  title: string;
  blurb: string;
  icon: ComponentType<{ className?: string }>;
}[] = [
  {
    to: "/xray",
    title: "Guardrail gate",
    blurb: "Nine ordered rules — run any query through them, rung by rung",
    icon: ShieldCheck,
  },
  {
    to: "/runs",
    title: "Run graph",
    blurb: "Every run as one picture: detectors, model, gate, answer, judge",
    icon: Workflow,
  },
  {
    to: "/redteam",
    title: "Red team",
    blurb: "Attacks driven by an already-compromised model — no API key needed",
    icon: Swords,
  },
  {
    to: "/simulator",
    title: "Scenario evals",
    blurb: "Graded on final database state at pass^k",
    icon: FlaskConical,
  },
  {
    to: "/audit",
    title: "Audit log",
    blurb: "Every request, its authorization, decision and outcome",
    icon: ScrollText,
  },
  {
    to: "/architecture",
    title: "Architecture",
    blurb: "Everything built, with its code, tests, and where to see it run",
    icon: Network,
  },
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
      "LLM provider",
      <span key="p" className="font-mono text-xs">{data.llm_provider}</span>,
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
  const arch = useArchitecture();

  return (
    <>
      <PageHeader
        title="Overview"
        description="Review console for the voice-to-voice banking agent. Every deliverable is inspectable here: the mock core-banking database the tools act on, the guardrail gate that authorizes them, the runs the agent has taken, and the adversarial suite that proves the bank does not move."
        action={
          <Badge variant="accent">
            {arch.data
              ? `${arch.data.phases.length} phases · ${arch.data.totals.components} components`
              : "agent ops"}
          </Badge>
        }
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
            title="What's built"
            subtitle={
              arch.data
                ? `${arch.data.totals.verified}/${arch.data.totals.components} components verified against their own source and tests`
                : "Every capability, and where to watch it work"
            }
          />
          <CardBody className="space-y-2">
            {INVENTORY.map((item) => (
              <Link
                key={item.to}
                to={item.to}
                className="flex items-start gap-2.5 rounded-md border border-border bg-panel-2 px-2.5 py-2 transition-colors hover:border-border-2 hover:bg-panel-3"
              >
                <item.icon className="mt-0.5 size-3.5 shrink-0 text-muted" />
                <span className="min-w-0">
                  <span className="block text-[13px] font-medium text-text">
                    {item.title}
                  </span>
                  <span className="block text-[11.5px] leading-snug text-faint">
                    {item.blurb}
                  </span>
                </span>
              </Link>
            ))}
            {arch.data?.environment.limits.map((limit) => (
              <div
                key={limit}
                className="flex gap-2 pt-1 text-[11.5px] leading-snug text-muted"
              >
                <CircleDashed className="mt-0.5 size-3.5 shrink-0 text-warn" />
                {limit}
              </div>
            ))}
          </CardBody>
        </Card>
      </div>
    </>
  );
}
