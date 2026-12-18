import { Skeleton } from "@/components/ui/skeleton";
import { QueueSkeleton } from "@/app/cases/queue-skeleton";

export default function Loading() {
  return (
    <div className="space-y-4">
      <Skeleton className="h-7 w-40" />
      <QueueSkeleton />
    </div>
  );
}
