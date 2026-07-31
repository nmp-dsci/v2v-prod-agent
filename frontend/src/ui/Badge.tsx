import { cva, type VariantProps } from "class-variance-authority";
import type { ComponentProps } from "react";
import { cn } from "@/lib/utils";

/**
 * The badge is the app's semantic-colour surface: risk tiers, gate decisions,
 * card/account status. Variants are named for *meaning*, never for colour, so
 * a policy change reads as a variant change.
 */
const badge = cva(
  "inline-flex items-center gap-1 rounded border px-1.5 py-0.5 font-mono text-[11px] leading-4 whitespace-nowrap",
  {
    variants: {
      variant: {
        neutral: "border-border-2 bg-panel-3 text-neutral",
        info: "border-info/30 bg-info/10 text-info",
        success: "border-good/30 bg-good/10 text-good",
        warning: "border-warn/30 bg-warn/10 text-warn",
        error: "border-bad/30 bg-bad/10 text-bad",
        accent: "border-accent/30 bg-accent/10 text-accent",
        outline: "border-border bg-transparent text-muted",
      },
    },
    defaultVariants: { variant: "neutral" },
  },
);

export type BadgeVariant = NonNullable<
  VariantProps<typeof badge>["variant"]
>;

export function Badge({
  className,
  variant,
  ...props
}: ComponentProps<"span"> & VariantProps<typeof badge>) {
  return <span className={cn(badge({ variant }), className)} {...props} />;
}
