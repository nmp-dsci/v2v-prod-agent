import type { ReactNode } from "react";
import { cn } from "@/lib/utils";

/**
 * Left-hand selector used by every master-detail page (customers, calls, KB
 * docs, scenarios). Rows are buttons so keyboard navigation works without any
 * extra wiring.
 */
export function ListPane<T>({
  items,
  getKey,
  isSelected,
  onSelect,
  renderItem,
  className,
}: {
  items: T[];
  getKey: (item: T) => string;
  isSelected: (item: T) => boolean;
  onSelect: (item: T) => void;
  renderItem: (item: T, selected: boolean) => ReactNode;
  className?: string;
}) {
  return (
    <div className={cn("divide-y divide-border/60", className)}>
      {items.map((item) => {
        const selected = isSelected(item);
        return (
          <button
            key={getKey(item)}
            type="button"
            aria-current={selected ? "true" : undefined}
            onClick={() => onSelect(item)}
            className={cn(
              "block w-full cursor-pointer px-3 py-2.5 text-left transition-colors",
              selected
                ? "bg-accent/10 shadow-[inset_2px_0_0_0_var(--color-accent)]"
                : "hover:bg-panel-2",
            )}
          >
            {renderItem(item, selected)}
          </button>
        );
      })}
    </div>
  );
}
