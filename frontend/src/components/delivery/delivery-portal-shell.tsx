"use client";

import { PortalPersonalGenie } from "@/components/customer/portal-personal-genie";

import type { ReactNode } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useAuth } from "@/hooks/use-auth";
import { AdminNavLink } from "@/components/admin/admin-nav-link";
import { WorkspaceSwitcher } from "@/components/workspace/workspace-switcher";
import {
  BagIcon,
  ClockIcon,
  HomeIcon,
  NavigationIcon,
  WalletIcon,
} from "@/components/customer/icons";

const NAV_ITEMS = [
  { href: "/delivery/dashboard", label: "Dashboard", shortLabel: "Home", icon: HomeIcon },
  { href: "/delivery/assignments", label: "Assignments", shortLabel: "Orders", icon: BagIcon },
  { href: "/delivery/active-delivery", label: "Active Delivery", shortLabel: "Navigate", icon: NavigationIcon },
  { href: "/delivery/earnings", label: "Earnings & Tips", shortLabel: "Earnings", icon: WalletIcon },
  { href: "/delivery/history", label: "History", shortLabel: "History", icon: ClockIcon },
];

export function DeliveryPortalShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const { user, isLoading, logout } = useAuth();

  if (isLoading) {
    return (
      <div className="auth-stage">
        <p className="muted-copy">Loading delivery partner portal…</p>
      </div>
    );
  }

  if (!user) {
    return (
      <main className="auth-stage">
        <section className="surface-card auth-card">
          <h1>Delivery Partner Sign In</h1>
          <p className="muted-copy">
            Sign in with your delivery partner credentials to manage availability, pickups, and earnings.
          </p>
          <Link href="/login" className="btn-primary">
            Sign in
          </Link>
        </section>
      </main>
    );
  }

  if (user.accountType !== "DELIVERY_PARTNER") {
    return (
      <div className="notice denied" data-testid="delivery-role-denied">
        <h2>Access denied</h2>
        <p className="muted-copy" style={{ marginBottom: 14 }}>
          A delivery partner account is required to access this portal.
        </p>
        <Link href="/restaurants" className="btn-primary">
          Return to Twiggy
        </Link>
      </div>
    );
  }

  return (
    <div className="portal-shell delivery-portal-shell">
      <header className="portal-topbar delivery-topbar">
        <div className="topbar-left">
          <Link href="/delivery/dashboard" className="brand-wordmark">
            <img src="/icons/icon.svg" alt="" width={28} height={28} style={{ borderRadius: 7 }} />
            <span className="delivery-brand-label">Twiggy Delivery</span>
          </Link>
          <span className="portal-role-badge delivery">Partner Portal</span>
        </div>

        <nav className="topbar-nav" aria-label="Delivery partner navigation">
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

        <div className="delivery-topbar-actions">
          <WorkspaceSwitcher />
          <AdminNavLink />
          <button
            type="button"
            className="btn-ghost delivery-signout-btn"
            onClick={() => {
              void logout().finally(() => router.push("/login?reason=signed_out"));
            }}
          >
            Sign out
          </button>
        </div>
      </header>

      <main className="portal-main">{children}<PortalPersonalGenie /></main>

      <nav className="delivery-bottom-nav" aria-label="Delivery mobile navigation">
        {NAV_ITEMS.map((item) => {
          const active = pathname === item.href;
          const Icon = item.icon;
          return (
            <Link
              key={item.href}
              href={item.href}
              className={`delivery-bottom-nav-item${active ? " active" : ""}`}
              aria-current={active ? "page" : undefined}
            >
              <Icon size={20} />
              <span>{item.shortLabel}</span>
            </Link>
          );
        })}
      </nav>
    </div>
  );
}
