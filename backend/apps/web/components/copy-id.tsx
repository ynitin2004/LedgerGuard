"use client";

import { useEffect, useState } from "react";
import { Check, Copy } from "lucide-react";

import { shortId } from "@/lib/format";
import { cn } from "@/lib/utils";

/**
 * A UUID shown short (first 8 characters) with a copy button for the full value. The
 * full id stays in the title, so hovering still reveals it.
 */
export function CopyId({
  value,
  label,
  className,
  iconOnly = false,
}: {
  value: string;
  label: string;
  className?: string;
  /** Only the copy button (the short id is shown by the caller, e.g. as a link). */
  iconOnly?: boolean;
}) {
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    if (!copied) return;
    const t = window.setTimeout(() => setCopied(false), 1600);
    return () => window.clearTimeout(t);
  }, [copied]);

  return (
    <span className={cn("inline-flex items-center gap-1", className)}>
      {iconOnly ? null : (
        <span translate="no" className="font-mono text-code tabular" title={value}>
          {shortId(value)}
        </span>
      )}
      <button
        type="button"
        onClick={() => {
          navigator.clipboard?.writeText(value).then(
            () => setCopied(true),
            () => setCopied(false),
          );
        }}
        aria-label={`Copy full ${label} ID`}
        title={`Copy ${value}`}
        className="relative grid size-6 place-items-center rounded-sm text-muted-foreground transition-colors duration-150 after:absolute after:-inset-1.5 hover:bg-muted hover:text-foreground [&_svg]:size-3.5"
      >
        {copied ? <Check aria-hidden className="text-approve" /> : <Copy aria-hidden />}
      </button>
      <span className="sr-only" aria-live="polite">
        {copied ? `${label} ID copied` : ""}
      </span>
    </span>
  );
}
