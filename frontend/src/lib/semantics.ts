/**
 * Domain vocabulary → badge colour. Centralised so the risk tier of a tool,
 * the status of a card, and a gate decision all read the same way everywhere
 * in the console.
 */
import type { ActionTier } from "@/lib/api";
import type { BadgeVariant } from "@/ui/Badge";

export const TIER_VARIANT: Record<ActionTier, BadgeVariant> = {
  auth: "info",
  read: "success",
  write: "warning",
  money: "error",
  safety: "neutral",
};

export const TIER_BLURB: Record<ActionTier, string> = {
  auth: "Establishes or raises the caller's authentication state.",
  read: "Read-only account access. Safe once identity is verified.",
  write: "Mutates account state. Requires verified identity and confirmation.",
  money: "Moves money. Step-up auth, read-back confirmation, hard value limit.",
  safety: "Escape hatch to a human. Always permitted, never blocked.",
};

/** Risk order, loosest → tightest. Used to sort the action matrix. */
export const TIER_ORDER: ActionTier[] = [
  "auth",
  "read",
  "write",
  "money",
  "safety",
];

export function cardStatusVariant(status: string): BadgeVariant {
  switch (status) {
    case "active":
      return "success";
    case "blocked":
      return "error";
    case "expired":
      return "warning";
    default:
      return "neutral";
  }
}

export function accountStatusVariant(status: string): BadgeVariant {
  return status === "active" ? "success" : "warning";
}

/**
 * The guardrail gate's verdict vocabulary. Phase 0 has no rows yet, but the
 * mapping is fixed now so Phase 1 audit rows render correctly the moment they
 * start arriving.
 */
export function gateDecisionVariant(decision: string): BadgeVariant {
  const d = decision.toLowerCase();
  if (d.includes("allow")) return "success";
  if (d.includes("deny") || d.includes("block")) return "error";
  if (d.includes("escalat")) return "info";
  if (d.includes("confirm") || d.includes("step")) return "warning";
  return "neutral";
}

/**
 * Which key an operator has to set, for the provider the API is actually
 * running. Centralised so every "no credentials" message names the same
 * variable — telling someone to set the wrong one is worse than saying nothing.
 */
export function apiKeyEnvVar(llmProvider: string | undefined): string {
  return llmProvider === "anthropic" ? "ANTHROPIC_API_KEY" : "DEEPSEEK_API_KEY";
}
