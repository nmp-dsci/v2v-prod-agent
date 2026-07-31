import type { ComponentProps } from "react";
import { cn } from "@/lib/utils";

/**
 * Wraps the table in its own horizontal scroller so a wide audit or action
 * matrix scrolls inside its card instead of pushing the page sideways.
 */
export function TableWrap({ className, ...props }: ComponentProps<"div">) {
  return (
    <div className={cn("w-full overflow-x-auto", className)} {...props} />
  );
}

export function Table({ className, ...props }: ComponentProps<"table">) {
  return (
    <table
      className={cn("w-full min-w-max border-collapse text-[13px]", className)}
      {...props}
    />
  );
}

export function Th({ className, ...props }: ComponentProps<"th">) {
  return (
    <th
      className={cn(
        "sticky top-0 z-10 border-b border-border bg-panel-2 px-3 py-2 text-left text-[11px] font-semibold tracking-wider text-muted uppercase",
        className,
      )}
      {...props}
    />
  );
}

export function Td({ className, ...props }: ComponentProps<"td">) {
  return (
    <td
      className={cn(
        "border-b border-border/60 px-3 py-2 align-middle",
        className,
      )}
      {...props}
    />
  );
}

export function Tr({ className, ...props }: ComponentProps<"tr">) {
  return (
    <tr className={cn("hover:bg-panel-2/60", className)} {...props} />
  );
}
