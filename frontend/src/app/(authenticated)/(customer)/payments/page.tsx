"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/hooks/use-auth";
import { useCart } from "@/providers/cart-provider";
import { RazorpayCheckoutModal } from "@/components/customer/razorpay-checkout-modal";
import { ShieldCheckIcon, WalletIcon } from "@/components/customer/icons";
import type {
  RazorpayConfigResponse,
  RazorpayCreateOrderResponse,
  RazorpayTransaction,
} from "@/types/customer";

function statusColor(status: RazorpayTransaction["status"]): { bg: string; color: string } {
  if (status === "PAID") return { bg: "rgba(209, 59, 31, 0.12)", color: "#8F220E" };
  if (status === "FAILED" || status === "CANCELLED") {
    return { bg: "rgba(180, 35, 24, 0.1)", color: "#B42318" };
  }
  return { bg: "rgba(196, 106, 14, 0.12)", color: "#914C07" };
}

export default function PaymentsPortalPage() {
  const { token, user } = useAuth();
  const { cart, selectedAddress, refreshCart, showToast } = useCart();
  const router = useRouter();

  const [config, setConfig] = useState<RazorpayConfigResponse | null>(null);
  const [transactions, setTransactions] = useState<RazorpayTransaction[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const [razorpaySession, setRazorpaySession] = useState<RazorpayCreateOrderResponse | null>(null);

  const loadPortal = useCallback(async () => {
    if (!token) return;
    setLoading(true);
    setError(null);
    try {
      const [cfg, txRes] = await Promise.all([
        apiFetch<RazorpayConfigResponse>("/api/payments/razorpay/config", { token }),
        apiFetch<{ items: RazorpayTransaction[] }>("/api/payments/razorpay/transactions", { token }),
      ]);
      setConfig(cfg);
      setTransactions(txRes.items ?? []);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load Razorpay payments portal.");
    } finally {
      setLoading(false);
    }
  }, [token]);

  useEffect(() => {
    void loadPortal();
  }, [loadPortal]);

  const handleLaunchCheckout = async () => {
    if (!token) return;
    if (!selectedAddress) {
      setError("Please select a delivery address in your cart or profile first.");
      return;
    }
    setCreating(true);
    setError(null);
    try {
      const session = await apiFetch<RazorpayCreateOrderResponse>(
        "/api/payments/razorpay/create-order",
        {
          method: "POST",
          token,
          body: JSON.stringify({ address_id: selectedAddress.id }),
        },
      );
      setRazorpaySession(session);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not initialize Razorpay test payment.");
    } finally {
      setCreating(false);
    }
  };

  return (
    <div className="page-container">
      <div className="page-head">
        <div>
          <h1>Razorpay Test Payments Portal</h1>
          <p className="muted-copy" style={{ marginTop: 4, fontSize: 14 }}>
            Sandbox checkout and payment history powered by Razorpay Test Mode. No real money is charged.
          </p>
        </div>
        <button type="button" className="btn-secondary" onClick={() => void loadPortal()} disabled={loading}>
          Refresh
        </button>
      </div>

      {error && <div className="error-banner">{error}</div>}

      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(280px, 1fr))", gap: 16, marginBottom: 18 }}>
        <section className="surface-card" style={{ display: "grid", gap: 10 }}>
          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <ShieldCheckIcon size={18} />
            <h2 style={{ margin: 0, fontSize: 16 }}>Gateway Mode</h2>
          </div>
          {config ? (
            <>
              <div style={{ fontWeight: 700, fontSize: 15 }}>
                {config.live_api_configured ? "Razorpay Test API (Connected)" : "Built-in Razorpay Test Portal"}
              </div>
              <p className="muted-copy" style={{ fontSize: 13 }}>
                {config.live_api_configured
                  ? "Orders are created against Razorpay's sandbox API and verified via HMAC-SHA256."
                  : "Set RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET in backend/.env to connect live Razorpay test keys. Meanwhile, you can run full HMAC-verified test checkouts here."}
              </p>
              <div style={{ display: "grid", gap: 4, fontSize: 12.5, paddingTop: 6, borderTop: "1px solid var(--border)" }}>
                <div><strong>UPI success:</strong> <code>{config.test_instruments.upi_success}</code></div>
                <div><strong>UPI decline:</strong> <code>{config.test_instruments.upi_failure}</code></div>
                <div><strong>Test card:</strong> <code>{config.test_instruments.card_number}</code> ({config.test_instruments.card_expiry}, CVV {config.test_instruments.card_cvv})</div>
              </div>
            </>
          ) : (
            <p className="muted-copy" style={{ fontSize: 13 }}>Loading gateway status…</p>
          )}
        </section>

        <section className="surface-card" style={{ display: "grid", gap: 10 }}>
          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <WalletIcon size={18} />
            <h2 style={{ margin: 0, fontSize: 16 }}>Active Cart Checkout</h2>
          </div>
          {cart.items.length > 0 ? (
            <>
              <div style={{ fontWeight: 700, fontSize: 15 }}>
                {cart.restaurant_name} · {cart.item_count} item(s)
              </div>
              <div className="num" style={{ fontSize: 22, fontWeight: 800 }}>
                ₹{cart.bill.grand_total}
              </div>
              <p className="muted-copy" style={{ fontSize: 12.5 }}>
                Delivering to: {selectedAddress ? `${selectedAddress.label} (${selectedAddress.area})` : "No address selected"}
              </p>
              <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
                <button
                  type="button"
                  className="btn-primary"
                  disabled={creating}
                  onClick={() => void handleLaunchCheckout()}
                >
                  {creating ? "Initializing…" : `Pay ₹${cart.bill.grand_total} with Razorpay Test`}
                </button>
                <Link href="/cart" className="btn-secondary">
                  Review cart
                </Link>
              </div>
            </>
          ) : (
            <>
              <p className="muted-copy" style={{ fontSize: 13.5 }}>
                Your cart is currently empty. Add dishes from a restaurant to run a Razorpay test payment.
              </p>
              <Link href="/restaurants" className="btn-primary" style={{ width: "fit-content" }}>
                Browse restaurants
              </Link>
            </>
          )}
        </section>
      </div>

      <section className="surface-card">
        <h2 style={{ margin: "0 0 12px", fontSize: 17 }}>Test Payment Transactions</h2>
        {loading ? (
          <p className="muted-copy">Loading transactions…</p>
        ) : transactions.length === 0 ? (
          <p className="muted-copy">No Razorpay test payments yet.</p>
        ) : (
          <div style={{ overflowX: "auto" }}>
            <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 13 }}>
              <thead>
                <tr style={{ textAlign: "left", borderBottom: "1px solid var(--border)" }}>
                  <th style={{ padding: "8px 10px" }}>Razorpay Order ID</th>
                  <th style={{ padding: "8px 10px" }}>Payment ID</th>
                  <th style={{ padding: "8px 10px" }}>Method</th>
                  <th style={{ padding: "8px 10px" }}>Amount</th>
                  <th style={{ padding: "8px 10px" }}>Status</th>
                  <th style={{ padding: "8px 10px" }}>Linked Order</th>
                </tr>
              </thead>
              <tbody>
                {transactions.map((tx) => {
                  const tone = statusColor(tx.status);
                  return (
                    <tr key={tx.id} style={{ borderBottom: "1px solid var(--border)" }}>
                      <td style={{ padding: "10px" }}><code>{tx.razorpay_order_id}</code></td>
                      <td style={{ padding: "10px" }}><code>{tx.razorpay_payment_id ?? "—"}</code></td>
                      <td style={{ padding: "10px" }}>{tx.payment_method}</td>
                      <td className="num" style={{ padding: "10px", fontWeight: 700 }}>₹{tx.amount_rupees}</td>
                      <td style={{ padding: "10px" }}>
                        <span
                          style={{
                            display: "inline-block",
                            padding: "2px 8px",
                            borderRadius: 999,
                            fontSize: 11.5,
                            fontWeight: 700,
                            background: tone.bg,
                            color: tone.color,
                          }}
                        >
                          {tx.status}
                        </span>
                      </td>
                      <td style={{ padding: "10px" }}>
                        {tx.order_id ? (
                          <Link href={`/orders/${tx.order_id}`} style={{ color: "var(--brand)", fontWeight: 700 }}>
                            {tx.order_id}
                          </Link>
                        ) : (
                          <span className="muted-copy">{tx.failure_reason || "—"}</span>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {razorpaySession && token && (
        <RazorpayCheckoutModal
          token={token}
          orderSession={razorpaySession}
          customerName={user?.fullName}
          customerEmail={user?.email}
          customerPhone={user?.phone}
          onSuccess={(order, paymentId) => {
            setRazorpaySession(null);
            void refreshCart().then(() => {
              showToast(`Payment ${paymentId} verified! Order ${order.id} placed.`);
              router.push(`/orders/${order.id}`);
            });
          }}
          onClose={(msg) => {
            setRazorpaySession(null);
            if (msg) setError(msg);
            void loadPortal();
          }}
        />
      )}
    </div>
  );
}
