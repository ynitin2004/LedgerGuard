import type { ReactNode } from "react";

import { BarAccount, BrandLink, SidebarBody } from "@/components/sidebar";
import { MobileNav } from "@/components/sidebar-nav";

/**
 * Every signed-in console page: a full-width top bar (brand, "Operations console", the
 * simulated-data marker and the account), and under it a fixed sidebar from lg up. Below lg
 * the sidebar opens as a drawer from the bar's menu button.
 */
export function ConsoleShell({ children }: { children: ReactNode }) {
  return (
    <div className="min-h-dvh">
      <a
        href="#main"
        className="sr-only z-50 rounded-md bg-surface-raised px-3 py-2 focus:not-sr-only focus:fixed focus:top-2 focus:left-2"
      >
        Skip to content
      </a>

      <header className="sticky top-0 z-40 flex h-14 items-center gap-2 border-b bg-background px-3 sm:gap-3 sm:px-5">
        <MobileNav>
          <SidebarBody withBrand />
        </MobileNav>
        <BrandLink />
        <span aria-hidden className="hidden h-5 w-px bg-border sm:block" />
        <span className="hidden text-sm text-muted-foreground sm:block">Operations console</span>
        <div className="ml-auto flex items-center gap-2 sm:gap-3">
          <span
            className="inline-flex h-7 items-center gap-1.5 rounded-full border px-2.5 text-xs text-muted-foreground"
            title="Every payment, customer and merchant in this console is synthetic"
          >
            <span aria-hidden className="size-1.5 rounded-full bg-primary" />
            Simulated data
          </span>
          <BarAccount />
        </div>
      </header>

      <div className="lg:grid lg:grid-cols-[15rem_minmax(0,1fr)]">
        <aside aria-label="Sidebar" className="hidden border-r bg-surface/60 lg:block">
          <div className="sticky top-14 h-[calc(100dvh-3.5rem)]">
            <SidebarBody />
          </div>
        </aside>
        <main id="main" className="mx-auto w-full max-w-[100rem] min-w-0 px-4 pt-5 pb-16 sm:px-6 lg:px-7 lg:pt-6">
          {children}
        </main>
      </div>
    </div>
  );
}
