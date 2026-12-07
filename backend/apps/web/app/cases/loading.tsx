import { Skeleton } from "@/components/ui/skeleton";
import { QueueSkeleton } from "@/app/cases/queue-skeleton";

export default function Loading() {
  return (
    <div className="space-y-5">
      <div className="space-y-2">
        <Skeleton className="h-7 w-40" />
        <Skeleton className="h-4 w-80 max-w-full" />
      </div>
      <QueueSkeleton />
    </div>
  );
}
