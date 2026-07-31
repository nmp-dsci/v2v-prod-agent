import { Check, Minus } from "lucide-react";

/**
 * Boolean cell for the action matrix. A required control is a loud green
 * check; "not required" is a muted dash rather than a red cross — an absent
 * requirement is not a failure, and colouring it like one would drown out the
 * rows that actually matter.
 */
export function Flag({ on, label }: { on: boolean; label: string }) {
  return on ? (
    <span
      className="inline-flex items-center text-good"
      title={`${label}: required`}
    >
      <Check className="size-4" aria-hidden />
      <span className="sr-only">{label}: required</span>
    </span>
  ) : (
    <span
      className="inline-flex items-center text-faint"
      title={`${label}: not required`}
    >
      <Minus className="size-4" aria-hidden />
      <span className="sr-only">{label}: not required</span>
    </span>
  );
}
