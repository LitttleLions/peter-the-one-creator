import { useState } from "react";

/** Zeigt zuerst `step` Eintraege; `more()` blendet jeweils `step` weitere ein. */
export function useShowMore<T>(items: T[], step: number) {
  const [limit, setLimit] = useState(step);
  return {
    visible: items.slice(0, limit),
    hidden: Math.max(0, items.length - limit),
    more: () => setLimit((current) => current + step),
    reset: () => setLimit(step)
  };
}
