import type { ReactNode } from "react";

import { BarAccount, BrandLink, SidebarBody } from "@/components/sidebar";
import { MobileNav } from "@/components/sidebar-nav";

/**
 * Every signed-in console page: skip link, a fixed sidebar from lg up (navigation, case
 * counts, account), and below lg a slim top bar whose menu button opens the same sidebar
 * as a drawer.
 */
export function ConsoleShell({ children }: { children: ReactNode }) {
  return (
    <div className="min-h-dvh lg:grid lg:grid-cols-[15rem_minmax(0,1fr)]">
      <a
        href="#main"
        className="sr-only z-50 rounded-md bg-surface-raised px-3 py-2 focus:not-sr-only focus:fixed focus:top-2 focus:left-2"
      >
        Skip to content
      </a>

      <aside aria-label="Sidebar" className="hidden border-r bg-surface lg:block">
        <div className="sticky top-0 h-dvh">
          <SidebarBody />
        </div>
      </aside>

      <div className="min-w-0">
        <header className="sticky top-0 z-40 flex h-14 items-center gap-3 border-b bg-surface px-4 sm:px-6 lg:hidden">
          <MobileNav>
            <SidebarBody />
          </MobileNav>
          <BrandLink />
          <div className="ml-auto">
            <BarAccount />
          </div>
        </header>
        <main id="main" className="mx-auto w-full max-w-[90rem] px-4 pt-6 pb-16 sm:px-6 lg:px-8 lg:pt-8">
          {children}
        </main>
      </div>
    </div>
  );
}
