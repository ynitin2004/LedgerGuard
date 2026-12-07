import type { ReactNode } from "react";
import { CircleSlash, PlugZap, ShieldOff } from "lucide-react";

import { cn } from "@/lib/utils";

/**
 * Full-width message for empty, error and no-access states. Left-aligned like the rest of
 * the console: the message says what happened and what to do next.
 */
export function StateMessage({
  icon,
  title,
  children,
  action,
  tone = "neutral",
  role,
}: {
  icon: ReactNode;
  title: string;
  children?: ReactNode;
  action?: ReactNode;
  tone?: "neutral" | "error";
  role?: "alert" | "status";
}) {
  return (
    <div
      role={role}
      className={cn(
        "flex gap-3 rounded-lg border bg-surface px-4 py-5 sm:px-5",
        tone === "error" && "border-decline/30",
      )}
    >
      <div
        aria-hidden
        className={cn(
          "mt-0.5 shrink-0 [&_svg]:size-5",
          tone === "error" ? "text-decline" : "text-muted-foreground",
        )}
      >
        {icon}
      </div>
      <div className="min-w-0 space-y-1.5">
        <h2 className="text-base font-semibold">{title}</h2>
        {children ? <div className="max-w-prose text-sm text-muted-foreground">{children}</div> : null}
        {action ? <div className="pt-2">{action}</div> : null}
      </div>
    </div>
  );
}

export function ApiUnreachable({ action }: { action?: ReactNode }) {
  return (
    <StateMessage icon={<PlugZap />} title="API unreachable" tone="error" role="alert" action={action}>
      The dashboard can&apos;t reach the LedgerGuard API, so no cases can be shown. Check that the API is
      running, then reload this page.
    </StateMessage>
  );
}

export function NoAccess({ email }: { email: string | null }) {
  return (
    <StateMessage icon={<ShieldOff />} title="No dashboard access" role="alert">
      {email ? <>You&apos;re signed in as {email}, but this</> : "This"} account has no analyst or admin
      role, so it can&apos;t see cases. Ask a LedgerGuard admin to grant your account the analyst role,
      then sign in again.
    </StateMessage>
  );
}

export function GenericError({ message, action }: { message: string; action?: ReactNode }) {
  return (
    <StateMessage icon={<CircleSlash />} title="Something went wrong" tone="error" role="alert" action={action}>
      {message}
    </StateMessage>
  );
}
