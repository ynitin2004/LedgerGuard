import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { ChevronLeft } from "lucide-react";

import { ActionPanel } from "@/app/cases/[id]/action-panel";
import { AiSummary } from "@/app/cases/[id]/ai-summary";
import { CaseHeader } from "@/app/cases/[id]/case-header";
import { CaseTimeline } from "@/app/cases/[id]/case-timeline";
import { Evidence } from "@/app/cases/[id]/evidence";
import { ApiUnreachable, GenericError, NoAccess } from "@/components/states";
import { buttonVariants } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { ApiError, getCase } from "@/lib/api";
import { requireAnalyst } from "@/lib/session";
import type { CaseDetail } from "@/lib/types";

export const metadata: Metadata = { title: "Case" };

type CaseResult = { ok: true; detail: CaseDetail } | { ok: false; error: ApiError };

async function loadCase(id: string): Promise<CaseResult> {
  try {
    return { ok: true, detail: await getCase(id) };
  } catch (err) {
    if (err instanceof ApiError) return { ok: false, error: err };
    throw err;
  }
}

function BackLink() {
  return (
    <Link
      href="/cases"
      className="-ml-1.5 inline-flex h-8 items-center gap-1 rounded-md pr-2 pl-1 text-sm text-muted-foreground transition-colors duration-150 hover:bg-muted hover:text-foreground"
    >
      <ChevronLeft aria-hidden className="size-4" />
      Case queue
    </Link>
  );
}

/** Loading data happens inside the segment's Suspense boundary (loading.tsx). */
export default async function CasePage({ params }: PageProps<"/cases/[id]">) {
  const [analyst, { id }] = await Promise.all([requireAnalyst(), params]);
  if (!analyst.role) return <NoAccess email={analyst.email} />;

  const result = await loadCase(id);
  if (!result.ok) {
    const { error } = result;
    // 404: missing or another tenant's case (never revealed as 403). 422: not a case id.
    if (error.status === 404 || error.status === 422) notFound();
    if (error.status === 403) return <NoAccess email={analyst.email} />;
    return (
      <div className="space-y-4">
        <BackLink />
        {error.status === 503 ? (
          <ApiUnreachable
            action={
              <Link href={`/cases/${encodeURIComponent(id)}`} className={cn(buttonVariants({ variant: "outline" }), "h-9")}>
                Try again
              </Link>
            }
          />
        ) : (
          <GenericError message={`This case couldn't be loaded: ${error.message}`} />
        )}
      </div>
    );
  }

  const { detail } = result;
  return (
    <div className="space-y-4">
      <BackLink />
      <CaseHeader detail={detail} />

      {/*
        Desktop: content left, actions and history in a right rail.
        Phones: the wrappers dissolve (display: contents) and `order` puts the action
        panel right after the summary, before the long evidence list.
      */}
      <div className="flex flex-col gap-6 pt-2 lg:grid lg:grid-cols-[minmax(0,1fr)_22rem] lg:items-start xl:grid-cols-[minmax(0,1fr)_24rem]">
        <div className="contents lg:block lg:space-y-6">
          <div className="order-1">
            <AiSummary detail={detail} />
          </div>
          <div className="order-3">
            <Evidence items={detail.evidence} />
          </div>
        </div>
        <aside aria-label="Case actions and history" className="contents lg:block lg:space-y-6">
          <div className="order-2">
            <ActionPanel
              caseId={detail.id}
              status={detail.status}
              assignedTo={detail.assigned_to}
              me={analyst.userId}
              currentDecision={detail.current_decision}
            />
          </div>
          <div className="order-4">
            <CaseTimeline detail={detail} me={analyst.userId} />
          </div>
        </aside>
      </div>
    </div>
  );
}
