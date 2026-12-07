import { cn } from "@/lib/utils";

/** LedgerGuard wordmark: a ledger column with one ruled-off entry. */
export function Brand({ className }: { className?: string }) {
  return (
    <span translate="no" className={cn("inline-flex items-center gap-2 font-semibold tracking-tight", className)}>
      <svg aria-hidden viewBox="0 0 20 20" className="size-5 shrink-0" fill="none">
        <rect x="1" y="1" width="18" height="18" rx="3" className="fill-primary" />
        <path d="M6 6h8M6 10h8" stroke="white" strokeOpacity="0.55" strokeWidth="1.5" strokeLinecap="round" />
        <path d="M6 14h5" stroke="white" strokeWidth="1.75" strokeLinecap="round" />
      </svg>
      LedgerGuard
    </span>
  );
}
