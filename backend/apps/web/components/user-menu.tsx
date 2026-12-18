"use client";

import { useTransition } from "react";
import { ChevronDown, LogOut } from "lucide-react";

import { logout } from "@/app/login/actions";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";

const ROLE_LABEL = { analyst: "Analyst", admin: "Admin" } as const;

/**
 * The signed-in account in the top bar: avatar, and from md up the email and role.
 * Opens a menu with the role, tenant and sign out.
 */
export function UserMenu({
  email,
  role,
  tenantId,
}: {
  email: string | null;
  role: "analyst" | "admin" | null;
  tenantId: string | null;
}) {
  const [signingOut, startSignOut] = useTransition();
  const name = email ?? "Signed in";
  const roleLabel = role ? ROLE_LABEL[role] : "No role";
  const tenantLabel = tenantId ?? (role === "admin" ? "All tenants" : "No tenant");

  return (
    <DropdownMenu>
      <DropdownMenuTrigger
        className="pressable flex h-10 min-w-0 items-center gap-2 rounded-md px-1.5 text-left transition-colors duration-150 hover:bg-muted aria-expanded:bg-muted md:pr-2"
        aria-label={`Account: ${name}, ${roleLabel}`}
      >
        <span
          aria-hidden
          className="grid size-7 shrink-0 place-items-center rounded-full bg-accent text-xs font-semibold text-accent-foreground uppercase"
        >
          {name.slice(0, 1)}
        </span>
        <span className="hidden max-w-48 min-w-0 flex-col leading-tight md:flex">
          <span className="truncate text-sm">{name}</span>
          <span className="truncate text-xs text-muted-foreground">{roleLabel}</span>
        </span>
        <ChevronDown aria-hidden className="hidden size-3.5 shrink-0 text-muted-foreground md:block" />
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" side="bottom" className="w-72">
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
