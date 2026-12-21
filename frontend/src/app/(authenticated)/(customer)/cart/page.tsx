"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/hooks/use-auth";
import { useCart } from "@/providers/cart-provider";
import type { CustomerOrder } from "@/types/customer";
import { MapPinIcon } from "@/components/customer/icons";

const AVAILABLE_COUPONS = [
  { code: "TWIGGY50", desc: "Flat ₹50 off on orders above ₹199" },
  { code: "HERB20", desc: "20% off up to ₹80 on orders above ₹149" },
  { code: "FREEDEL", desc: "Free delivery on orders above ₹249" },
];

const TIP_OPTIONS = [0, 20, 30, 50];

export default function CartPage() {
  const { token } = useAuth();
  const router = useRouter();
  const {
    cart,
    addresses,
    selectedAddress,
    selectAddress,
    setItemQuantity,
    updateCartMeta,
    clearCart,
    refreshCart,
    showToast,
  } = useCart();

  const [couponDraft, setCouponDraft] = useState("");
  const [instructions, setInstructions] = useState(cart.cooking_instructions);
  const [paymentMethod, setPaymentMethod] = useState<"UPI" | "CARD" | "COD">("UPI");
  const [placing, setPlacing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleApplyCoupon = async (code: string) => {
    setError(null);
    try {
      await updateCartMeta({ coupon_code: code });
      setCouponDraft(code);
      showToast(code ? `Checked coupon ${code}` : "Coupon removed");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not apply coupon.");
    }
  };

  const handlePlaceOrder = async () => {
    if (!token) return;
    if (!selectedAddress) {
      setError("Please add or select a delivery address first.");
      return;
    }
    setError(null);
    setPlacing(true);
    try {
      if (instructions !== cart.cooking_instructions) {
        await updateCartMeta({ cooking_instructions: instructions });
      }
      const order = await apiFetch<CustomerOrder>("/api/customer/orders", {
        method: "POST",
        token,
        body: JSON.stringify({
          address_id: selectedAddress.id,
          payment_method: paymentMethod,
        }),
      });
      await refreshCart();
      showToast(`Order ${order.id} placed!`);
      router.push(`/orders/${order.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not place order.");
    } finally {
      setPlacing(false);
    }
  };

  if (cart.items.length === 0) {
    return (
      <div className="page-container">
        <div className="page-head">
          <h1>Your cart</h1>
        </div>
        <div className="surface-card" style={{ display: "flex", flexDirection: "column", gap: 12, maxWidth: 520 }}>
          <h2 style={{ margin: 0, fontSize: 19 }}>Your cart is empty</h2>
          <p className="muted-copy">
            Explore nearby restaurants or ask Genie to add dishes for you.
          </p>
          <Link href="/restaurants" className="btn-primary" style={{ width: "fit-content" }}>
            Browse restaurants
          </Link>
        </div>
      </div>
    );
  }

  return (
    <div className="page-container">
      <div className="page-head">
        <div>
          <h1>Cart &amp; Checkout</h1>
          <p className="muted-copy" style={{ marginTop: 4, fontSize: 14 }}>
            From <strong>{cart.restaurant_name}</strong> · {cart.restaurant_locality}
          </p>
        </div>
        <button type="button" className="btn-ghost" onClick={() => void clearCart()}>
          Clear cart
        </button>
      </div>

      {error && <div className="error-banner">{error}</div>}
      {cart.coupon_error && <div className="error-banner">{cart.coupon_error}</div>}

      <div className="cart-grid">
        <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
          {/* Items */}
          <section className="surface-card" aria-label="Cart items">
            <h2 style={{ margin: "0 0 12px", fontSize: 17 }}>Order Items ({cart.item_count})</h2>
            <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
              {cart.items.map((item) => (
                <div
                  key={item.menu_item_id}
                  style={{
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "space-between",
                    gap: 12,
                    paddingBottom: 12,
                    borderBottom: "1px dashed var(--border)",
                  }}
                >
                  <div style={{ display: "flex", alignItems: "center", gap: 10, minWidth: 0 }}>
                    <span className={`diet-mark ${item.is_veg ? "veg" : "non-veg"}`} />
                    <div style={{ minWidth: 0 }}>
                      <div style={{ fontWeight: 700, fontSize: 14.5 }}>{item.name}</div>
                      <div className="num muted-copy" style={{ fontSize: 12.5 }}>
                        ₹{item.price} each
                      </div>
                    </div>
                  </div>

                  <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
                    <div className="stepper">
                      <button
                        type="button"
                        aria-label={`Remove one ${item.name}`}
                        onClick={() => void setItemQuantity(item.menu_item_id, item.quantity - 1)}
                      >
                        −
                      </button>
                      <span className="num">{item.quantity}</span>
                      <button
                        type="button"
                        aria-label={`Add one more ${item.name}`}
                        onClick={() => void setItemQuantity(item.menu_item_id, item.quantity + 1)}
                      >
                        +
                      </button>
                    </div>
                    <span className="num" style={{ minWidth: 56, textAlign: "right", fontWeight: 700 }}>
                      ₹{item.line_total}
                    </span>
                  </div>
                </div>
              ))}
            </div>

            <div className="field-group" style={{ marginTop: 14 }}>
              <label htmlFor="cooking-instructions">Cooking instructions (optional)</label>
              <textarea
                id="cooking-instructions"
                className="field-textarea"
                placeholder="e.g., Less spicy, keep chutney separate…"
                value={instructions}
                onChange={(e) => setInstructions(e.target.value)}
                onBlur={() => void updateCartMeta({ cooking_instructions: instructions })}
              />
            </div>

            <label
              style={{
                display: "flex",
                alignItems: "center",
                gap: 10,
                marginTop: 12,
                fontSize: 13.5,
                cursor: "pointer",
              }}
            >
              <input
                type="checkbox"
                checked={cart.opt_out_cutlery}
                onChange={(e) => void updateCartMeta({ opt_out_cutlery: e.target.checked })}
              />
              <span>Opt out of single-use cutlery</span>
            </label>
          </section>

          {/* Delivery Address */}
          <section className="surface-card" aria-label="Delivery address">
            <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 12 }}>
              <h2 style={{ margin: 0, fontSize: 17 }}>Delivery Address</h2>
              <Link href="/profile?tab=addresses" style={{ fontSize: 13, fontWeight: 700, color: "var(--brand)" }}>
                Add new
              </Link>
            </div>
            <div style={{ display: "grid", gap: 10 }}>
              {addresses.map((addr) => (
                <label
                  key={addr.id}
                  style={{
                    display: "flex",
                    alignItems: "flex-start",
                    gap: 10,
                    padding: 12,
                    borderRadius: "var(--radius-sm)",
                    border:
                      selectedAddress?.id === addr.id
                        ? "1.5px solid var(--brand)"
                        : "1px solid var(--border)",
                    background:
                      selectedAddress?.id === addr.id ? "var(--brand-soft)" : "var(--bg)",
                    cursor: "pointer",
                  }}
                >
                  <input
                    type="radio"
                    name="delivery-address"
                    checked={selectedAddress?.id === addr.id}
                    onChange={() => selectAddress(addr.id)}
                  />
                  <div>
                    <div style={{ display: "flex", alignItems: "center", gap: 6, fontWeight: 700, fontSize: 14 }}>
                      <MapPinIcon size={14} /> {addr.label}
                    </div>
                    <div className="muted-copy" style={{ fontSize: 13 }}>
                      {addr.line1}, {addr.area}, {addr.city} – {addr.pincode}
                    </div>
                  </div>
                </label>
              ))}
            </div>
          </section>
        </div>

        {/* Right column: Coupon, Tip, Bill & Payment */}
        <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
          <section className="surface-card" aria-label="Apply coupon">
            <h2 style={{ margin: "0 0 10px", fontSize: 16 }}>Offers &amp; Coupons</h2>
            <div style={{ display: "flex", gap: 8, marginBottom: 10 }}>
              <input
                type="text"
                className="field-input"
                placeholder="Enter code (e.g., TWIGGY50)"
                value={couponDraft}
                onChange={(e) => setCouponDraft(e.target.value.toUpperCase())}
                aria-label="Coupon code"
              />
              <button
                type="button"
                className="btn-secondary"
                onClick={() => void handleApplyCoupon(couponDraft)}
              >
                Apply
              </button>
            </div>
            <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
              {AVAILABLE_COUPONS.map((c) => (
                <button
                  key={c.code}
                  type="button"
                  data-testid={`apply-coupon-${c.code}`}
                  className={`chip${cart.coupon_code === c.code ? " active" : ""}`}
                  style={{ justifyContent: "space-between", width: "100%", borderRadius: 10, padding: "8px 12px" }}
                  onClick={() => void handleApplyCoupon(cart.coupon_code === c.code ? "" : c.code)}
                >
                  <span className="num">{c.code}</span>
                  <span style={{ fontSize: 11.5, opacity: 0.88 }}>{c.desc}</span>
                </button>
              ))}
            </div>
          </section>

          <section className="surface-card" aria-label="Delivery tip">
            <h2 style={{ margin: "0 0 10px", fontSize: 16 }}>Tip your delivery partner</h2>
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
              {TIP_OPTIONS.map((amt) => (
                <button
                  key={amt}
                  type="button"
                  className={`chip num${cart.tip_amount === amt ? " active" : ""}`}
                  onClick={() => void updateCartMeta({ tip_amount: amt })}
                >
                  {amt === 0 ? "No tip" : `₹${amt}`}
                </button>
              ))}
            </div>
          </section>

          <section className="surface-card" aria-label="Bill details" data-testid="bill-summary">
            <h2 style={{ margin: "0 0 10px", fontSize: 16 }}>Bill Details</h2>
            <div className="bill-row">
              <span>Item Total</span>
              <span className="num">₹{cart.bill.item_total}</span>
            </div>
            <div className="bill-row">
              <span>Delivery Fee</span>
              <span className="num">
                {cart.bill.delivery_fee === 0 ? "FREE" : `₹${cart.bill.delivery_fee}`}
              </span>
            </div>
            <div className="bill-row">
              <span>Platform Fee</span>
              <span className="num">₹{cart.bill.platform_fee}</span>
            </div>
            <div className="bill-row">
              <span>GST &amp; Restaurant Charges</span>
              <span className="num">₹{cart.bill.tax_amount}</span>
            </div>
            {cart.bill.discount_amount > 0 && (
              <div className="bill-row discount">
                <span>Coupon Discount ({cart.coupon_code})</span>
                <span className="num">−₹{cart.bill.discount_amount}</span>
              </div>
            )}
            {cart.bill.tip_amount > 0 && (
              <div className="bill-row">
                <span>Delivery Partner Tip</span>
                <span className="num">₹{cart.bill.tip_amount}</span>
              </div>
            )}
            <div className="bill-row total">
              <span>To Pay</span>
              <span className="num" data-testid="bill-grand-total">₹{cart.bill.grand_total}</span>
            </div>

            <div style={{ marginTop: 14 }}>
              <div style={{ fontSize: 13, fontWeight: 700, marginBottom: 8 }}>
                Payment Method (Simulated payment — gateway planned)
              </div>
              <div style={{ display: "flex", gap: 8, marginBottom: 14 }}>
                {(["UPI", "CARD", "COD"] as const).map((m) => (
                  <button
                    key={m}
                    type="button"
                    className={`chip${paymentMethod === m ? " active" : ""}`}
                    onClick={() => setPaymentMethod(m)}
                  >
                    {m}
                  </button>
                ))}
              </div>
              <button
                type="button"
                className="btn-primary"
                data-testid="place-order-btn"
                disabled={placing}
                onClick={() => void handlePlaceOrder()}
                style={{ width: "100%", minHeight: 48 }}
              >
                {placing ? "Placing order…" : `Place Order · ₹${cart.bill.grand_total}`}
              </button>
            </div>
          </section>
        </div>
      </div>
    </div>
  );
}
