import { Sparkles } from "lucide-react";

import { cn } from "@/lib/utils";

/**
 * Marks text the AI wrote. Lilac and dashed, never a decision colour or a filled pill, so it
 * can't be read as a decision. `model`: the model that wrote it (e.g. gpt-5.4-nano, mock).
 */
export function AdvisoryBadge({ model, className }: { model?: string | null; className?: string }) {
  return (
    <span
      className={cn(
        "inline-flex h-6 items-center gap-1.5 rounded-full border border-dashed border-advisory/50 bg-advisory-soft px-2 text-xs font-medium whitespace-nowrap text-advisory",
        className,
      )}
      title="Written by the AI. Advisory only: it never changes a decision."
    >
      <Sparkles aria-hidden className="size-3" />
      AI · advisory
      {model ? (
        <span translate="no" className="border-l border-advisory/30 pl-1.5 font-mono text-2xs font-normal">
          {model}
        </span>
      ) : null}
    </span>
  );
}
