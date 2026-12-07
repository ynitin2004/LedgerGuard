import { Skeleton } from "@/components/ui/skeleton";

/** Placeholder with the case page's real geometry (header panel, content + right rail). */
export default function Loading() {
  return (
    <div className="space-y-4" aria-busy="true">
      <span className="sr-only">Loading case…</span>
      <Skeleton className="h-8 w-28" />
      <div className="rounded-lg border bg-surface">
        <div className="space-y-4 px-4 pt-4 pb-5 sm:px-5">
          <Skeleton className="h-5 w-56" />
          <Skeleton className="h-10 w-48" />
        </div>
        <div className="grid grid-cols-2 gap-4 border-t px-4 py-3 sm:px-5 md:grid-cols-4">
          {Array.from({ length: 4 }, (_, i) => (
            <Skeleton key={i} className="h-10" />
          ))}
        </div>
      </div>
      <div className="grid gap-6 pt-2 lg:grid-cols-[minmax(0,1fr)_22rem] xl:grid-cols-[minmax(0,1fr)_24rem]">
        <div className="space-y-6">
          <Skeleton className="h-56 rounded-lg" />
          <Skeleton className="h-96 rounded-lg" />
        </div>
        <div className="space-y-6">
          <Skeleton className="h-80 rounded-lg" />
          <Skeleton className="h-40 rounded-lg" />
        </div>
      </div>
    </div>
  );
}
