import { Suspense } from "react";
import type { Metadata } from "next";

import { LoginForm } from "@/app/login/login-form";
import { Brand } from "@/components/brand";
import { Skeleton } from "@/components/ui/skeleton";

export const metadata: Metadata = { title: "Sign in" };

/** Reads ?next= (a runtime value) inside Suspense; the action re-validates it server-side. */
async function LoginFormWithNext({ searchParams }: { searchParams: PageProps<"/login">["searchParams"] }) {
  const sp = await searchParams;
  const next = typeof sp.next === "string" ? sp.next : "/cases";
  return <LoginForm next={next} />;
}

function FormSkeleton() {
  return (
    <div className="space-y-4" aria-hidden>
      <Skeleton className="h-[3.75rem]" />
      <Skeleton className="h-[3.75rem]" />
      <Skeleton className="h-10" />
    </div>
  );
}

export default function LoginPage({ searchParams }: PageProps<"/login">) {
  return (
    <main className="grid min-h-dvh place-items-center px-4 py-10">
      <div className="w-full max-w-[22rem] space-y-8">
        <Brand className="text-lg" />
        <div className="space-y-6 rounded-lg border bg-surface p-6 shadow-[0_1px_2px_rgb(24_35_45/0.06)]">
          <div className="space-y-1">
            <h1 className="text-xl font-semibold tracking-tight">Sign in</h1>
            <p className="text-sm text-muted-foreground">Analyst console for investigation cases.</p>
          </div>
          <Suspense fallback={<FormSkeleton />}>
            <LoginFormWithNext searchParams={searchParams} />
          </Suspense>
        </div>
        <p className="text-xs text-muted-foreground">
          Accounts are issued by a LedgerGuard admin. All payments and cases here are synthetic.
        </p>
      </div>
    </main>
  );
}
