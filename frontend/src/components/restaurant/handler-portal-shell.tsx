"use client";

import { useState, type ReactNode } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useAuth } from "@/hooks/use-auth";
import { AdminNavLink } from "@/components/admin/admin-nav-link";
import { WorkspaceSwitcher } from "@/components/workspace/workspace-switcher";
import { RestaurantGeniePanel } from "@/components/restaurant/restaurant-genie-panel";
import {
  BagIcon,
  ListIcon,
  QrCodeIcon,
  SparkleIcon,
} from "@/components/customer/icons";

const NAV_ITEMS = [
  { href: "/restaurant/handler", label: "Order Queue", shortLabel: "Queue", icon: BagIcon },
  { href: "/restaurant/handler/labels", label: "QR Labels & Pickup", shortLabel: "QR & Pickup", icon: QrCodeIcon },
  { href: "/restaurant/handler/menu", label: "Dish Stock", shortLabel: "Stock", icon: ListIcon },
  { href: "/restaurant/handler/connect", label: "Connect AI", shortLabel: "Connect AI", icon: SparkleIcon },
];

export function HandlerPortalShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const { user, isLoading, logout } = useAuth();
  const [genieOpen, setGenieOpen] = useState(false);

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
    <div className="portal-shell restaurant-portal-shell">
      <header className="portal-topbar restaurant-topbar">
        <div className="topbar-left">
          <Link href="/restaurant/handler" className="brand-wordmark">
            <img src="/icons/icon.svg" alt="" width={28} height={28} style={{ borderRadius: 7 }} />
            <span className="restaurant-brand-label">Twiggy Kitchen</span>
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

        <div className="restaurant-topbar-actions">
          <WorkspaceSwitcher />
          <AdminNavLink />
          <button
            type="button"
            className={`genie-toggle-btn restaurant-genie-toggle${genieOpen ? " active" : ""}`}
            data-testid="restaurant-genie-toggle"
            aria-pressed={genieOpen}
            aria-label="Toggle Twiggy Genie assistant"
            onClick={() => setGenieOpen((prev) => !prev)}
          >
            <SparkleIcon size={15} />
            <span>Genie</span>
          </button>
          {activeMembership.role === "OWNER" && (
            <Link
              href="/restaurant/owner"
              className="btn-secondary restaurant-owner-jump-btn"
            >
              Owner Console
            </Link>
          )}
          <button
            type="button"
            className="btn-ghost restaurant-signout-btn"
            onClick={() => {
              void logout().finally(() => router.push("/login?reason=signed_out"));
            }}
          >
            Sign out
          </button>
        </div>
      </header>

      <div className={`restaurant-workspace-body${genieOpen ? " has-genie-widget" : ""}`}>
        <main className="portal-main">{children}</main>
        <RestaurantGeniePanel
          restaurantId={activeMembership.restaurantId}
          restaurantName={activeMembership.restaurantName}
          role="HANDLER"
          isOpen={genieOpen}
          onClose={() => setGenieOpen(false)}
        />
      </div>

      <nav
        className="restaurant-bottom-nav handler-bottom-nav no-print"
        aria-label="Kitchen mobile navigation"
      >
        <Link
          href="/restaurant/handler"
          className={`restaurant-bottom-nav-item${pathname === "/restaurant/handler" ? " active" : ""}`}
          aria-current={pathname === "/restaurant/handler" ? "page" : undefined}
        >
          <BagIcon size={20} />
          <span>Queue</span>
        </Link>
        <Link
          href="/restaurant/handler/labels"
          className={`restaurant-bottom-nav-item${pathname === "/restaurant/handler/labels" ? " active" : ""}`}
          aria-current={pathname === "/restaurant/handler/labels" ? "page" : undefined}
        >
          <QrCodeIcon size={20} />
          <span>QR &amp; Pickup</span>
        </Link>
        <button
          type="button"
          className={`restaurant-bottom-nav-item${genieOpen ? " active" : ""}`}
          aria-pressed={genieOpen}
          aria-label="Open Twiggy Genie assistant"
          onClick={() => setGenieOpen((prev) => !prev)}
        >
          <SparkleIcon size={20} />
          <span>Genie</span>
        </button>
        <Link
          href="/restaurant/handler/menu"
          className={`restaurant-bottom-nav-item${pathname === "/restaurant/handler/menu" ? " active" : ""}`}
          aria-current={pathname === "/restaurant/handler/menu" ? "page" : undefined}
        >
          <ListIcon size={20} />
          <span>Stock</span>
        </Link>
        <Link
          href="/restaurant/handler/connect"
          className={`restaurant-bottom-nav-item${pathname === "/restaurant/handler/connect" ? " active" : ""}`}
          aria-current={pathname === "/restaurant/handler/connect" ? "page" : undefined}
        >
          <SparkleIcon size={20} />
          <span>Connect AI</span>
        </Link>
      </nav>
    </div>
  );
}
