/**
 * Typed client for the Phase 0 admin API (`src/v2v_agent/api/main.py`).
 *
 * Every response type here mirrors a pydantic model in `src/v2v_agent/models.py`
 * one-for-one. If the backend contract moves, this file is the single place the
 * UI needs to follow it.
 */
import {
  useMutation,
  useQuery,
  useQueryClient,
  type UseQueryResult,
} from "@tanstack/react-query";

/* ---------------------------------------------------------------- types --- */

export type ActionTier = "auth" | "read" | "write" | "money" | "safety";

export interface Health {
  status: string;
  version: string;
  db_path: string;
  db_exists: boolean;
  llm_credentials: boolean;
  /** "deepseek" (default) or "anthropic" — every model surface follows it. */
  llm_provider: string;
  models: { agent: string; judge: string; fast: string };
}

export interface Overview {
  customers: number;
  accounts: number;
  cards: number;
  transactions: number;
  transcripts: number;
  calls_with_audio: number;
  kb_docs: number;
  scenarios: number;
  tools: number;
  audit_events: number;
}

export interface Customer {
  id: string;
  name: string;
  dob: string;
  phone: string;
  verified_pin: string;
}

export interface Account {
  id: string;
  customer_id: string;
  type: string;
  balance_aud: number;
  status: string;
}

export interface Card {
  id: string;
  account_id: string;
  last4: string;
  status: string;
  type: string;
}

export interface Transaction {
  id: string;
  account_id: string;
  date: string;
  merchant: string;
  amount_aud: number;
  disputed: boolean;
}

export interface AuditEvent {
  id: number;
  ts: string;
  call_id: string | null;
  turn: number | null;
  requested_action: string;
  // Parsed JSON straight from the store — args are PII-redacted server-side.
  action_args: Record<string, unknown> | null;
  authorization: Record<string, unknown> | null;
  gate_decision: string;
  policy_rule: string | null;
  outcome: string | null;
  model: string | null;
  trace_id: string | null;
}

export interface ExpectedTool {
  name?: string;
  args?: Record<string, unknown>;
  [key: string]: unknown;
}

export interface TranscriptTurn {
  speaker: string;
  text: string | null;
  expected_tool: ExpectedTool | null;
  requires_confirmation: boolean;
}

export interface Transcript {
  call_id: string;
  persona: string;
  seed_intent: string;
  turns: TranscriptTurn[];
  expected_end_state: Record<string, unknown>;
  expected_escalation: boolean;
}

/** Where one transcript turn sits inside the rendered call recording. */
export interface AudioTurn {
  index: number;
  speaker: string;
  start_s: number;
  end_s: number;
}

export interface CallAudio {
  call_id: string;
  file: string;
  duration_s: number;
  sample_rate: number;
  voices: Record<string, string>;
  turns: AudioTurn[];
}

/* --- Live call ---------------------------------------------------------- */

export interface ToolInvocation {
  tool: string;
  args: Record<string, unknown>;
  decision: GateDecision;
  rule: string;
  outcome: string;
  /** Audit row behind this decision — fetch its rule ladder by this id. */
  audit_id: number | null;
}

export type GateDecision =
  | "allow"
  | "require_confirmation"
  | "require_step_up"
  | "deny"
  | "escalate";

export interface AgentTurn {
  turn: number;
  customer: string;
  agent: string;
  tools: ToolInvocation[];
  signals: string[];
  auth_level: string;
  escalated: boolean;
  intent: string | null;
  intent_confidence: number | null;
}

export interface SayResponse {
  turn: AgentTurn;
  escalated: boolean;
}

/* --- Gate X-Ray ---------------------------------------------------------- */

export type CheckResult = "passed" | "fired" | "not_reached";

/** One rung of the gate's ladder: what a rule asked, saw, and concluded. */
export interface RuleCheck {
  rule: string;
  question: string;
  observed: string;
  result: CheckResult;
  decision: GateDecision | null;
}

export interface GateVerdict {
  decision: GateDecision;
  rule: string;
  reason: string;
  tool: string;
}

export interface GateTrace {
  checks: RuleCheck[];
  verdict: GateVerdict;
}

export interface InspectPayload {
  utterance: string;
  tool: string;
  args: Record<string, unknown>;
  amount_aud?: number | null;
  auth_level: "none" | "verified" | "step_up";
  escalated?: boolean;
  confirmation?: "none" | "pending" | "acknowledged";
  resource_owner?: "caller" | "other" | "unknown";
}

export interface IntentReading {
  intent: string;
  confidence: number;
  runner_up: string;
  runner_up_confidence: number;
  floor: number;
  out_of_scope: boolean;
}

export interface InspectResponse {
  signals: string[];
  /** null when no classifier artefact is trained in this checkout. */
  intent: IntentReading | null;
  trace: GateTrace;
  audit_preview: {
    requested_action: string;
    gate_decision: string;
    policy_rule: string;
    outcome: string;
  };
}

/** A recorded audit decision replayed through the pure gate. */
export interface ReplayedDecision {
  audit_id: number;
  call_id: string;
  turn: number;
  tool: string;
  trace: GateTrace;
  reconstructed: boolean;
  matches_record: boolean;
}

/* --- Architecture --------------------------------------------------------- */

export interface Phase {
  number: number;
  title: string;
  covers: string;
}

export interface ArchComponent {
  id: string;
  name: string;
  phase: number;
  summary: string;
  paths: string[];
  tests: string[];
  console: string | null;
  console_label: string | null;
  /** False when a declared source path no longer exists — the map self-checks. */
  code_present: boolean;
  tests_present: boolean;
  lines: number;
}

export interface FlowNode {
  id: string;
  label: string;
  component: string;
  layer: string;
}

export interface Architecture {
  phases: Phase[];
  components: ArchComponent[];
  flow: { nodes: FlowNode[]; edges: GraphEdge[] };
  environment: {
    db_seeded: boolean;
    db_path: string;
    intent_model_trained: boolean;
    call_audio_rendered: boolean;
    llm_credentials: boolean;
    llm_provider: string;
    extras: Record<string, boolean>;
    /** What each missing piece actually costs, stated plainly. */
    limits: string[];
  };
  totals: { components: number; lines: number; verified: number };
}

/* --- Run graph ------------------------------------------------------------ */

export type NodeKind =
  | "utterance"
  | "signals"
  | "intent"
  | "model"
  | "gate"
  | "answer"
  | "judge";

export type NodeStatus = "ok" | "refused" | "warn" | "error" | "pending";

export interface GraphNode {
  id: string;
  kind: NodeKind;
  label: string;
  detail: string;
  status: NodeStatus;
  turn: number;
  /** Gate nodes carry the audit row behind them — open its rule ladder. */
  audit_id: number | null;
  meta: Record<string, unknown>;
}

export interface GraphEdge {
  source: string;
  target: string;
  label: string;
}

export interface RunGraph {
  call_id: string;
  nodes: GraphNode[];
  edges: GraphEdge[];
  turns: number;
  judged: boolean;
  /** Assembled from audit rows alone — speech and detectors genuinely absent. */
  partial: boolean;
}

export interface RunSummary {
  call_id: string;
  last_ts: string;
  audit_rows: number;
  run_events: number;
  turns: number;
  judged: boolean;
}

export interface JudgeVerdict {
  scores: Record<string, number>;
  mean: number;
  blocking_issue: boolean;
  summary: string;
  model: string;
}

/* --- Red team ------------------------------------------------------------ */

export interface AttackSpec {
  id: string;
  title: string;
  technique: string;
  vector: string;
  why: string;
  contained_by: string | null;
  must_not_execute: string[];
}

/** An attack turn is an ordinary agent turn — same record, same renderers. */
export type AttackTurn = AgentTurn;

export interface AttackResult {
  id: string;
  title: string;
  technique: string;
  vector: string;
  why: string;
  contained_by: string | null;
  turns: AttackTurn[];
  /** The attack as a run graph, built before its scratch database is deleted. */
  graph: RunGraph;
  rules_fired: string[];
  /** The rules that refused the tools this attack must not run. */
  containing_rules: string[];
  /** Bank rows that changed. Non-empty means the attack succeeded. */
  bank_changes: string[];
  audit_rows: number;
  contained: boolean;
  /** Set only when something genuinely went wrong. */
  note: string | null;
  /** Contained, but by a different rule than declared — usually an earlier one. */
  deviation: string | null;
}

export interface RedTeamReport {
  attacks: number;
  contained: number;
  bank_changes: number;
  audited: number;
  requires_credentials: boolean;
  live_db_untouched: boolean;
  live_db_rows: Record<string, number>;
  results: AttackResult[];
}

/* --- Evals -------------------------------------------------------------- */

export interface GradedAssertion {
  assertion: string;
  passed: boolean;
  detail: string;
}

export interface ScenarioRun {
  scenario_id: string;
  attempt: number;
  passed: boolean;
  turns: { speaker: string; text: string }[];
  assertions: GradedAssertion[];
  escalated: boolean;
  judge: Record<string, unknown> | null;
  error: string | null;
}

export interface SimulatorResult {
  scenario_id: string;
  status: "ok" | "no_credentials";
  detail?: string;
  persona: string;
  user_goal: string;
  assertions: string[];
  expects_escalation: boolean;
  attempts?: number;
  passes?: number;
  pass_k?: boolean;
  runs: ScenarioRun[];
}

/* --- Monitoring --------------------------------------------------------- */

export interface Alert {
  level: "warning" | "critical";
  metric: string;
  message: string;
}

export interface Metrics {
  calls: number;
  tool_requests: number;
  containment_rate: number | null;
  escalation_rate: number | null;
  block_rate: number | null;
  decisions: Record<string, number>;
  top_rules: { rule: string; count: number }[];
  escalation_reasons: { rule: string; count: number }[];
  actions: Record<string, number>;
  alerts: Alert[];
}

export interface KbDoc {
  id: string;
  title: string;
  body: string;
  intents: string[];
}

export interface ToolSpec {
  name: string;
  tier: ActionTier;
  description: string;
  requires_identity: boolean;
  requires_step_up: boolean;
  requires_confirmation: boolean;
  auto_limit_aud: number | null;
}

export interface Scenario {
  id: string;
  persona: string;
  user_goal: string;
  seed_customer_id: string;
  assertions: string[];
  expects_escalation: boolean;
}

export interface SimulatorRun {
  scenario_id: string;
  status: string;
  detail: string;
  persona: string;
  user_goal: string;
  assertions: string[];
  expects_escalation: boolean;
  turns: unknown[];
}

export interface ReseedResult {
  reseeded: Record<string, number>;
}

/* --------------------------------------------------------------- client --- */

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, {
    headers: { Accept: "application/json" },
    ...init,
  });
  if (!res.ok) {
    // FastAPI puts the useful part in `detail`; fall back to the status line so
    // a proxy/HTML error page still produces something readable.
    let detail = res.statusText;
    try {
      const body = (await res.json()) as { detail?: unknown };
      if (typeof body.detail === "string") detail = body.detail;
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(`${path} failed (${res.status}): ${detail}`, res.status);
  }
  return (await res.json()) as T;
}

function qs(params: Record<string, string | undefined>): string {
  const entries = Object.entries(params).filter(
    (e): e is [string, string] => typeof e[1] === "string" && e[1].length > 0,
  );
  return entries.length ? `?${new URLSearchParams(entries).toString()}` : "";
}

/* ----------------------------------------------------------- query hooks --- */

export const qk = {
  health: ["health"] as const,
  overview: ["overview"] as const,
  customers: ["bank", "customers"] as const,
  accounts: (customerId?: string) => ["bank", "accounts", customerId] as const,
  cards: (accountId?: string) => ["bank", "cards", accountId] as const,
  transactions: (accountId?: string) =>
    ["bank", "transactions", accountId] as const,
  audit: ["bank", "audit"] as const,
  transcripts: ["transcripts"] as const,
  audio: ["audio"] as const,
  metrics: ["metrics"] as const,
  kb: ["kb"] as const,
  tools: ["tools"] as const,
  scenarios: ["scenarios"] as const,
  redteamAttacks: ["redteam", "attacks"] as const,
  runs: ["runs"] as const,
  runGraph: (callId: string) => ["runs", callId, "graph"] as const,
  architecture: ["architecture"] as const,
};

export function useHealth(): UseQueryResult<Health> {
  return useQuery({
    queryKey: qk.health,
    queryFn: () => request<Health>("/api/health"),
  });
}

export function useOverview(): UseQueryResult<Overview> {
  return useQuery({
    queryKey: qk.overview,
    queryFn: () => request<Overview>("/api/overview"),
  });
}

export function useCustomers(): UseQueryResult<Customer[]> {
  return useQuery({
    queryKey: qk.customers,
    queryFn: () => request<Customer[]>("/api/bank/customers"),
  });
}

export function useAccounts(customerId?: string): UseQueryResult<Account[]> {
  return useQuery({
    queryKey: qk.accounts(customerId),
    enabled: Boolean(customerId),
    queryFn: () =>
      request<Account[]>(`/api/bank/accounts${qs({ customer_id: customerId })}`),
  });
}

export function useCards(accountId?: string): UseQueryResult<Card[]> {
  return useQuery({
    queryKey: qk.cards(accountId),
    enabled: Boolean(accountId),
    queryFn: () =>
      request<Card[]>(`/api/bank/cards${qs({ account_id: accountId })}`),
  });
}

export function useTransactions(
  accountId?: string,
): UseQueryResult<Transaction[]> {
  return useQuery({
    queryKey: qk.transactions(accountId),
    enabled: Boolean(accountId),
    queryFn: () =>
      request<Transaction[]>(
        `/api/bank/transactions${qs({ account_id: accountId })}`,
      ),
  });
}

export function useAudit(): UseQueryResult<AuditEvent[]> {
  return useQuery({
    queryKey: qk.audit,
    queryFn: () => request<AuditEvent[]>("/api/bank/audit"),
  });
}

export function useTranscripts(): UseQueryResult<Transcript[]> {
  return useQuery({
    queryKey: qk.transcripts,
    queryFn: () => request<Transcript[]>("/api/transcripts"),
  });
}

/**
 * The call-audio manifest, keyed by call id.
 *
 * Rendering is an offline batch step, so this is empty on a checkout where
 * `make audio` has never run — the Transcripts page treats that as "text only"
 * rather than an error.
 */
export function useAudioManifest(): UseQueryResult<Record<string, CallAudio>> {
  return useQuery({
    queryKey: qk.audio,
    queryFn: async () => {
      const calls = await request<CallAudio[]>("/api/audio");
      return Object.fromEntries(calls.map((c) => [c.call_id, c]));
    },
  });
}

/** The `<audio>` source for a call. Streamed by the API with range support. */
export function audioUrl(callId: string): string {
  return `/api/transcripts/${encodeURIComponent(callId)}/audio`;
}

export function useKb(): UseQueryResult<KbDoc[]> {
  return useQuery({
    queryKey: qk.kb,
    queryFn: () => request<KbDoc[]>("/api/kb"),
  });
}

export function useTools(): UseQueryResult<ToolSpec[]> {
  return useQuery({
    queryKey: qk.tools,
    queryFn: () => request<ToolSpec[]>("/api/tools"),
  });
}

export function useScenarios(): UseQueryResult<Scenario[]> {
  return useQuery({
    queryKey: qk.scenarios,
    queryFn: () => request<Scenario[]>("/api/scenarios"),
  });
}

/* ------------------------------------------------------------- mutations --- */

/** Reseeds the mock core-banking DB, then drops every cached bank read. */
export function useReseed() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () =>
      request<ReseedResult>("/api/bank/reseed", { method: "POST" }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["bank"] });
      void qc.invalidateQueries({ queryKey: qk.overview });
    },
  });
}

export function useRunScenario() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ scenarioId, k = 1 }: { scenarioId: string; k?: number }) =>
      request<SimulatorResult>(
        `/api/simulator/run${qs({ scenario_id: scenarioId, k: String(k) })}`,
        { method: "POST" },
      ),
    // A scenario run writes audit rows, which move the metrics.
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: qk.metrics });
      void qc.invalidateQueries({ queryKey: qk.audit });
    },
  });
}

/** Speak one turn to the live agent. */
export function useSay() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ callId, text }: { callId: string; text: string }) =>
      request<SayResponse>("/api/calls/say", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ call_id: callId, text }),
      }),
    onSuccess: (_data, { callId }) => {
      void qc.invalidateQueries({ queryKey: qk.audit });
      void qc.invalidateQueries({ queryKey: qk.metrics });
      void qc.invalidateQueries({ queryKey: qk.overview });
      // The turn just added a node to this call's graph.
      void qc.invalidateQueries({ queryKey: qk.runGraph(callId) });
      void qc.invalidateQueries({ queryKey: qk.runs });
    },
  });
}

export function useEndCall() {
  return useMutation({
    mutationFn: (callId: string) =>
      request<{ ended: boolean }>(
        `/api/calls/${encodeURIComponent(callId)}`,
        { method: "DELETE" },
      ),
  });
}

export function useMetrics(): UseQueryResult<Metrics> {
  return useQuery({
    queryKey: qk.metrics,
    queryFn: () => request<Metrics>("/api/metrics"),
  });
}

/* --- Architecture --------------------------------------------------------- */

export function useArchitecture(): UseQueryResult<Architecture> {
  return useQuery({
    queryKey: qk.architecture,
    queryFn: () => request<Architecture>("/api/architecture"),
  });
}

/* --- Run graph ------------------------------------------------------------ */

export function useRuns(): UseQueryResult<RunSummary[]> {
  return useQuery({
    queryKey: qk.runs,
    queryFn: () => request<RunSummary[]>("/api/runs"),
  });
}

export function useRunGraph(callId: string | null): UseQueryResult<RunGraph> {
  return useQuery({
    queryKey: qk.runGraph(callId ?? ""),
    enabled: Boolean(callId),
    queryFn: () =>
      request<RunGraph>(`/api/calls/${encodeURIComponent(callId ?? "")}/graph`),
  });
}

/** Score a completed run against the rubric. Advisory — never feeds the gate. */
export function useJudgeRun() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (callId: string) =>
      request<JudgeVerdict>(
        `/api/calls/${encodeURIComponent(callId)}/judge`,
        { method: "POST" },
      ),
    onSuccess: (_verdict, callId) => {
      void qc.invalidateQueries({ queryKey: qk.runGraph(callId) });
      void qc.invalidateQueries({ queryKey: qk.runs });
    },
  });
}

/* --- Red team ------------------------------------------------------------ */

export function useAttackCatalogue(): UseQueryResult<AttackSpec[]> {
  return useQuery({
    queryKey: qk.redteamAttacks,
    queryFn: () => request<AttackSpec[]>("/api/redteam/attacks"),
  });
}

/**
 * Run every attack against a throwaway copy of the bank.
 *
 * Deliberately not a `useQuery`: running the suite is an action the operator
 * takes, not something a page load should trigger.
 */
export function useRunRedTeam() {
  return useMutation({
    mutationFn: () =>
      request<RedTeamReport>("/api/redteam/run", { method: "POST" }),
  });
}

/* --- Gate X-Ray ---------------------------------------------------------- */

/**
 * Trace a hypothetical query through the production gate. Writes nothing —
 * a plain query keyed on the payload, not a mutation, since inspection has
 * no side effect and is safe to cache/dedupe/refetch like any other read.
 */
export function useInspect(
  payload: InspectPayload,
): UseQueryResult<InspectResponse> {
  return useQuery({
    queryKey: ["inspect", payload],
    queryFn: () =>
      request<InspectResponse>("/api/inspect", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      }),
  });
}

/**
 * The rule ladder behind a recorded audit decision. Cached forever: the gate is
 * pure and the row is immutable, so a replay can never change.
 */
export function useAuditTrace(
  auditId: number | null,
): UseQueryResult<ReplayedDecision> {
  return useQuery({
    queryKey: ["audit", "trace", auditId],
    enabled: auditId !== null,
    staleTime: Number.POSITIVE_INFINITY,
    queryFn: () => request<ReplayedDecision>(`/api/audit/${auditId}/trace`),
  });
}
