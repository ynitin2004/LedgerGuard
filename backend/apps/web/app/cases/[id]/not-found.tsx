import Link from "next/link";
import { FileQuestion } from "lucide-react";

import { StateMessage } from "@/components/states";
import { buttonVariants } from "@/components/ui/button";
import { cn } from "@/lib/utils";

export default function CaseNotFound() {
  return (
    <StateMessage
      icon={<FileQuestion />}
      title="Case not found"
      action={
        <Link href="/cases" className={cn(buttonVariants({ variant: "outline" }), "h-9")}>
          Back to the case queue
        </Link>
      }
    >
      This case doesn&apos;t exist, or it belongs to a tenant your account can&apos;t see. Check the link,
      or find the case in the queue.
    </StateMessage>
  );
}
