"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

import { cn } from "@/lib/utils";

const ITEMS = [
  { href: "/overview", label: "Overview" },
  { href: "/cases", label: "Cases" },
  { href: "/rules", label: "Rules & models", short: "Rules" },
] as const;

/**
 * Console sections. The current section carries a 2px accent rule on the header's edge.
 * `pathname` is undefined while the URL is not known yet (prerender of a dynamic route).
 */
export function NavLinks({ pathname }: { pathname?: string }) {
  return (
    <nav aria-label="Main" className="flex h-full min-w-0 items-stretch gap-4 sm:gap-5">
      {ITEMS.map((item) => {
        const current = pathname !== undefined && (pathname === item.href || pathname.startsWith(`${item.href}/`));
        return (
          <Link
            key={item.href}
            href={item.href}
            aria-current={current ? "page" : undefined}
            className={cn(
              "relative flex items-center px-0.5 text-sm whitespace-nowrap transition-colors duration-150",
              "after:absolute after:inset-x-0 after:-bottom-px after:h-0.5 after:rounded-full",
              current
                ? "font-medium text-foreground after:bg-primary"
                : "text-muted-foreground hover:text-foreground",
            )}
          >
            {"short" in item ? (
              <>
                <span className="sm:hidden">{item.short}</span>
                <span className="hidden sm:inline">{item.label}</span>
              </>
            ) : (
              item.label
            )}
          </Link>
        );
      })}
    </nav>
  );
}

/** Reads the URL (suspends on dynamic routes under Cache Components: wrap in Suspense). */
export function MainNav() {
  return <NavLinks pathname={usePathname()} />;
}
