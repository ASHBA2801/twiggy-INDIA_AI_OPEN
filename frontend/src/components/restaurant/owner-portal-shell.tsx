"use client";

import { useEffect, useState, type ReactNode } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useAuth } from "@/hooks/use-auth";
import { apiFetch } from "@/lib/api";
import { AdminNavLink } from "@/components/admin/admin-nav-link";
import { WorkspaceSwitcher } from "@/components/workspace/workspace-switcher";
import { MorningStockModal } from "@/components/restaurant/morning-stock-modal";
import { RestaurantGeniePanel } from "@/components/restaurant/restaurant-genie-panel";
import {
  BagIcon,
  BarChartIcon,
  CloseIcon,
  ListIcon,
  MenuIcon,
  SparkleIcon,
  UserIcon,
  WalletIcon,
} from "@/components/customer/icons";

const NAV_ITEMS = [
  { href: "/restaurant/owner", label: "Dashboard" },
  { href: "/restaurant/owner/orders", label: "Orders & Kitchen" },
  { href: "/restaurant/owner/handlers", label: "Handlers" },
  { href: "/restaurant/owner/settlements", label: "Settlements" },
  { href: "/restaurant/owner/menu", label: "Menu & Margins" },
  { href: "/restaurant/owner/connect", label: "Connect AI" },
];

const PRIMARY_MOBILE_ITEMS = [
  { href: "/restaurant/owner", label: "Home", icon: BarChartIcon },
  { href: "/restaurant/owner/orders", label: "Orders", icon: BagIcon },
  { href: "/restaurant/owner/menu", label: "Menu", icon: ListIcon },
  { href: "/restaurant/owner/settlements", label: "Credits", icon: WalletIcon },
];

const MORE_MOBILE_ITEMS = [
  {
    href: "/restaurant/owner/handlers",
    label: "Handlers & Kitchen Staff",
    description: "Create accounts and monitor order load",
    icon: UserIcon,
  },
  {
    href: "/restaurant/owner/connect",
    label: "Connect AI",
    description: "Manage restaurant MCP agent links",
    icon: SparkleIcon,
  },
];

export function OwnerPortalShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const { user, token, isLoading, logout, refreshUser } = useAuth();
  const [toggling, setToggling] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [openingModalOpen, setOpeningModalOpen] = useState(false);
  const [moreOpen, setMoreOpen] = useState(false);
  const [genieOpen, setGenieOpen] = useState(false);

  useEffect(() => {
    setMoreOpen(false);
  }, [pathname]);

  useEffect(() => {
    if (!moreOpen) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") setMoreOpen(false);
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [moreOpen]);

  if (isLoading) {
    return (
      <div className="auth-stage">
        <p className="muted-copy">Loading business console…</p>
      </div>
    );
  }

  if (!user) {
    return (
      <main className="auth-stage">
        <section className="surface-card auth-card">
          <h1>Restaurant Owner Sign In</h1>
          <p className="muted-copy">
            Sign in with your owner credentials to view sales analytics, manage handlers, and settle cached credits.
          </p>
          <Link href="/login" className="btn-primary">
            Sign in to Owner Console
          </Link>
        </section>
      </main>
    );
  }

  const ownerMembership = (user.restaurantMemberships ?? []).find(
    (m) => m.role === "OWNER",
  );

  if (user.accountType !== "RESTAURANT" || !ownerMembership) {
    return (
      <main className="auth-stage">
        <section className="surface-card auth-card" data-testid="owner-role-denied">
          <h1>Owner Access Required</h1>
          <p className="muted-copy">
            Financial details, turnover analytics, profit margins, and handler administration are restricted to Restaurant Owners.
          </p>
          <div style={{ display: "flex", gap: 10 }}>
            {(user.restaurantMemberships ?? []).length > 0 ? (
              <Link href="/restaurant/handler" className="btn-primary" style={{ flex: 1 }}>
                Go to Handler Queue
              </Link>
            ) : (
              <Link href="/restaurants" className="btn-primary" style={{ flex: 1 }}>
                Return to Twiggy
              </Link>
            )}
          </div>
        </section>
      </main>
    );
  }

  const handleToggleKitchen = async () => {
    if (!token) return;
    if (!ownerMembership.isOpen) {
      setOpeningModalOpen(true);
      return;
    }
    setToggling(true);
    setNotice(null);
    try {
      const res = await apiFetch<{
        is_open: boolean;
        credited_balance: number;
        auto_settled_batch: { net_credited_amount: number } | null;
      }>(`/api/restaurant/${ownerMembership.restaurantId}/owner/kitchen-status`, {
        method: "PATCH",
        token,
        body: JSON.stringify({ is_open: false }),
      });
      await refreshUser();
      if (!res.is_open && res.auto_settled_batch) {
        setNotice(
          `Kitchen closed — ₹${res.auto_settled_batch.net_credited_amount} in cached credits auto-credited!`,
        );
      } else {
        setNotice("Kitchen closed.");
      }
    } catch (err) {
      setNotice(err instanceof Error ? err.message : "Could not update kitchen status.");
    } finally {
      setToggling(false);
    }
  };

  const isMoreRouteActive = MORE_MOBILE_ITEMS.some((item) => pathname === item.href);

  return (
    <div className="portal-shell restaurant-portal-shell">
      <header className="portal-topbar restaurant-topbar">
        <div className="topbar-left">
          <Link href="/restaurant/owner" className="brand-wordmark">
            <img src="/icons/icon.svg" alt="" width={28} height={28} style={{ borderRadius: 7 }} />
            <span className="restaurant-brand-label">Twiggy Business</span>
          </Link>
          <span className="portal-role-badge owner">Owner</span>
          <button
            type="button"
            className={`kitchen-status-toggle ${ownerMembership.isOpen ? "open" : "closed"}`}
            data-testid="kitchen-status-toggle"
            disabled={toggling}
            onClick={() => void handleToggleKitchen()}
            title="Closing the kitchen automatically credits all cached payments"
          >
            <span className="status-dot" />
            <span>{ownerMembership.isOpen ? "Kitchen Open" : "Kitchen Closed"}</span>
          </button>
        </div>

        <nav className="topbar-nav" aria-label="Owner portal navigation">
          {NAV_ITEMS.map((item) => (
            <Link
              key={item.href}
              href={item.href}
              className={`nav-link${pathname === item.href ? " active" : ""}`}
            >
              {item.label}
            </Link>
          ))}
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

      {notice && (
        <div className="portal-notice-bar" role="status">
          <span>{notice}</span>
          <button
            type="button"
            className="btn-ghost"
            onClick={() => setNotice(null)}
            style={{ minHeight: 28, padding: "0 8px", fontSize: 12 }}
          >
            Dismiss
          </button>
        </div>
      )}

      <div className={`restaurant-workspace-body${genieOpen ? " has-genie-widget" : ""}`}>
        <main className="portal-main">{children}</main>
        <RestaurantGeniePanel
          restaurantId={ownerMembership.restaurantId}
          restaurantName={ownerMembership.restaurantName}
          role="OWNER"
          isOpen={genieOpen}
          onClose={() => setGenieOpen(false)}
        />
      </div>

      <nav
        className="restaurant-bottom-nav owner-bottom-nav no-print"
        aria-label="Owner mobile navigation"
      >
        {PRIMARY_MOBILE_ITEMS.map((item) => {
          const active = pathname === item.href;
          const Icon = item.icon;
          return (
            <Link
              key={item.href}
              href={item.href}
              className={`restaurant-bottom-nav-item${active ? " active" : ""}`}
              aria-current={active ? "page" : undefined}
            >
              <Icon size={20} />
              <span>{item.label}</span>
            </Link>
          );
        })}
        <button
          type="button"
          className={`restaurant-bottom-nav-item${moreOpen || isMoreRouteActive ? " active" : ""}`}
          aria-expanded={moreOpen}
          aria-haspopup="dialog"
          onClick={() => setMoreOpen((prev) => !prev)}
        >
          <MenuIcon size={20} />
          <span>More</span>
        </button>
      </nav>

      {moreOpen && (
        <div
          className="restaurant-more-backdrop no-print"
          onClick={(e) => {
            if (e.target === e.currentTarget) setMoreOpen(false);
          }}
        >
          <div
            className="restaurant-more-sheet"
            role="dialog"
            aria-modal="true"
            aria-label="More owner sections"
          >
            <div className="restaurant-more-header">
              <h2>More Owner Tools</h2>
              <button
                type="button"
                className="icon-btn"
                aria-label="Close menu"
                onClick={() => setMoreOpen(false)}
              >
                <CloseIcon size={18} />
              </button>
            </div>
            <div className="restaurant-more-list">
              <button
                type="button"
                className={`restaurant-more-link${genieOpen ? " active" : ""}`}
                onClick={() => {
                  setMoreOpen(false);
                  setGenieOpen(true);
                }}
              >
                <SparkleIcon size={20} />
                <span>
                  <strong>Twiggy Genie AI</strong>
                  <small>Ask about orders, stock, credits, or insights</small>
                </span>
              </button>
              {MORE_MOBILE_ITEMS.map((item) => {
                const active = pathname === item.href;
                const Icon = item.icon;
                return (
                  <Link
                    key={item.href}
                    href={item.href}
                    className={`restaurant-more-link${active ? " active" : ""}`}
                    aria-current={active ? "page" : undefined}
                    onClick={() => setMoreOpen(false)}
                  >
                    <Icon size={20} />
                    <span>
                      <strong>{item.label}</strong>
                      <small>{item.description}</small>
                    </span>
                  </Link>
                );
              })}
            </div>
          </div>
        </div>
      )}

      {token && (
        <MorningStockModal
          open={openingModalOpen}
          restaurantId={ownerMembership.restaurantId}
          token={token}
          openKitchenOnSubmit={true}
          onClose={() => setOpeningModalOpen(false)}
          onSaved={async (msg) => {
            await refreshUser();
            setNotice(msg);
          }}
        />
      )}
    </div>
  );
}
