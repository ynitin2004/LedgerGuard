import { Suspense } from "react";
import type { Metadata } from "next";
import Link from "next/link";

import { Coefficients, PolicyVersion, RulesTable, ThresholdScale } from "@/app/rules/parts";
import { ApiUnreachable, GenericError, NoAccess } from "@/components/states";
import { buttonVariants } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { ApiError, getRiskConfig } from "@/lib/api";
import { requireAnalyst } from "@/lib/session";
import { cn } from "@/lib/utils";
import type { RiskConfig } from "@/lib/types";

export const metadata: Metadata = { title: "Rules" };

async function RulesBody() {
  const analyst = await requireAnalyst();
  if (!analyst.role) return <NoAccess email={analyst.email} />;

  let config: RiskConfig;
  try {
    config = await getRiskConfig();
  } catch (err) {
    if (!(err instanceof ApiError)) throw err;
    if (err.status === 403) return <NoAccess email={analyst.email} />;
    const retry = (
      <Link href="/rules" className={cn(buttonVariants({ variant: "outline" }), "h-9")}>
        Try again
      </Link>
    );
    return err.status === 503 ? (
      <ApiUnreachable what="the risk configuration" action={retry} />
    ) : (
      <GenericError message={`The risk configuration couldn't be loaded: ${err.message}`} action={retry} />
    );
  }

  return (
    <div className="space-y-4">
      <PolicyVersion config={config} />
      <ThresholdScale config={config} />
      <RulesTable config={config} />
      <Coefficients config={config} />
    </div>
  );
}

function RulesSkeleton() {
  return (
    <div className="space-y-4" aria-busy aria-label="Loading the risk configuration">
      <Skeleton className="h-28 rounded-lg" />
      <Skeleton className="h-80 rounded-lg" />
      <Skeleton className="h-96 rounded-lg" />
    </div>
  );
}

export default function RulesPage() {
  return (
    <div className="space-y-5">
      <div className="space-y-1">
        <h1 className="text-xl font-semibold tracking-tight">Rules</h1>
        <p className="text-sm text-muted-foreground">
          The rules, thresholds and model coefficients the engine is serving right now, as data. Model results are
          on the Models page.
        </p>
      </div>
      <Suspense fallback={<RulesSkeleton />}>
        <RulesBody />
      </Suspense>
    </div>
  );
}
