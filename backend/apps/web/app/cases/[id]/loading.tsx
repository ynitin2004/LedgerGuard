import { Skeleton } from "@/components/ui/skeleton";

/** Placeholder with the case page's real geometry (header, tabs, summary + risk rail). */
export default function Loading() {
  return (
    <div className="space-y-4" aria-busy="true">
      <span className="sr-only">Loading case…</span>
      <Skeleton className="h-8 w-28" />
      <div className="space-y-4 border-b pb-5">
        <div className="flex flex-wrap justify-between gap-4">
          <div className="space-y-2.5">
            <Skeleton className="h-7 w-36" />
            <Skeleton className="h-7 w-96 max-w-full" />
          </div>
          <Skeleton className="h-9 w-80 max-w-full" />
        </div>
        <Skeleton className="h-10 w-[36rem] max-w-full" />
      </div>
      <Skeleton className="h-10 w-80" />
      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_20rem] xl:grid-cols-[minmax(0,1fr)_24rem]">
        <div className="space-y-4">
          <Skeleton className="h-64 rounded-lg" />
          <Skeleton className="h-40 rounded-lg" />
        </div>
        <div className="space-y-4">
          <Skeleton className="h-64 rounded-lg" />
          <Skeleton className="h-32 rounded-lg" />
        </div>
      </div>
    </div>
  );
}
