"use client";

import { useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";
import type {
  CustomerOrder,
  RazorpayCreateOrderResponse,
  RazorpayVerifyResponse,
} from "@/types/customer";
import { CloseIcon, ShieldCheckIcon } from "@/components/customer/icons";

interface RazorpayCheckoutInstance {
  open: () => void;
  on: (event: string, handler: (response: unknown) => void) => void;
}

declare global {
  interface Window {
    Razorpay?: new (options: Record<string, unknown>) => RazorpayCheckoutInstance;
  }
}

const TEST_INSTRUMENTS = [
  { id: "UPI", label: "UPI (Test)", detail: "success@razorpay" },
  { id: "CARD", label: "Card (Test)", detail: "4111 1111 1111 1111 · 12/28 · 123" },
  { id: "NETBANKING", label: "Netbanking (Test)", detail: "HDFC Test Bank" },
  { id: "WALLET", label: "Wallet (Test)", detail: "Twiggy / Razorpay Test Wallet" },
] as const;

function loadRazorpayScript(): Promise<boolean> {
  if (typeof window === "undefined") return Promise.resolve(false);
  if (window.Razorpay) return Promise.resolve(true);
  return new Promise((resolve) => {
    const existing = document.querySelector<HTMLScriptElement>(
      'script[src="https://checkout.razorpay.com/v1/checkout.js"]',
    );
    if (existing) {
      existing.addEventListener("load", () => resolve(Boolean(window.Razorpay)));
      existing.addEventListener("error", () => resolve(false));
      return;
    }
    const script = document.createElement("script");
    script.src = "https://checkout.razorpay.com/v1/checkout.js";
    script.async = true;
    script.onload = () => resolve(Boolean(window.Razorpay));
    script.onerror = () => resolve(false);
    document.body.appendChild(script);
  });
}

export function RazorpayCheckoutModal({
  token,
  orderSession,
  customerName,
  customerEmail,
  customerPhone,
  onSuccess,
  onClose,
}: {
  token: string;
  orderSession: RazorpayCreateOrderResponse;
  customerName?: string;
  customerEmail?: string;
  customerPhone?: string;
  onSuccess: (order: CustomerOrder, paymentId: string) => void;
  onClose: (message?: string) => void;
}) {
  const [instrument, setInstrument] = useState<(typeof TEST_INSTRUMENTS)[number]["id"]>("UPI");
  const [processing, setProcessing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [fallbackPortal, setFallbackPortal] = useState(orderSession.mode === "TEST_PORTAL");

  useEffect(() => {
    if (orderSession.mode !== "RAZORPAY_TEST" || !orderSession.key_id) {
      setFallbackPortal(true);
      return;
    }
    let cancelled = false;
    void loadRazorpayScript().then((loaded) => {
      if (cancelled) return;
      if (!loaded || !window.Razorpay) {
        setFallbackPortal(true);
        return;
      }
      const rzp = new window.Razorpay({
        key: orderSession.key_id,
        amount: orderSession.amount_paise,
        currency: orderSession.currency,
        name: "Twiggy",
        description: `Test order from ${orderSession.restaurant_name}`,
        order_id: orderSession.razorpay_order_id,
        prefill: {
          name: customerName ?? "",
          email: customerEmail ?? "",
          contact: customerPhone ?? "",
        },
        theme: { color: "#D13B1F" },
        handler: async (resp: {
          razorpay_order_id?: string;
          razorpay_payment_id?: string;
          razorpay_signature?: string;
        }) => {
          try {
            setProcessing(true);
            const verified = await apiFetch<RazorpayVerifyResponse>("/api/payments/razorpay/verify", {
              method: "POST",
              token,
              body: JSON.stringify({
                razorpay_order_id: resp.razorpay_order_id ?? orderSession.razorpay_order_id,
                razorpay_payment_id: resp.razorpay_payment_id,
                razorpay_signature: resp.razorpay_signature,
                instrument: "UPI",
              }),
            });
            onSuccess(verified.order, verified.transaction.razorpay_payment_id ?? "");
          } catch (err) {
            setError(err instanceof Error ? err.message : "Payment verification failed.");
            setFallbackPortal(true);
          } finally {
            setProcessing(false);
          }
        },
        modal: {
          ondismiss: async () => {
            await apiFetch("/api/payments/razorpay/fail", {
              method: "POST",
              token,
              body: JSON.stringify({
                razorpay_order_id: orderSession.razorpay_order_id,
                reason: "Checkout closed by customer",
                cancelled: true,
              }),
            }).catch(() => {});
            onClose("Razorpay checkout cancelled. Your cart is preserved.");
          },
        },
      });
      rzp.on("payment.failed", (resp: unknown) => {
        const errObj = (resp as { error?: { description?: string } })?.error;
        const msg = errObj?.description ?? "Razorpay test payment failed.";
        void apiFetch("/api/payments/razorpay/fail", {
          method: "POST",
          token,
          body: JSON.stringify({
            razorpay_order_id: orderSession.razorpay_order_id,
            reason: msg,
            cancelled: false,
          }),
        }).catch(() => {});
        onClose(msg);
      });
      rzp.open();
    });
    return () => {
      cancelled = true;
    };
  }, [orderSession, token, customerName, customerEmail, customerPhone, onSuccess, onClose]);

  const handleSimulateSuccess = async () => {
    setError(null);
    setProcessing(true);
    try {
      const verified = await apiFetch<RazorpayVerifyResponse>("/api/payments/razorpay/verify", {
        method: "POST",
        token,
        body: JSON.stringify({
          razorpay_order_id: orderSession.razorpay_order_id,
          instrument,
        }),
      });
      onSuccess(verified.order, verified.transaction.razorpay_payment_id ?? "");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not complete test payment.");
    } finally {
      setProcessing(false);
    }
  };

  const handleSimulateFailure = async () => {
    setError(null);
    setProcessing(true);
    try {
      await apiFetch("/api/payments/razorpay/fail", {
        method: "POST",
        token,
        body: JSON.stringify({
          razorpay_order_id: orderSession.razorpay_order_id,
          reason: "Simulated test payment decline (failure@razorpay)",
          cancelled: false,
        }),
      });
      onClose("Test payment declined. Your cart is preserved so you can retry.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not record payment failure.");
    } finally {
      setProcessing(false);
    }
  };

  const handleCancel = async () => {
    await apiFetch("/api/payments/razorpay/fail", {
      method: "POST",
      token,
      body: JSON.stringify({
        razorpay_order_id: orderSession.razorpay_order_id,
        reason: "Checkout closed by customer",
        cancelled: true,
      }),
    }).catch(() => {});
    onClose("Razorpay test payment cancelled. Your cart is preserved.");
  };

  if (!fallbackPortal && orderSession.mode === "RAZORPAY_TEST") {
    return (
      <div className="modal-backdrop" role="dialog" aria-modal="true" aria-label="Opening Razorpay Checkout">
        <div className="surface-card" style={{ maxWidth: 420, width: "100%", textAlign: "center", padding: 24 }}>
          <h2 style={{ margin: "0 0 8px", fontSize: 18 }}>Opening Razorpay Test Checkout…</h2>
          <p className="muted-copy" style={{ fontSize: 13.5 }}>
            Complete the test payment in the Razorpay popup window.
          </p>
          <button
            type="button"
            className="btn-ghost"
            style={{ marginTop: 12 }}
            onClick={() => void handleCancel()}
          >
            Cancel
          </button>
        </div>
      </div>
    );
  }

  return (
    <div
      className="modal-backdrop"
      role="dialog"
      aria-modal="true"
      aria-label="Razorpay Test Payments Portal"
      data-testid="razorpay-test-modal"
      style={{
        position: "fixed",
        inset: 0,
        zIndex: 120,
        display: "grid",
        placeItems: "center",
        padding: 16,
        background: "rgba(31, 22, 20, 0.56)",
      }}
    >
      <div
        className="surface-card"
        style={{
          maxWidth: 460,
          width: "100%",
          padding: 0,
          overflow: "hidden",
          borderRadius: 16,
          boxShadow: "0 20px 50px rgba(0,0,0,0.28)",
        }}
      >
        <div
          style={{
            background: "#D13B1F",
            color: "#FFF9F5",
            padding: "16px 20px",
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            gap: 12,
          }}
        >
          <div>
            <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <strong style={{ fontSize: 17 }}>Razorpay · Twiggy</strong>
              <span
                style={{
                  fontSize: 10.5,
                  fontWeight: 800,
                  letterSpacing: "0.06em",
                  padding: "2px 7px",
                  borderRadius: 999,
                  background: "rgba(255,249,245,0.22)",
                }}
              >
                TEST MODE
              </span>
            </div>
            <div style={{ fontSize: 12.5, opacity: 0.9, marginTop: 2 }}>
              {orderSession.restaurant_name} · <span className="num">₹{orderSession.amount_rupees}</span>
            </div>
          </div>
          <button
            type="button"
            aria-label="Close Razorpay test modal"
            onClick={() => void handleCancel()}
            style={{
              background: "transparent",
              border: 0,
              color: "#FFF9F5",
              cursor: "pointer",
              padding: 4,
            }}
          >
            <CloseIcon size={20} />
          </button>
        </div>

        <div style={{ padding: 20, display: "grid", gap: 14 }}>
          <div
            style={{
              display: "flex",
              justifyContent: "space-between",
              alignItems: "center",
              fontSize: 12.5,
              padding: "8px 12px",
              borderRadius: 10,
              background: "var(--bg)",
              border: "1px solid var(--border)",
            }}
          >
            <span className="muted-copy">Razorpay Order ID</span>
            <code style={{ fontFamily: "var(--font-mono, monospace)", fontWeight: 600 }}>
              {orderSession.razorpay_order_id}
            </code>
          </div>

          {error && <div className="error-banner">{error}</div>}

          <div style={{ display: "grid", gap: 8 }}>
            <div style={{ fontSize: 13, fontWeight: 700 }}>Select test payment method</div>
            {TEST_INSTRUMENTS.map((opt) => {
              const selected = instrument === opt.id;
              return (
                <label
                  key={opt.id}
                  style={{
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "space-between",
                    gap: 10,
                    padding: "10px 12px",
                    borderRadius: 10,
                    border: selected ? "1.5px solid var(--brand)" : "1px solid var(--border)",
                    background: selected ? "var(--brand-soft)" : "var(--bg)",
                    cursor: "pointer",
                  }}
                >
                  <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                    <input
                      type="radio"
                      name="rzp-test-instrument"
                      checked={selected}
                      onChange={() => setInstrument(opt.id)}
                    />
                    <div>
                      <div style={{ fontWeight: 700, fontSize: 13.5 }}>{opt.label}</div>
                      <div className="muted-copy" style={{ fontSize: 12 }}>
                        {opt.detail}
                      </div>
                    </div>
                  </div>
                </label>
              );
            })}
          </div>

          <div style={{ display: "grid", gap: 8, marginTop: 4 }}>
            <button
              type="button"
              className="btn-primary"
              data-testid="razorpay-pay-success-btn"
              disabled={processing}
              onClick={() => void handleSimulateSuccess()}
              style={{ width: "100%", minHeight: 46 }}
            >
              {processing ? "Verifying payment…" : `Pay ₹${orderSession.amount_rupees} (Test Success)`}
            </button>
            <button
              type="button"
              className="btn-secondary"
              data-testid="razorpay-pay-fail-btn"
              disabled={processing}
              onClick={() => void handleSimulateFailure()}
              style={{ width: "100%", minHeight: 42 }}
            >
              Simulate Payment Failure
            </button>
          </div>

          <div
            className="muted-copy"
            style={{
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              gap: 6,
              fontSize: 11.5,
            }}
          >
            <ShieldCheckIcon size={14} />
            <span>No real money is charged. HMAC-SHA256 verified test transaction.</span>
          </div>
        </div>
      </div>
    </div>
  );
}
