import { Suspense } from "react";
import Link from "next/link";

import { Brand } from "@/components/brand";
import { MainNav, NavLinks } from "@/components/main-nav";
import { UserMenu } from "@/components/user-menu";
import { getAnalyst } from "@/lib/session";

async function SignedInUser() {
  // The session check reads the clock (token expiry): mark this as request-time work.
  const analyst = await getAnalyst();
  if (!analyst) return null;
  return <UserMenu email={analyst.email} role={analyst.role} tenantId={analyst.tenantId} />;
}

/**
 * Console header: product, the sections (Overview, Cases, Rules & models), and the signed-in account. The account
 * reads the session (a runtime API), so it streams inside its own Suspense boundary while
 * the rest of the header is part of the static shell.
 */
export function AppHeader() {
  return (
    <header className="sticky top-0 z-40 border-b bg-surface">
      <div className="mx-auto flex h-14 max-w-[90rem] items-center gap-4 px-4 sm:gap-6 sm:px-6">
        <Link href="/overview" className="shrink-0 rounded-sm text-[0.9375rem]" aria-label="LedgerGuard, overview">
          <Brand compact />
        </Link>
        <Suspense fallback={<NavLinks />}>
          <MainNav />
        </Suspense>
        <p className="hidden h-6 items-center rounded-sm border border-dashed border-rule-strong px-2 text-xs text-muted-foreground lg:inline-flex">
          Synthetic data
        </p>
        <div className="ml-auto flex min-w-0 items-center">
          <Suspense fallback={<div aria-hidden className="h-9 w-9 rounded-md bg-muted sm:w-44" />}>
            <SignedInUser />
          </Suspense>
        </div>
      </div>
    </header>
  );
}
