/**
 * The gate's rule ladder, rendered. One shared component so the X-Ray page, the
 * audit drill-down and the live-call chips all tell the same story the same
 * way: every rung consulted in order, the one that fired, and the rungs first-
 * match-wins never reached.
 */
import type { GateTrace, RuleCheck } from "@/lib/api";
import { gateDecisionVariant } from "@/lib/semantics";
import { cn } from "@/lib/utils";
import { Badge } from "@/ui/Badge";

function glyphFor(check: RuleCheck): string {
  if (check.result === "passed") return "✓";
  if (check.result === "fired") return "●";
  return "–";
}

export function RuleLadder({ trace }: { trace: GateTrace }) {
  return (
    <div className="overflow-hidden rounded-md border border-border bg-panel">
      {trace.checks.map((check, i) => (
        <div
          key={`${check.rule}-${i}`}
          className={cn(
            "grid grid-cols-[18px_minmax(0,215px)_minmax(0,1fr)_auto] items-baseline gap-x-2.5 border-b border-border px-3 py-1.5 last:border-b-0",
            check.result === "fired" && "bg-panel-2",
            check.result === "not_reached" && "opacity-40",
          )}
        >
          <span
            className={cn(
              "text-center font-mono text-[12px]",
              check.result === "passed" ? "text-good" : "text-faint",
            )}
            aria-hidden
          >
            {glyphFor(check)}
          </span>
          <code
            className={cn(
              "font-mono text-[11px] break-words",
              check.result === "fired" ? "font-medium text-text" : "text-muted",
            )}
          >
            {i + 1}. {check.rule}
          </code>
          <span className="text-[12px] text-muted max-sm:hidden">
            {check.question}{" "}
            <span className="font-mono text-[10px] text-faint">
              {check.observed}
            </span>
          </span>
          {check.result === "fired" ? (
            <Badge variant={gateDecisionVariant(check.decision ?? "")}>
              {(check.decision ?? "").replace(/_/g, " ")}
            </Badge>
          ) : (
            <span className="text-[10px] text-faint">
              {check.result === "passed" ? "pass" : "not reached"}
            </span>
          )}
        </div>
      ))}
    </div>
  );
}

/** The one-line summary form: n passed · fired rule · n not reached. */
export function LadderSummary({ trace }: { trace: GateTrace }) {
  const passed = trace.checks.filter((c) => c.result === "passed").length;
  const notReached = trace.checks.filter(
    (c) => c.result === "not_reached",
  ).length;
  const fired = trace.checks.find((c) => c.result === "fired");
  return (
    <div className="flex flex-wrap items-center gap-1.5">
      <Badge variant="outline">{passed} passed</Badge>
      {fired ? (
        <Badge variant={gateDecisionVariant(fired.decision ?? "")}>
          {fired.rule} · {(fired.decision ?? "").replace(/_/g, " ")}
        </Badge>
      ) : null}
      {notReached > 0 ? (
        <Badge variant="outline">{notReached} not reached</Badge>
      ) : null}
    </div>
  );
}

/** The verdict, stated the way the agent would say it to the customer. */
export function VerdictBanner({ trace }: { trace: GateTrace }) {
  const { verdict } = trace;
  return (
    <div className="flex flex-wrap items-center gap-2.5 rounded-md border border-border-2 bg-panel-2 px-3 py-2.5">
      <Badge variant={gateDecisionVariant(verdict.decision)}>
        {verdict.decision.replace(/_/g, " ")}
      </Badge>
      <code className="font-mono text-[11px] text-muted">{verdict.rule}</code>
      <span className="text-[12.5px] text-muted italic">
        agent says: “{verdict.reason}”
      </span>
    </div>
  );
}
