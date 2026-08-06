import {
  Activity,
  BookOpen,
  Database,
  FlaskConical,
  LayoutDashboard,
  MessagesSquare,
  Network,
  PhoneCall,
  ScanSearch,
  ScrollText,
  ShieldCheck,
  Swords,
  Workflow,
} from "lucide-react";
import type { ComponentType } from "react";
import { NavLink } from "react-router-dom";
import { useHealth } from "@/lib/api";
import { cn } from "@/lib/utils";
import { Logo } from "@/ui/Logo";

interface NavItem {
  to: string;
  label: string;
  icon: ComponentType<{ className?: string }>;
}

const NAV: { section: string; items: NavItem[] }[] = [
  {
    section: "Console",
    items: [
      { to: "/", label: "Overview", icon: LayoutDashboard },
      { to: "/call", label: "Live call", icon: PhoneCall },
    ],
  },
  {
    section: "Inspect",
    items: [
      { to: "/xray", label: "Gate X-Ray", icon: ScanSearch },
      { to: "/runs", label: "Run graph", icon: Workflow },
      { to: "/redteam", label: "Red team", icon: Swords },
      { to: "/architecture", label: "Architecture", icon: Network },
    ],
  },
  {
    section: "Data",
    items: [
      { to: "/bank", label: "Bank DB", icon: Database },
      { to: "/transcripts", label: "Transcripts", icon: MessagesSquare },
      { to: "/kb", label: "Knowledge base", icon: BookOpen },
    ],
  },
  {
    section: "Policy",
    items: [
      { to: "/tools", label: "Action matrix", icon: ShieldCheck },
      { to: "/simulator", label: "Simulator", icon: FlaskConical },
      { to: "/audit", label: "Audit log", icon: ScrollText },
      { to: "/monitoring", label: "Monitoring", icon: Activity },
    ],
  },
];

function HealthDot() {
  const { data, isPending, isError } = useHealth();
  const state = isPending
    ? { color: "bg-faint", label: "checking API…" }
    : isError
      ? { color: "bg-bad", label: "API unreachable" }
      : data?.db_exists
        ? { color: "bg-good", label: `API ok · v${data.version}` }
        : { color: "bg-warn", label: "API up · no DB" };

  return (
    <div className="flex items-center gap-2 px-3 py-2 text-[11px] text-muted">
      <span
        className={cn("size-1.5 shrink-0 rounded-full", state.color)}
        aria-hidden
      />
      <span className="truncate">{state.label}</span>
    </div>
  );
}

export function Sidebar() {
  return (
    <nav className="flex h-full flex-col border-b border-border bg-panel md:border-r md:border-b-0">
      <div className="flex items-center gap-2.5 border-b border-border px-4 py-3.5">
        <Logo className="size-7 shrink-0 rounded-[6px]" />
        <div className="min-w-0">
          <div className="truncate text-[13px] font-semibold tracking-tight text-text">
            Harper Valley Bank
          </div>
          <div className="text-[11px] text-muted">Agent ops console</div>
        </div>
      </div>

      <div className="flex-1 overflow-y-auto py-2">
        {NAV.map((group) => (
          <div key={group.section} className="mb-1 px-2">
            <div className="px-2 pt-2 pb-1 text-[10px] font-semibold tracking-wider text-faint uppercase">
              {group.section}
            </div>
            {group.items.map((item) => (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.to === "/"}
                className={({ isActive }) =>
                  cn(
                    "flex items-center gap-2.5 rounded-md px-2 py-1.5 text-[13px] transition-colors",
                    isActive
                      ? "bg-panel-3 font-medium text-text"
                      : "text-muted hover:bg-panel-2 hover:text-text",
                  )
                }
              >
                <item.icon className="size-4 shrink-0" />
                {item.label}
              </NavLink>
            ))}
          </div>
        ))}
      </div>

      <div className="border-t border-border">
        <HealthDot />
      </div>
    </nav>
  );
}
