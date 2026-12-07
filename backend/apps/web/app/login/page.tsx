import { Suspense } from "react";
import type { Metadata } from "next";

import { LoginForm } from "@/app/login/login-form";
import { Brand } from "@/components/brand";
import { Skeleton } from "@/components/ui/skeleton";

export const metadata: Metadata = { title: "Sign in" };

/** Reads ?next= (a runtime value) inside Suspense; the action re-validates it server-side. */
async function LoginFormWithNext({ searchParams }: { searchParams: PageProps<"/login">["searchParams"] }) {
  const sp = await searchParams;
  const next = typeof sp.next === "string" ? sp.next : "/overview";
  return <LoginForm next={next} />;
}

function FormSkeleton() {
  return (
    <div className="space-y-4" aria-hidden>
      <Skeleton className="h-[4.125rem]" />
      <Skeleton className="h-[4.125rem]" />
      <Skeleton className="mt-6 h-10" />
    </div>
  );
}

export default function LoginPage({ searchParams }: PageProps<"/login">) {
  return (
    <main className="grid min-h-dvh place-items-center px-4 py-10">
      <div className="w-full max-w-sm">
        <div className="rounded-lg border bg-surface shadow-[0_1px_2px_rgb(24_35_45/0.06)]">
          <div className="flex h-14 items-center border-b px-6">
            <Brand className="text-[0.9375rem]" />
          </div>
          <div className="space-y-6 px-6 pt-5 pb-6">
            <div className="space-y-1">
              <h1 className="text-xl font-semibold tracking-tight">Sign in</h1>
              <p className="text-sm text-muted-foreground">
                Use the analyst account a LedgerGuard admin issued you.
              </p>
            </div>
            <Suspense fallback={<FormSkeleton />}>
              <LoginFormWithNext searchParams={searchParams} />
            </Suspense>
          </div>
        </div>
        <p className="mt-4 px-1 text-xs text-muted-foreground">All payments and cases here are synthetic.</p>
      </div>
    </main>
  );
}
