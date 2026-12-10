"use client";

import { useTransition } from "react";
import { ChevronsUpDown, LogOut } from "lucide-react";

import { logout } from "@/app/login/actions";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { cn } from "@/lib/utils";

const ROLE_LABEL = { analyst: "Analyst", admin: "Admin" } as const;

/**
 * The signed-in account. `sidebar`: full width at the foot of the sidebar, opening upwards.
 * `bar`: the avatar alone in the phone and tablet top bar.
 */
export function UserMenu({
  email,
  role,
  tenantId,
  placement = "sidebar",
}: {
  email: string | null;
  role: "analyst" | "admin" | null;
  tenantId: string | null;
  placement?: "sidebar" | "bar";
}) {
  const [signingOut, startSignOut] = useTransition();
  const name = email ?? "Signed in";
  const roleLabel = role ? ROLE_LABEL[role] : "No role";
  const tenantLabel = tenantId ?? (role === "admin" ? "All tenants" : "No tenant");

  return (
    <DropdownMenu>
      <DropdownMenuTrigger
        className={cn(
          "pressable flex min-w-0 items-center gap-2 rounded-md text-left transition-colors duration-150 hover:bg-muted aria-expanded:bg-muted",
          placement === "sidebar" ? "h-11 w-full px-2" : "size-10 justify-center",
        )}
        aria-label={`Account: ${name}, ${roleLabel}`}
      >
        <span
          aria-hidden
          className="grid size-6 shrink-0 place-items-center rounded-full bg-accent text-xs font-semibold text-accent-foreground uppercase"
        >
          {name.slice(0, 1)}
        </span>
        {placement === "sidebar" ? (
          <>
            <span className="flex min-w-0 flex-1 flex-col leading-tight">
              <span className="truncate text-sm">{name}</span>
              <span className="truncate text-xs text-muted-foreground">{roleLabel}</span>
            </span>
            <ChevronsUpDown aria-hidden className="size-3.5 shrink-0 text-muted-foreground" />
          </>
        ) : null}
      </DropdownMenuTrigger>
      <DropdownMenuContent
        align={placement === "sidebar" ? "start" : "end"}
        side={placement === "sidebar" ? "top" : "bottom"}
        className="w-72"
      >
        <DropdownMenuLabel className="space-y-2 py-2 font-normal">
          <span className="block truncate text-sm font-medium text-foreground">{name}</span>
          <dl className="grid grid-cols-[4.5rem_1fr] gap-x-2 gap-y-1 text-xs">
            <dt className="text-muted-foreground">Role</dt>
            <dd className="text-foreground">{roleLabel}</dd>
            <dt className="text-muted-foreground">Tenant</dt>
            <dd translate="no" className="font-mono break-all text-foreground">{tenantLabel}</dd>
          </dl>
        </DropdownMenuLabel>
        <DropdownMenuSeparator />
        <DropdownMenuItem
          disabled={signingOut}
          onSelect={(event) => {
            event.preventDefault();
            startSignOut(() => logout());
          }}
        >
          <LogOut aria-hidden />
          {signingOut ? "Signing out…" : "Sign out"}
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
