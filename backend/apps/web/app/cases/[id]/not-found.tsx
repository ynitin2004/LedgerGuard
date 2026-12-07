import Link from "next/link";
import { FileQuestion } from "lucide-react";

import { StateMessage } from "@/components/states";
import { buttonVariants } from "@/components/ui/button";

export default function CaseNotFound() {
  return (
    <StateMessage
      icon={<FileQuestion />}
      title="Case not found"
      action={
        <Link href="/cases" className={buttonVariants({ variant: "outline" })}>
          Back to the case queue
        </Link>
      }
    >
      This case doesn&apos;t exist, or it belongs to a tenant your account can&apos;t see. Check the link,
      or find the case in the queue.
    </StateMessage>
  );
}
