import Image from "next/image";
import Link from "next/link";
import type { ComponentProps, ReactNode } from "react";

import { cn } from "@/lib/utils";

/** Pill buttons. "dark" is the one primary action; "light" sits on dark bands. */
export function PillLink({
  href,
  tone = "dark",
  size = "md",
  className,
  children,
}: {
  href: string;
  tone?: "dark" | "light" | "outline";
  size?: "sm" | "md";
  className?: string;
  children: ReactNode;
}) {
  return (
    <Link
      href={href}
      className={cn(
        "pressable inline-flex items-center justify-center rounded-full font-medium whitespace-nowrap",
        "transition-[background-color,border-color,transform] duration-150",
        size === "sm" ? "h-9 px-4 text-sm" : "h-12 px-6 text-[0.9375rem]",
        tone === "dark" && "bg-lp-ink text-white hover:bg-[#23323a]",
        tone === "light" && "bg-white text-lp-ink hover:bg-[#e8eef0]",
        tone === "outline" && "border border-white/25 text-white hover:border-white/50",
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
  align = "left",
  className,
}: {
  id: string;
  title: ReactNode;
  lead?: ReactNode;
  align?: "left" | "center";
  className?: string;
}) {
  return (
    <div className={cn("max-w-3xl space-y-4", align === "center" && "mx-auto text-center", className)}>
      <h2
        id={id}
        className="text-[2rem] leading-[1.08] font-semibold tracking-[-0.035em] text-balance sm:text-[2.75rem]"
      >
        {title}
      </h2>
      {lead ? (
        <p
          className={cn(
            "max-w-[60ch] text-[1.0625rem] leading-7 text-pretty text-lp-quiet",
            align === "center" && "mx-auto",
          )}
        >
          {lead}
        </p>
      ) : null}
    </div>
  );
}

/** A real console screen in a dark frame: hairline edge, one low shadow, no fake window chrome. */
export function ProductShot({
  src,
  alt,
  width,
  height,
  sizes,
  className,
  imgClassName,
  preload,
}: {
  src: string;
  alt: string;
  width: number;
  height: number;
  sizes: string;
  className?: string;
  imgClassName?: string;
  preload?: boolean;
}) {
  return (
    <figure className={cn("lp-frame overflow-hidden rounded-xl", className)}>
      <Image
        src={src}
        alt={alt}
        width={width}
        height={height}
        sizes={sizes}
        preload={preload}
        className={cn("block h-auto w-full", imgClassName)}
      />
    </figure>
  );
}

/** Icon + title + one line: the feature lists beside each product shot. */
export function FeatureList({ items }: { items: { icon: ReactNode; title: string; body: ReactNode }[] }) {
  return (
    <ul className="divide-y divide-lp-rule border-y border-lp-rule">
      {items.map((it) => (
        <li key={it.title} className="grid grid-cols-[2.25rem_minmax(0,1fr)] gap-x-3 py-4">
          <span
            aria-hidden
            className="mt-0.5 grid size-8 place-items-center rounded-lg bg-lp-paper text-lp-ink ring-1 ring-lp-rule [&_svg]:size-4"
          >
            {it.icon}
          </span>
          <div className="space-y-1">
            <p className="font-medium tracking-[-0.01em]">{it.title}</p>
            <p className="text-[0.9375rem] leading-6 text-pretty text-lp-quiet">{it.body}</p>
          </div>
        </li>
      ))}
    </ul>
  );
}

export function Container({ className, ...props }: ComponentProps<"div">) {
  return <div className={cn("mx-auto w-full max-w-[76rem] px-5 sm:px-8", className)} {...props} />;
}
