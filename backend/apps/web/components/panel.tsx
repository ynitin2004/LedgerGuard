import type { ComponentProps, ReactNode } from "react";

import { cn } from "@/lib/utils";

/**
 * The console's one container. Every panel shares the same frame, header height and
 * horizontal padding (16px on phones, 20px from sm up), so edges line up down the page.
 */
export function Panel({ className, ...props }: ComponentProps<"section">) {
  return <section className={cn("rounded-lg border bg-surface", className)} {...props} />;
}

export function PanelHeader({
  id,
  title,
  icon,
  aside,
  className,
}: {
  id: string;
  title: ReactNode;
  icon?: ReactNode;
  aside?: ReactNode;
  className?: string;
}) {
  return (
    <div
      className={cn(
        "flex min-h-12 flex-wrap items-center gap-x-3 gap-y-0.5 border-b px-4 py-2.5 sm:px-5",
        className,
      )}
    >
      <h2 id={id} className="flex items-center gap-2 text-base font-semibold [&_svg]:size-4 [&_svg]:shrink-0">
        {icon}
        {title}
      </h2>
      {aside ? <div className="min-w-0 text-xs text-muted-foreground sm:ml-auto">{aside}</div> : null}
    </div>
  );
}
