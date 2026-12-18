"use client";

import { useRouter } from "next/navigation";

import { demoStatusAction } from "@/app/demo-actions";
import { useVisibleInterval } from "@/lib/use-visible-interval";

/** While demo traffic runs, the queue re-renders on the server this often. */
const LIVE_MS = 5_000;
/** While it is off, a cheap status check notices when someone starts it. */
const IDLE_MS = 10_000;

/**
 * Keeps the case queue current while this user's demo traffic runs. Only rendered for users
 * who have a demo merchant. `router.refresh()` re-renders the server components in place,
 * so the selected case (in the URL), filters, search text and scroll position all stay; the
 * fresh render also brings the new `running` value, which turns the refresh off again.
 */
export function LiveQueue({ running }: { running: boolean }) {
  const router = useRouter();

  useVisibleInterval(async () => {
    if (running) {
      router.refresh();
      return;
    }
    const result = await demoStatusAction();
    if (result.ok && result.status.running) router.refresh();
  }, running ? LIVE_MS : IDLE_MS);

  if (!running) return null;
  return (
    <p
      data-testid="demo-live-indicator"
      className="inline-flex items-center gap-2 rounded-full border border-primary/40 px-2.5 py-0.5 text-xs"
      title="Demo traffic is running: the queue updates every 5 seconds"
    >
      <span aria-hidden className="relative flex size-1.5">
        <span className="absolute inset-0 rounded-full bg-primary opacity-60 motion-safe:animate-ping" />
        <span className="relative size-1.5 rounded-full bg-primary" />
      </span>
      <span className="font-medium text-primary">Live</span>
      <span className="text-muted-foreground">updates every 5 s</span>
    </p>
  );
}
