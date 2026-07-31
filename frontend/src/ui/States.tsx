import { AlertTriangle, Loader2 } from "lucide-react";
import type { ReactNode } from "react";
import { cn } from "@/lib/utils";

export function Loading({
  label = "Loading",
  className,
}: {
  label?: string;
  className?: string;
}) {
  return (
    <div
      className={cn(
        "flex items-center gap-2 px-4 py-8 text-sm text-muted",
        className,
      )}
    >
      <Loader2 className="size-4 animate-spin" aria-hidden />
      {label}…
    </div>
  );
}

export function ErrorState({
  error,
  className,
}: {
  error: unknown;
  className?: string;
}) {
  const message =
    error instanceof Error ? error.message : "Unexpected error";
  return (
    <div
      className={cn(
        "m-4 rounded-md border border-bad/30 bg-bad/5 px-4 py-3",
        className,
      )}
      role="alert"
    >
      <div className="flex items-center gap-2 text-sm font-medium text-bad">
        <AlertTriangle className="size-4 shrink-0" aria-hidden />
        Could not reach the admin API
      </div>
      <p className="mt-1 font-mono text-xs break-all text-muted">{message}</p>
      <p className="mt-2 text-xs text-faint">
        Start the backend with{" "}
        <code className="font-mono text-muted">
          uv run uvicorn v2v_agent.api.main:app --reload --port 8000
        </code>
        .
      </p>
    </div>
  );
}

export function Empty({
  icon,
  title,
  children,
  className,
}: {
  icon?: ReactNode;
  title: string;
  children?: ReactNode;
  className?: string;
}) {
  return (
    <div
      className={cn(
        "flex flex-col items-center justify-center gap-2 px-6 py-14 text-center",
        className,
      )}
    >
      {icon ? <div className="text-faint">{icon}</div> : null}
      <p className="text-sm font-medium text-text">{title}</p>
      {children ? (
        <div className="max-w-prose text-xs leading-relaxed text-muted">
          {children}
        </div>
      ) : null}
    </div>
  );
}

/** Small label/value pair used across detail headers. */
export function Meta({
  label,
  children,
  className,
}: {
  label: string;
  children: ReactNode;
  className?: string;
}) {
  return (
    <div className={cn("min-w-0", className)}>
      <div className="text-[10px] font-semibold tracking-wider text-faint uppercase">
        {label}
      </div>
      <div className="truncate text-[13px] text-text">{children}</div>
    </div>
  );
}
