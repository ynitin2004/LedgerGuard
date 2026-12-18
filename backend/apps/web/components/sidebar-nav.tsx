"use client";

import { useState, type ReactNode } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { BrainCircuit, Inbox, LayoutDashboard, ListChecks, Menu } from "lucide-react";

import { Sheet, SheetContent, SheetDescription, SheetTitle, SheetTrigger } from "@/components/ui/sheet";
import { cn } from "@/lib/utils";

const ITEMS = [
  { href: "/overview", label: "Overview", icon: LayoutDashboard },
  { href: "/cases", label: "Case queue", icon: Inbox },
  { href: "/models", label: "Models", icon: BrainCircuit },
  { href: "/rules", label: "Rules", icon: ListChecks },
] as const;

/**
 * Console sections. The current one gets the accent's soft fill and teal ink, like the
 * approved queue design. `pathname` is undefined while the URL is not known yet (prerender).
 * `queueCount` is a server-streamed badge for the case queue.
 */
export function NavLinks({ pathname, queueCount }: { pathname?: string; queueCount?: ReactNode }) {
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
                  "pressable flex h-9 items-center gap-2.5 rounded-md px-2.5 text-sm transition-colors duration-150",
                  current
                    ? "bg-accent font-medium text-accent-foreground"
                    : "text-muted-foreground hover:bg-surface-raised hover:text-foreground",
                )}
              >
                <Icon aria-hidden className={cn("size-4 shrink-0", current && "text-primary")} />
                {label}
                {href === "/cases" ? queueCount : null}
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}

/** Reads the URL (suspends on dynamic routes under Cache Components: wrap in Suspense). */
export function MainNav({ queueCount }: { queueCount?: ReactNode }) {
  return <NavLinks pathname={usePathname()} queueCount={queueCount} />;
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
        className="pressable grid size-10 place-items-center rounded-md text-muted-foreground transition-colors duration-150 hover:bg-muted hover:text-foreground lg:hidden"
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
