"use client";

import { useEffect, useRef, useState, type ReactNode } from "react";
import Link from "next/link";

import { cn } from "@/lib/utils";

export interface TabLink {
  key: string;
  href: string;
  label: ReactNode;
  /** A count beside the label (status tabs). */
  badge?: ReactNode;
}

const FADE = "4rem";

/**
 * Tabs whose choice lives in the URL (queue views, case views): a row of links over a
 * hairline, the current one underlined in the accent. On phones the row scrolls sideways:
 * an edge fades out wherever more tabs sit past it, and the current tab is scrolled into view.
 */
export function UnderlineTabs({
  label,
  tabs,
  current,
  className,
}: {
  label: string;
  tabs: TabLink[];
  current: string | null;
  className?: string;
}) {
  const scroller = useRef<HTMLDivElement>(null);
  const [more, setMore] = useState({ start: false, end: false });

  useEffect(() => {
    const el = scroller.current;
    if (!el) return;
    const update = () => {
      const max = el.scrollWidth - el.clientWidth;
      setMore({ start: el.scrollLeft > 1, end: el.scrollLeft < max - 1 });
    };
    const activeTab = el.querySelector<HTMLElement>('[aria-current="page"]');
    if (activeTab && el.scrollWidth > el.clientWidth) {
      const left = activeTab.offsetLeft - (el.clientWidth - activeTab.offsetWidth) / 2;
      el.scrollTo({ left: Math.max(0, left), behavior: "instant" });
    }
    update();
    el.addEventListener("scroll", update, { passive: true });
    const observer = new ResizeObserver(update);
    observer.observe(el);
    return () => {
      el.removeEventListener("scroll", update);
      observer.disconnect();
    };
  }, [current]);

  const mask =
    more.start || more.end
      ? `linear-gradient(to right, ${more.start ? "transparent" : "#000"}, #000 ${FADE}, #000 calc(100% - ${FADE}), ${more.end ? "transparent" : "#000"})`
      : undefined;

  return (
    <nav aria-label={label} className={cn("-mx-4 border-b sm:mx-0", className)}>
      <div
        ref={scroller}
        className="overflow-x-auto pl-4 [scrollbar-width:none] sm:pl-0 [&::-webkit-scrollbar]:hidden"
        style={{ maskImage: mask, WebkitMaskImage: mask }}
      >
        <ul className="flex w-max gap-5 pr-4 sm:pr-0">
          {tabs.map((t) => {
            const active = t.key === current;
            return (
              <li key={t.key}>
                <Link
                  href={t.href}
                  scroll={false}
                  aria-current={active ? "page" : undefined}
                  className={cn(
                    "relative flex h-10 items-center gap-2 text-sm whitespace-nowrap transition-colors duration-150",
                    "after:absolute after:inset-x-0 after:bottom-0 after:h-0.5 after:rounded-full",
                    active ? "font-medium text-foreground after:bg-primary" : "text-muted-foreground hover:text-foreground",
                  )}
                >
                  {t.label}
                  {t.badge}
                </Link>
              </li>
            );
          })}
        </ul>
      </div>
    </nav>
  );
}
