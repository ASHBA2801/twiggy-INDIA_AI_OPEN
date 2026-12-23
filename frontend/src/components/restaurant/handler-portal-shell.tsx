"use client";

import type { ReactNode } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useAuth } from "@/hooks/use-auth";
import { AdminNavLink } from "@/components/admin/admin-nav-link";
import { WorkspaceSwitcher } from "@/components/workspace/workspace-switcher";

const NAV_ITEMS = [
  { href: "/restaurant/handler", label: "Order Queue" },
  { href: "/restaurant/handler/labels", label: "QR Labels & Pickup" },
  { href: "/restaurant/handler/menu", label: "Dish Stock" },
  { href: "/restaurant/handler/connect", label: "Connect AI" },
];

export function HandlerPortalShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const { user, isLoading, logout } = useAuth();

  if (isLoading) {
    return (
      <div className="auth-stage">
        <p className="muted-copy">Loading kitchen station…</p>
      </div>
    );
  }

  if (!user) {
    return (
      <main className="auth-stage">
        <section className="surface-card auth-card">
          <h1>Kitchen Handler Sign In</h1>
          <p className="muted-copy">
            Sign in with your restaurant handler credentials to manage incoming orders and packing QR labels.
          </p>
          <Link href="/login" className="btn-primary">
            Sign in to Kitchen Portal
          </Link>
        </section>
      </main>
    );
  }

  const memberships = user.restaurantMemberships ?? [];
  if (user.accountType !== "RESTAURANT" || memberships.length === 0) {
    return (
      <div className="notice denied" data-testid="handler-role-denied">
        <h2>Access denied</h2>
        <p className="muted-copy" style={{ marginBottom: 14 }}>
          An active restaurant staff membership is required to view the kitchen queue.
        </p>
        <Link href="/restaurants" className="btn-primary">
          Return to Twiggy
        </Link>
      </div>
    );
  }

  const activeMembership = memberships[0];

  return (
    <div className="portal-shell">
      <header className="portal-topbar">
        <div className="topbar-left">
          <Link href="/restaurant/handler" className="brand-wordmark">
            <img src="/icons/icon.svg" alt="" width={28} height={28} style={{ borderRadius: 7 }} />
            <span>Twiggy Kitchen</span>
          </Link>
          <span className="portal-role-badge handler">
            {activeMembership.role === "OWNER" ? "Owner · Station View" : "Handler Station"}
          </span>
          <span className="portal-station-chip">{activeMembership.stationLabel}</span>
        </div>

        <nav className="topbar-nav" aria-label="Kitchen handler navigation">
          {NAV_ITEMS.map((item) => {
            const active = pathname === item.href;
            return (
              <Link
                key={item.href}
                href={item.href}
                className={`nav-link${active ? " active" : ""}`}
              >
                {item.label}
              </Link>
            );
          })}
        </nav>

        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <WorkspaceSwitcher />
          <AdminNavLink />
          {activeMembership.role === "OWNER" && (
            <Link href="/restaurant/owner" className="btn-secondary" style={{ minHeight: 36, padding: "0 12px", fontSize: 12.5 }}>
              Owner Console
            </Link>
          )}
          <button
            type="button"
            className="btn-ghost"
            onClick={() => {
              void logout().finally(() => router.push("/login?reason=signed_out"));
            }}
            style={{ fontSize: 13 }}
          >
            Sign out
          </button>
        </div>
      </header>

      <nav className="portal-mobile-tabs" aria-label="Kitchen mobile navigation">
        {NAV_ITEMS.map((item) => (
          <Link
            key={item.href}
            href={item.href}
            className={pathname === item.href ? "active" : ""}
          >
            {item.label}
          </Link>
        ))}
      </nav>

      <main className="portal-main">{children}</main>
    </div>
  );
}
