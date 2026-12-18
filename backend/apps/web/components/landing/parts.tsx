import Link from "next/link";
import type { ComponentProps, ReactNode } from "react";

import type { Source } from "@/lib/landing-facts";
import { cn } from "@/lib/utils";

/** Buttons. "dark" is the one primary action; "light" sits on the ink band; "quiet" is secondary. */
export function PillLink({
  href,
  tone = "dark",
  size = "md",
  className,
  children,
}: {
  href: string;
  tone?: "dark" | "light" | "quiet" | "outline";
  size?: "sm" | "md";
  className?: string;
  children: ReactNode;
}) {
  return (
    <Link
      href={href}
      className={cn(
        "pressable inline-flex items-center justify-center rounded-full font-medium whitespace-nowrap",
        "transition-[background-color,border-color,color,transform] duration-150",
        size === "sm" ? "h-9 px-4 text-sm" : "h-12 px-6 text-[0.9375rem]",
        tone === "dark" && "bg-lp-ink text-white hover:bg-[#243338]",
        tone === "light" && "bg-white text-lp-ink hover:bg-[#e6ecea]",
        tone === "quiet" && "bg-lp-paper text-lp-ink ring-1 ring-lp-rule hover:ring-lp-ghost",
        tone === "outline" && "border border-white/30 text-white hover:border-white/60",
        className,
      )}
    >
      {children}
    </Link>
  );
}

export function SectionHeading({
  id,
  title,
  lead,
  className,
}: {
  id: string;
  title: ReactNode;
  lead?: ReactNode;
  className?: string;
}) {
  return (
    <div className={cn("max-w-3xl space-y-4", className)}>
      <h2
        id={id}
        className="text-[2rem] leading-[1.08] font-semibold tracking-[-0.035em] text-balance sm:text-[2.625rem]"
      >
        {title}
      </h2>
      {lead ? <p className="max-w-[60ch] text-[1.0625rem] leading-7 text-pretty text-lp-body">{lead}</p> : null}
    </div>
  );
}

/** A plain list of points beside a product image: title and one sentence, hairlines between. */
export function PointList({ items }: { items: { title: string; body: ReactNode }[] }) {
  return (
    <ul className="divide-y divide-lp-rule border-y border-lp-rule">
      {items.map((it) => (
        <li key={it.title} className="space-y-1 py-4">
          <p className="font-medium tracking-[-0.01em]">{it.title}</p>
          <p className="text-[0.9375rem] leading-6 text-pretty text-lp-quiet">{it.body}</p>
        </li>
      ))}
    </ul>
  );
}

/** Where a number comes from, printed under it. */
export function Cite({ source, className }: { source: Source; className?: string }) {
  return (
    <p className={cn("text-xs leading-5 text-lp-quiet", className)}>
      Source: <span translate="no" className="font-mono text-lp-body">{source.doc}</span>, {source.section}
    </p>
  );
}

export function Container({ className, ...props }: ComponentProps<"div">) {
  return <div className={cn("mx-auto w-full max-w-[76rem] px-5 sm:px-8", className)} {...props} />;
}
