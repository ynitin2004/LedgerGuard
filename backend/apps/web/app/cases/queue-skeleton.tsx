import { Skeleton } from "@/components/ui/skeleton";

/** Placeholder with the queue's real geometry, so nothing shifts when rows arrive. */
export function QueueSkeleton() {
  return (
    <div className="space-y-4" aria-busy="true" aria-live="polite">
      <span className="sr-only">Loading cases…</span>
      <div className="flex flex-col gap-2 lg:flex-row lg:gap-6">
        <Skeleton className="h-8 w-72" />
        <Skeleton className="h-8 w-full max-w-xl" />
      </div>
      <div className="overflow-hidden rounded-lg border bg-surface">
        <div className="h-9 border-b bg-muted/60" />
        {Array.from({ length: 8 }, (_, i) => (
          <div key={i} className="flex items-center gap-4 border-b px-3 py-3 last:border-0">
            <Skeleton className="h-4 w-8" />
            <Skeleton className="h-4 w-20" />
            <Skeleton className="hidden h-4 w-16 md:block" />
            <Skeleton className="hidden h-4 w-24 md:block" />
            <Skeleton className="h-4 flex-1" />
            <Skeleton className="h-4 w-8" />
          </div>
        ))}
      </div>
    </div>
  );
}
