import type { ReactNode } from "react";

import { cn } from "@/lib/utils";

/**
 * A label and its value, inside a <dl>. `inline`: both on one 24px line, for a strip of
 * short facts. `row`: a fixed label column and a wrapping value, for a list of longer facts.
 */
export function Fact({
  label,
  children,
  layout = "inline",
  className,
}: {
  label: ReactNode;
  children: ReactNode;
  layout?: "inline" | "row";
  className?: string;
}) {
  if (layout === "row") {
    return (
      <div className={cn("flex min-h-9 items-baseline gap-3 py-1.5", className)}>
        <dt className="w-36 shrink-0 text-muted-foreground">{label}</dt>
        <dd className="min-w-0 break-words">{children}</dd>
      </div>
    );
  }
  return (
    <div className={cn("flex h-6 items-center gap-2", className)}>
      <dt className="text-muted-foreground">{label}</dt>
      <dd className="font-medium">{children}</dd>
    </div>
  );
}
