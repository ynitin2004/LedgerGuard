"use client";

import { useEffect, useState, type ReactNode } from "react";

/** Tailwind's xl breakpoint: the analysis panel exists only from here up. */
const XL = "(min-width: 80rem)";

/**
 * Loads the analysis panel for the selected case, but only on screens wide enough to show
 * it (below xl a row opens the case page instead). The server-rendered skeleton holds the
 * column's place, so nothing shifts when the panel arrives.
 */
export function AnalysisSlot({
  caseId,
  fallback,
  loadAction,
}: {
  caseId: string;
  fallback: ReactNode;
  loadAction: (caseId: string) => Promise<ReactNode>;
}) {
  const [panel, setPanel] = useState<{ id: string; node: ReactNode } | null>(null);
  const [failed, setFailed] = useState<string | null>(null);

  useEffect(() => {
    const mq = window.matchMedia(XL);
    let cancelled = false;
    let started = false;
    const load = () => {
      if (!mq.matches || started) return;
      started = true;
      loadAction(caseId).then(
        (node) => {
          if (!cancelled) setPanel({ id: caseId, node });
        },
        () => {
          if (!cancelled) setFailed(caseId);
        },
      );
    };
    load();
    mq.addEventListener("change", load);
    return () => {
      cancelled = true;
      mq.removeEventListener("change", load);
    };
  }, [caseId, loadAction]);

  if (failed === caseId) {
    return (
      <section aria-label="Case analysis" className="rounded-lg border bg-surface px-4 py-5 text-sm text-muted-foreground">
        The analysis couldn&apos;t be loaded. Open the case to see it.
      </section>
    );
  }
  return panel?.id === caseId ? panel.node : fallback;
}
