"use client";

import Link from "next/link";
import type { ReactNode } from "react";
import { useAuth } from "@/hooks/use-auth";
import { canAccessWorkspace } from "@/types/permissions";
import type { WorkspaceType } from "@/types/workspace";

/**
 * UX-ONLY guard. It hides workspace UI from users who cannot use it; it is NOT a
 * security boundary. The backend authorizes every request independently.
 */
export function WorkspaceGuard({
  requiredWorkspace,
  children,
}: {
  requiredWorkspace: WorkspaceType;
  children: ReactNode;
}) {
  const { user, isLoading } = useAuth();

  if (isLoading) return <p className="notice">Loading…</p>;

  if (!user) {
    return (
      <div className="notice">
        <h2>Authentication required</h2>
        <p>Sign-in is not implemented yet (scaffolding phase).</p>
        <Link href="/login">Go to login</Link>
      </div>
    );
  }

  if (!canAccessWorkspace(user.accountType, requiredWorkspace)) {
    return (
      <div className="notice denied">
        <h2>Workspace access denied</h2>
        <p>Your account type does not have access to this workspace.</p>
        <Link href="/genie">Return to the Customer workspace</Link>
      </div>
    );
  }

  return <>{children}</>;
}
