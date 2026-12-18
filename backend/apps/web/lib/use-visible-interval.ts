"use client";

import { useEffect, useEffectEvent } from "react";

/**
 * Calls `tick` every `ms` while the tab is visible, and once right away when the tab comes
 * back into view. Each tick waits for the previous one (a slow API never stacks requests),
 * and nothing runs while the tab is hidden. `ms = null` turns it off.
 */
export function useVisibleInterval(tick: () => Promise<unknown> | void, ms: number | null): void {
  const onTick = useEffectEvent(tick);

  useEffect(() => {
    if (ms === null) return;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let stopped = false;
    let running = false;

    const schedule = () => {
      clearTimeout(timer);
      if (!stopped && document.visibilityState === "visible") timer = setTimeout(run, ms);
    };
    const run = async () => {
      if (stopped || running || document.visibilityState !== "visible") return;
      running = true;
      try {
        await onTick();
      } catch {
        // A failed poll is retried on the next tick.
      } finally {
        running = false;
        schedule();
      }
    };
    const onVisibility = () => {
      if (document.visibilityState === "visible") void run();
      else clearTimeout(timer);
    };

    schedule();
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      stopped = true;
      clearTimeout(timer);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [ms]);
}
