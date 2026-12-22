"use client";

import { useState, type ReactNode } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useCart } from "@/providers/cart-provider";
import { useGenie } from "@/providers/genie-provider";
import { usePwa } from "@/providers/pwa-provider";
import { GenieSidePanel } from "@/components/customer/genie-side-panel";
import { WorkspaceSwitcher } from "@/components/workspace/workspace-switcher";
import {
  BagIcon,
  CartIcon,
  DownloadIcon,
  HomeIcon,
  MapPinIcon,
  SettingsIcon,
  SparkleIcon,
  SupportIcon,
  UserIcon,
} from "@/components/customer/icons";

export function CustomerShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const { cart, addresses, selectedAddress, selectAddress, toast } = useCart();
  const { isPanelOpen, togglePanel } = useGenie();
  const { canInstall, promptInstall } = usePwa();
  const [addrOpen, setAddrOpen] = useState(false);

  const isGeniePage = pathname === "/genie";

  return (
    <div className="customer-shell">
      <header className="customer-topbar">
        <div className="topbar-left">
          <Link href="/restaurants" className="brand-wordmark">
            <img
              src="/icons/icon.svg"
              alt=""
              width={28}
              height={28}
              style={{ borderRadius: 7 }}
            />
            <span>Twiggy</span>
          </Link>

          <div style={{ position: "relative" }}>
            <button
              type="button"
              className="address-pill"
              onClick={() => setAddrOpen((o) => !o)}
              aria-expanded={addrOpen}
              aria-label="Select delivery address"
            >
              <MapPinIcon size={15} />
              <strong>{selectedAddress?.label ?? "Location"}</strong>
              <span>{selectedAddress?.area ?? "Indiranagar"}</span>
            </button>

            {addrOpen && (
              <div
                className="surface-card"
                role="menu"
                style={{
                  position: "absolute",
                  top: "calc(100% + 8px)",
                  left: 0,
                  width: 280,
                  zIndex: 60,
                  boxShadow: "var(--shadow-md)",
                  padding: 12,
                  display: "flex",
                  flexDirection: "column",
                  gap: 6,
                }}
              >
                <div style={{ fontSize: 12, fontWeight: 700, color: "var(--muted)", padding: "2px 6px" }}>
                  Deliver to
                </div>
                {addresses.map((addr) => (
                  <button
                    key={addr.id}
                    type="button"
                    role="menuitem"
                    onClick={() => {
                      selectAddress(addr.id);
                      setAddrOpen(false);
                    }}
                    style={{
                      textAlign: "left",
                      padding: "8px 10px",
                      borderRadius: 8,
                      border:
                        selectedAddress?.id === addr.id
                          ? "1px solid var(--brand)"
                          : "1px solid transparent",
                      background:
                        selectedAddress?.id === addr.id ? "var(--brand-soft)" : "transparent",
                      cursor: "pointer",
                    }}
                  >
                    <div style={{ fontWeight: 700, fontSize: 13 }}>{addr.label}</div>
                    <div style={{ fontSize: 12, color: "var(--muted)" }}>
                      {addr.line1}, {addr.area}
                    </div>
                  </button>
                ))}
                <Link
                  href="/profile?tab=addresses"
                  onClick={() => setAddrOpen(false)}
                  style={{
                    fontSize: 12.5,
                    fontWeight: 700,
                    color: "var(--brand)",
                    padding: "6px 10px",
                  }}
                >
                  Manage addresses
                </Link>
              </div>
            )}
          </div>
        </div>

        <nav className="topbar-nav" aria-label="Customer navigation">
          <Link
            href="/restaurants"
            className={`nav-link${pathname.startsWith("/restaurants") ? " active" : ""}`}
          >
            Restaurants
          </Link>
          <Link
            href="/orders"
            className={`nav-link${pathname.startsWith("/orders") ? " active" : ""}`}
          >
            Orders
          </Link>
          <Link
            href="/support"
            className={`nav-link${pathname.startsWith("/support") ? " active" : ""}`}
          >
            <SupportIcon size={16} />
            <span>Support</span>
          </Link>
          <Link
            href="/cart"
            className={`nav-link${pathname === "/cart" ? " active" : ""}`}
            data-testid="header-cart-link"
          >
            <CartIcon size={16} />
            <span>Cart</span>
            {cart.item_count > 0 && (
              <span className="cart-count-badge num" data-testid="cart-count-badge">
                {cart.item_count}
              </span>
            )}
          </Link>
          <Link
            href="/profile"
            className={`nav-link${pathname === "/profile" ? " active" : ""}`}
          >
            <UserIcon size={16} />
            <span>Profile</span>
          </Link>
        </nav>

        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <WorkspaceSwitcher />
          <Link
            href="/profile?tab=settings"
            className="header-icon-btn"
            aria-label="App Settings"
            title="App Settings & MCP"
            data-testid="header-settings-link"
          >
            <SettingsIcon size={18} />
          </Link>
          {canInstall && (
            <button
              type="button"
              className="btn-secondary"
              style={{ minHeight: 38, padding: "0 12px", fontSize: 12.5 }}
              onClick={() => void promptInstall()}
            >
              <DownloadIcon size={15} />
              Install App
            </button>
          )}
          {!isGeniePage && (
            <button
              type="button"
              className={`genie-toggle-btn${isPanelOpen ? " active" : ""}`}
              data-testid="genie-toggle-btn"
              onClick={togglePanel}
              aria-pressed={isPanelOpen}
            >
              <SparkleIcon size={15} />
              <span>Genie</span>
            </button>
          )}
        </div>
      </header>

      <div className={`customer-workspace-body${!isGeniePage && isPanelOpen ? " has-genie-widget" : ""}`}>
        <main className="customer-main">{children}</main>
        {!isGeniePage && <GenieSidePanel variant="docked" />}
      </div>

      {cart.item_count > 0 && pathname !== "/cart" && (
        <Link href="/cart" className="mobile-cart-bar" data-testid="mobile-cart-bar">
          <span className="num">
            {cart.item_count} item{cart.item_count > 1 ? "s" : ""} · ₹{cart.bill.grand_total}
          </span>
          <span>View Cart →</span>
        </Link>
      )}

      <nav className="mobile-bottom-nav" aria-label="Mobile navigation">
        <Link
          href="/restaurants"
          className={pathname.startsWith("/restaurants") ? "active" : ""}
        >
          <HomeIcon size={20} />
          <span>Explore</span>
        </Link>
        <Link href="/cart" className={pathname === "/cart" ? "active" : ""}>
          <CartIcon size={20} />
          <span>Cart{cart.item_count > 0 ? ` (${cart.item_count})` : ""}</span>
        </Link>
        <button
          type="button"
          className={isPanelOpen && !isGeniePage ? "active" : ""}
          onClick={togglePanel}
          aria-label="Open Genie assistant"
        >
          <SparkleIcon size={20} />
          <span>Genie</span>
        </button>
        <Link href="/orders" className={pathname.startsWith("/orders") ? "active" : ""}>
          <BagIcon size={20} />
          <span>Orders</span>
        </Link>
        <Link href="/profile" className={pathname === "/profile" ? "active" : ""}>
          <UserIcon size={20} />
          <span>Profile</span>
        </Link>
      </nav>

      {toast && (
        <div
          className={`toast-banner${toast.toLowerCase().includes("allergen warning") ? " warning" : ""}`}
          role={toast.toLowerCase().includes("allergen warning") ? "alert" : "status"}
          aria-live="polite"
        >
          {toast}
        </div>
      )}
    </div>
  );
}
