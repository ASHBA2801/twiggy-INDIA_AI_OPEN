"use client";

import { useState, type ReactNode } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useAuth } from "@/hooks/use-auth";
import { apiFetch } from "@/lib/api";
import { AdminNavLink } from "@/components/admin/admin-nav-link";
import { WorkspaceSwitcher } from "@/components/workspace/workspace-switcher";
import { MorningStockModal } from "@/components/restaurant/morning-stock-modal";

const NAV_ITEMS = [
  { href: "/restaurant/owner", label: "Dashboard" },
  { href: "/restaurant/owner/orders", label: "Orders & Kitchen" },
  { href: "/restaurant/owner/handlers", label: "Handlers" },
  { href: "/restaurant/owner/settlements", label: "Settlements" },
  { href: "/restaurant/owner/menu", label: "Menu & Margins" },
  { href: "/restaurant/owner/connect", label: "Connect AI" },
];

export function OwnerPortalShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const { user, token, isLoading, logout, refreshUser } = useAuth();
  const [toggling, setToggling] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [openingModalOpen, setOpeningModalOpen] = useState(false);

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

  return (
    <div className="portal-shell">
      <header className="portal-topbar">
        <div className="topbar-left">
          <Link href="/restaurant/owner" className="brand-wordmark">
            <img src="/icons/icon.svg" alt="" width={28} height={28} style={{ borderRadius: 7 }} />
            <span>Twiggy Business</span>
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

        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <WorkspaceSwitcher />
          <AdminNavLink />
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

      <nav className="portal-mobile-tabs" aria-label="Owner mobile navigation">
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

      <main className="portal-main">{children}</main>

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
