import { Skeleton } from "@/components/ui/skeleton";

/** Placeholder with the queue's real geometry (strip, tabs, filters, two-line rows, preview). */
export function QueueSkeleton() {
  return (
    <div className="space-y-4" aria-busy="true" aria-live="polite">
      <span className="sr-only">Loading cases…</span>
      <Skeleton className="h-5 w-64" />
      <div className="flex h-10 items-center gap-5 border-b">
        {[8, 16, 14, 40, 20, 16].map((w, i) => (
          <Skeleton key={i} className="h-4" style={{ width: `${w * 4}px` }} />
        ))}
      </div>
      <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_20rem] 2xl:grid-cols-[minmax(0,1fr)_24rem]">
        <div className="space-y-3">
          <div className="flex flex-wrap gap-2">
            <Skeleton className="h-9 w-72" />
            <Skeleton className="h-9 w-32" />
            <Skeleton className="h-9 w-32" />
            <Skeleton className="h-9 w-28" />
          </div>
          <div className="overflow-hidden rounded-lg border bg-surface">
            <div className="hidden h-10 border-b bg-muted/30 md:block" />
            {Array.from({ length: 8 }, (_, i) => (
              <div key={i} className="flex h-[7.5rem] items-center gap-4 border-b px-4 md:h-[4.5rem]">
                <Skeleton className="h-8 w-20" />
                <Skeleton className="h-8 flex-1" />
                <Skeleton className="hidden h-4 w-20 md:block" />
                <Skeleton className="hidden h-8 w-14 md:block" />
                <Skeleton className="hidden h-12 w-24 md:block" />
                <Skeleton className="hidden h-8 w-28 md:block" />
              </div>
            ))}
            <div className="h-12 bg-muted/20" />
          </div>
        </div>
        <Skeleton className="hidden h-[36rem] rounded-lg xl:mt-12 xl:block" />
      </div>
    </div>
  );
}
