"use client";

import { useState, type ReactNode } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { BrainCircuit, Gauge, Inbox, ListChecks, Menu } from "lucide-react";

import { Sheet, SheetContent, SheetDescription, SheetTitle, SheetTrigger } from "@/components/ui/sheet";
import { cn } from "@/lib/utils";

const ITEMS = [
  { href: "/overview", label: "Overview", icon: Gauge },
  { href: "/cases", label: "Cases", icon: Inbox },
  { href: "/models", label: "Models", icon: BrainCircuit },
  { href: "/rules", label: "Rules", icon: ListChecks },
] as const;

/**
 * Console sections. The current one gets the raised surface and a 2px accent rule on its
 * leading edge. `pathname` is undefined while the URL is not known yet (prerender).
 */
export function NavLinks({ pathname }: { pathname?: string }) {
  return (
    <nav aria-label="Main">
      <ul className="space-y-0.5">
        {ITEMS.map(({ href, label, icon: Icon }) => {
          const current = pathname !== undefined && (pathname === href || pathname.startsWith(`${href}/`));
          return (
            <li key={href}>
              <Link
                href={href}
                aria-current={current ? "page" : undefined}
                className={cn(
                  "pressable relative flex h-9 items-center gap-2.5 rounded-md px-2.5 text-sm transition-colors duration-150",
                  "before:absolute before:inset-y-2 before:left-0 before:w-0.5 before:rounded-full",
                  current
                    ? "bg-surface-raised font-medium text-foreground before:bg-primary"
                    : "text-muted-foreground hover:bg-surface-raised/60 hover:text-foreground",
                )}
              >
                <Icon aria-hidden className={cn("size-4 shrink-0", current && "text-primary")} />
                {label}
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}

/** Reads the URL (suspends on dynamic routes under Cache Components: wrap in Suspense). */
export function MainNav() {
  return <NavLinks pathname={usePathname()} />;
}

/**
 * Below lg the sidebar becomes a drawer behind a menu button. Any link inside closes it,
 * so the drawer never stays open over the page it just navigated to.
 */
export function MobileNav({ children }: { children: ReactNode }) {
  const [open, setOpen] = useState(false);
  return (
    <Sheet open={open} onOpenChange={setOpen}>
      <SheetTrigger
        className="pressable -ml-1.5 grid size-10 place-items-center rounded-md text-muted-foreground transition-colors duration-150 hover:bg-muted hover:text-foreground"
        aria-label="Open navigation"
      >
        <Menu aria-hidden className="size-5" />
      </SheetTrigger>
      <SheetContent
        onClick={(e) => {
          if ((e.target as HTMLElement).closest("a")) setOpen(false);
        }}
      >
        <SheetTitle className="sr-only">Navigation</SheetTitle>
        <SheetDescription className="sr-only">Console sections and case counts</SheetDescription>
        {children}
      </SheetContent>
    </Sheet>
  );
}
