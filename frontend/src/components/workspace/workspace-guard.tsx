"use client";

import Link from "next/link";
import type { ReactNode } from "react";
import { useAuth } from "@/hooks/use-auth";
import { canAccessWorkspace } from "@/types/permissions";
import type { WorkspaceType } from "@/types/workspace";

/**
 * UX-ONLY guard. It hides UI from users who cannot use it; it is NOT a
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

  if (isLoading) {
    return (
      <div className="auth-stage">
        <p className="muted-copy">Loading Twiggy…</p>
      </div>
    );
  }

  if (!user) {
    return (
      <main className="auth-stage">
        <section className="surface-card auth-card">
          <h1>Sign in to continue</h1>
          <p className="muted-copy">
            Please sign in with your Twiggy account to browse restaurants, manage your cart, and track orders.
          </p>
          <div style={{ display: "flex", gap: 10 }}>
            <Link href="/login" className="btn-primary" style={{ flex: 1 }}>
              Sign in
            </Link>
            <Link href="/register" className="btn-secondary" style={{ flex: 1 }}>
              Register
            </Link>
          </div>
        </section>
      </main>
    );
  }

  if (!canAccessWorkspace(user.accountType, requiredWorkspace)) {
    if (user.accountType === "RESTAURANT") {
      const hasOwner = (user.restaurantMemberships ?? []).some((m) => m.role === "OWNER");
      return (
        <div className="notice denied">
          <h2>Restaurant Portal Account</h2>
          <p className="muted-copy" style={{ marginBottom: 14 }}>
            Restaurant accounts use the Restaurant Portal and do not have access to the customer portal.
          </p>
          <Link href={hasOwner ? "/restaurant/owner" : "/restaurant/handler"} className="btn-primary">
            {hasOwner ? "Go to Owner Console" : "Go to Handler Queue"}
          </Link>
        </div>
      );
    }
    if (user.accountType === "CUSTOMER_RELATIONSHIP_AGENT") {
      return (
        <div className="notice denied">
          <h2>Relationship Agent Account</h2>
          <p className="muted-copy" style={{ marginBottom: 14 }}>
            Customer Relationship Agents use the Care Desk portal and do not have access to the customer portal.
          </p>
          <Link href="/support-agent" className="btn-primary">
            Go to Care Desk
          </Link>
        </div>
      );
    }
    if (user.accountType === "CUSTOMER_RELATIONSHIP_MANAGER") {
      return (
        <div className="notice denied">
          <h2>Relationship Manager Account</h2>
          <p className="muted-copy" style={{ marginBottom: 14 }}>
            Customer Relationship Managers use the CRM Oversight Console and do not have access to the customer portal.
          </p>
          <Link href="/support-manager" className="btn-primary">
            Go to CRM Oversight
          </Link>
        </div>
      );
    }
    return (
      <div className="notice denied">
        <h2>Access denied</h2>
        <p className="muted-copy" style={{ marginBottom: 14 }}>
          Your account does not have access to this area.
        </p>
        <Link href="/restaurants" className="btn-primary">
          Return to Twiggy
        </Link>
      </div>
    );
  }

  return <>{children}</>;
}
