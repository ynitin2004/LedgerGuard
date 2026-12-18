import { Suspense } from "react";
import type { Metadata } from "next";
import Link from "next/link";
import { ArrowLeft } from "lucide-react";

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

/**
 * The product in one drawing: the score scale the engine decides on, split into its three
 * outcomes, and the AI kept to the side as advisory. No figures, so nothing here can go stale.
 */
function ScaleStory() {
  const zones = [
    { label: "Approve", tone: "bg-chart-approve/50", ink: "text-approve", w: "18%" },
    { label: "Review", tone: "bg-chart-review/50", ink: "text-review", w: "54%" },
    { label: "Decline", tone: "bg-chart-decline/50", ink: "text-decline", w: "28%" },
  ];
  return (
    <div className="w-full max-w-md space-y-8">
      <div className="space-y-3">
        <p className="text-xl font-semibold tracking-tight text-balance">
          Every payment lands on one scale. Rules and a versioned model decide where.
        </p>
        <p className="text-sm text-muted-foreground">
          Cases open for the payments the engine holds. You work them here, with the evidence the decision was
          made on.
        </p>
      </div>
      <div aria-hidden className="space-y-2">
        <div className="flex h-2 gap-0.5 overflow-hidden rounded-full">
          {zones.map((z) => (
            <span key={z.label} className={z.tone} style={{ width: z.w }} />
          ))}
        </div>
        <div className="flex font-mono text-xs">
          {zones.map((z) => (
            <span key={z.label} className={z.ink} style={{ width: z.w }}>
              {z.label}
            </span>
          ))}
        </div>
      </div>
      <div className="rounded-md border border-dashed border-advisory/40 bg-advisory-soft/40 px-4 py-3 text-sm">
        <p className="font-medium text-advisory">AI · advisory</p>
        <p className="mt-1 text-muted-foreground">
          Summaries cite the evidence they rely on and never change a decision.
        </p>
      </div>
    </div>
  );
}

export default function LoginPage({ searchParams }: PageProps<"/login">) {
  return (
    <main className="grid min-h-dvh lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
      <div className="flex flex-col px-5 py-5 sm:px-8">
        <div className="flex items-center justify-between">
          <Brand className="text-base" />
          <Link
            href="/"
            className="inline-flex h-9 items-center gap-1.5 rounded-md px-2 text-sm text-muted-foreground transition-colors duration-150 hover:bg-muted hover:text-foreground"
          >
            <ArrowLeft aria-hidden className="size-4" />
            About LedgerGuard
          </Link>
        </div>
        <div className="flex flex-1 items-center justify-center py-12">
          <div className="w-full max-w-sm space-y-7">
            <div className="space-y-1.5">
              <h1 className="text-xl font-semibold tracking-tight">Sign in to the console</h1>
              <p className="text-sm text-muted-foreground">Use the analyst account a LedgerGuard admin issued you.</p>
            </div>
            <Suspense fallback={<FormSkeleton />}>
              <LoginFormWithNext searchParams={searchParams} />
            </Suspense>
            <p className="inline-flex items-center gap-2 text-xs text-muted-foreground">
              <span aria-hidden className="size-1.5 rounded-full bg-primary" />
              Simulated data: every payment and case here is synthetic.
            </p>
          </div>
        </div>
      </div>
      <aside
        aria-label="About the console"
        className="hidden items-center justify-center border-l bg-surface px-10 lg:flex"
      >
        <ScaleStory />
      </aside>
    </main>
  );
}
