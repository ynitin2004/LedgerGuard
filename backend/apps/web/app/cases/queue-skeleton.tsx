import { Skeleton } from "@/components/ui/skeleton";

/** Placeholder with the queue's real geometry, so nothing shifts when rows arrive. */
export function QueueSkeleton() {
  return (
    <div className="space-y-4" aria-busy="true" aria-live="polite">
      <span className="sr-only">Loading cases…</span>
      <div className="flex h-10 items-center gap-5 border-b">
        {[10, 16, 14, 18, 14, 36].map((w, i) => (
          <Skeleton key={i} className="h-4" style={{ width: `${w * 4}px` }} />
        ))}
      </div>
      <div className="overflow-hidden rounded-lg border bg-surface">
        <div className="hidden h-10 border-b bg-muted/50 lg:block" />
        {Array.from({ length: 8 }, (_, i) => (
          <div key={i} className="flex h-[6.75rem] items-center gap-4 border-b px-4 lg:h-[3.75rem]">
            <Skeleton className="h-4 w-8" />
            <Skeleton className="h-4 w-20" />
            <Skeleton className="hidden h-4 w-24 lg:block" />
            <Skeleton className="hidden h-4 w-16 lg:block" />
            <Skeleton className="h-4 flex-1" />
            <Skeleton className="h-4 w-8" />
          </div>
        ))}
        <div className="h-12 bg-muted/30" />
      </div>
    </div>
  );
}
