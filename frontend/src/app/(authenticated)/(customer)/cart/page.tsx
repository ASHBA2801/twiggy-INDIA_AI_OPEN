"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/hooks/use-auth";
import { useCart } from "@/providers/cart-provider";
import type { CustomerOrder, RazorpayCreateOrderResponse } from "@/types/customer";
import { MapPinIcon } from "@/components/customer/icons";
import { RazorpayCheckoutModal } from "@/components/customer/razorpay-checkout-modal";

const AVAILABLE_COUPONS = [
  { code: "TWIGGY50", desc: "Flat ₹50 off on orders above ₹199" },
  { code: "HERB20", desc: "20% off up to ₹80 on orders above ₹149" },
  { code: "FREEDEL", desc: "Free delivery on orders above ₹249" },
];

const TIP_OPTIONS = [0, 20, 30, 50];

const DISH_ALLERGEN_QUICK_CHIPS = [
  "No Peanuts",
  "No Dairy / Ghee",
  "No Gluten",
  "No Tree Nuts",
  "No Sesame",
  "No Soy",
  "No Eggs",
];

export default function CartPage() {
  const { token, user } = useAuth();
  const router = useRouter();
  const {
    cart,
    addresses,
    selectedAddress,
    selectAddress,
    setItemQuantity,
    setItemAllergenNote,
    updateCartMeta,
    clearCart,
    refreshCart,
    showToast,
  } = useCart();

  const [couponDraft, setCouponDraft] = useState("");
  const [instructions, setInstructions] = useState(cart.cooking_instructions);
  const [itemAllergenDrafts, setItemAllergenDrafts] = useState<Record<string, string>>({});
  const [expandedAllergenItems, setExpandedAllergenItems] = useState<Record<string, boolean>>({});
  const [savingAllergenItem, setSavingAllergenItem] = useState<string | null>(null);
  const [paymentMethod, setPaymentMethod] = useState<"UPI" | "CARD" | "COD" | "RAZORPAY">("UPI");
  const [razorpaySession, setRazorpaySession] = useState<RazorpayCreateOrderResponse | null>(null);
  const [placing, setPlacing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setItemAllergenDrafts((prev) => {
      const next: Record<string, string> = {};
      for (const item of cart.items) {
        next[item.menu_item_id] =
          prev[item.menu_item_id] !== undefined
            ? prev[item.menu_item_id]
            : item.allergen_note ?? "";
      }
      return next;
    });
  }, [cart.items]);

  const handleSaveDishAllergen = async (menuItemId: string, value: string) => {
    setSavingAllergenItem(menuItemId);
    const res = await setItemAllergenNote(menuItemId, value);
    setSavingAllergenItem(null);
    if (res.error) {
      setError(res.error);
      return;
    }
    showToast(value.trim() ? "Dish allergen details saved" : "Dish allergen details cleared");
  };

  const handleToggleQuickAllergenChip = (menuItemId: string, label: string) => {
    const current = (itemAllergenDrafts[menuItemId] ?? "").trim();
    const parts = current
      ? current
          .split(",")
          .map((p) => p.trim())
          .filter(Boolean)
      : [];
    const exists = parts.some((p) => p.toLowerCase() === label.toLowerCase());
    const nextParts = exists
      ? parts.filter((p) => p.toLowerCase() !== label.toLowerCase())
      : [...parts, label];
    const nextValue = nextParts.join(", ").slice(0, 300);
    setItemAllergenDrafts((prev) => ({ ...prev, [menuItemId]: nextValue }));
  };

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
      const orderNotes: Record<string, string> = {};
      for (const item of cart.items) {
        const val = itemAllergenDrafts[item.menu_item_id] ?? item.allergen_note ?? "";
        orderNotes[item.menu_item_id] = val.trim();
      }
      if (paymentMethod === "RAZORPAY") {
        const rzpOrder = await apiFetch<RazorpayCreateOrderResponse>(
          "/api/payments/razorpay/create-order",
          {
            method: "POST",
            token,
            body: JSON.stringify({
              address_id: selectedAddress.id,
              item_allergen_notes: orderNotes,
            }),
          },
        );
        setRazorpaySession(rzpOrder);
        return;
      }
      const order = await apiFetch<CustomerOrder>("/api/customer/orders", {
        method: "POST",
        token,
        body: JSON.stringify({
          address_id: selectedAddress.id,
          payment_method: paymentMethod,
          item_allergen_notes: orderNotes,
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
            <h2 style={{ margin: "0 0 4px", fontSize: 17 }}>Order Items ({cart.item_count})</h2>
            <p className="muted-copy" style={{ fontSize: 13, marginBottom: 14 }}>
              Ordering for a group? Add allergen details to any individual dish below.
            </p>

            {cart.items.some((i) => i.has_allergen_warning) && (
              <div
                className="allergen-notice-banner"
                data-testid="cart-allergen-warning-banner"
                style={{ marginBottom: 14 }}
              >
                <span>
                  <strong>Allergen warning:</strong> Some dishes in your cart match your personal allergen
                  ingredients. Please review or add per-dish instructions below before placing your order.
                </span>
              </div>
            )}

            <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
              {cart.items.map((item) => {
                const draftNote = itemAllergenDrafts[item.menu_item_id] ?? item.allergen_note ?? "";
                const savedNote = item.allergen_note ?? "";
                const isExpanded = Boolean(expandedAllergenItems[item.menu_item_id]);
                const hasWarning = Boolean(
                  item.has_allergen_warning && item.matched_allergens && item.matched_allergens.length > 0,
                );

                return (
                  <div
                    key={item.menu_item_id}
                    className={`cart-item-block${hasWarning ? " has-warning" : ""}`}
                    data-testid={`cart-item-${item.menu_item_id}`}
                  >
                    <div
                      style={{
                        display: "flex",
                        alignItems: "center",
                        justifyContent: "space-between",
                        gap: 12,
                        flexWrap: "wrap",
                      }}
                    >
                      <div style={{ display: "flex", alignItems: "center", gap: 10, minWidth: 0 }}>
                        {item.image_url && (
                          <img
                            src={item.image_url}
                            alt=""
                            loading="lazy"
                            className="cart-item-thumb"
                          />
                        )}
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
                            disabled={
                              typeof item.available_stock === "number" &&
                              item.quantity >= item.available_stock
                            }
                            style={{
                              opacity:
                                typeof item.available_stock === "number" &&
                                item.quantity >= item.available_stock
                                  ? 0.45
                                  : 1,
                              cursor:
                                typeof item.available_stock === "number" &&
                                item.quantity >= item.available_stock
                                  ? "not-allowed"
                                  : "pointer",
                            }}
                            onClick={async () => {
                              const res = await setItemQuantity(item.menu_item_id, item.quantity + 1);
                              if (res.error) showToast(res.error);
                            }}
                          >
                            +
                          </button>
                        </div>
                        <span className="num" style={{ minWidth: 56, textAlign: "right", fontWeight: 700 }}>
                          ₹{item.line_total}
                        </span>
                      </div>
                    </div>

                    {hasWarning && (
                      <div
                        className="allergen-warning-pill"
                        data-testid={`cart-item-allergen-warning-${item.menu_item_id}`}
                      >
                        Allergen warning: Contains {item.matched_allergens!.join(", ")}
                      </div>
                    )}

                    <div className="cart-item-allergen-row">
                      {savedNote && !isExpanded && (
                        <span
                          className="dish-allergen-saved-pill"
                          data-testid={`cart-item-allergen-note-display-${item.menu_item_id}`}
                        >
                          Allergen details: {savedNote}
                        </span>
                      )}
                      <button
                        type="button"
                        className="btn-link-subtle"
                        data-testid={`toggle-dish-allergen-${item.menu_item_id}`}
                        aria-expanded={isExpanded}
                        onClick={() =>
                          setExpandedAllergenItems((prev) => ({
                            ...prev,
                            [item.menu_item_id]: !prev[item.menu_item_id],
                          }))
                        }
                      >
                        {isExpanded
                          ? "Hide allergen details"
                          : savedNote
                            ? "Edit allergen details"
                            : "+ Add allergen details"}
                      </button>
                    </div>

                    {isExpanded && (
                      <div
                        className="dish-allergen-editor"
                        data-testid={`dish-allergen-editor-${item.menu_item_id}`}
                      >
                        <div className="dish-allergen-chips" role="group" aria-label={`Quick allergen flags for ${item.name}`}>
                          {DISH_ALLERGEN_QUICK_CHIPS.map((label) => {
                            const active = draftNote
                              .toLowerCase()
                              .split(",")
                              .map((p) => p.trim())
                              .includes(label.toLowerCase());
                            return (
                              <button
                                key={label}
                                type="button"
                                className={`chip${active ? " active" : ""}`}
                                style={{ minHeight: 32, padding: "0 10px", fontSize: 12 }}
                                onClick={() => handleToggleQuickAllergenChip(item.menu_item_id, label)}
                              >
                                {label}
                              </button>
                            );
                          })}
                        </div>
                        <input
                          type="text"
                          className="field-input"
                          maxLength={300}
                          data-testid={`dish-allergen-input-${item.menu_item_id}`}
                          aria-label={`Allergen details for ${item.name}`}
                          placeholder="e.g., For Rohan: severe peanut allergy — prepare separately"
                          value={draftNote}
                          onChange={(e) =>
                            setItemAllergenDrafts((prev) => ({
                              ...prev,
                              [item.menu_item_id]: e.target.value,
                            }))
                          }
                          onBlur={() => {
                            if (draftNote.trim() !== savedNote.trim()) {
                              void handleSaveDishAllergen(item.menu_item_id, draftNote);
                            }
                          }}
                        />
                        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                          <button
                            type="button"
                            className="btn-secondary"
                            data-testid={`save-dish-allergen-${item.menu_item_id}`}
                            style={{ minHeight: 36, fontSize: 12.5, padding: "0 14px" }}
                            disabled={savingAllergenItem === item.menu_item_id}
                            onClick={() => void handleSaveDishAllergen(item.menu_item_id, draftNote)}
                          >
                            {savingAllergenItem === item.menu_item_id ? "Saving…" : "Save dish note"}
                          </button>
                          {(draftNote.trim() || savedNote.trim()) && (
                            <button
                              type="button"
                              className="btn-ghost"
                              style={{ minHeight: 36, fontSize: 12.5 }}
                              onClick={() => {
                                setItemAllergenDrafts((prev) => ({
                                  ...prev,
                                  [item.menu_item_id]: "",
                                }));
                                void handleSaveDishAllergen(item.menu_item_id, "");
                              }}
                            >
                              Clear
                            </button>
                          )}
                        </div>
                      </div>
                    )}
                  </div>
                );
              })}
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
            <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
              {AVAILABLE_COUPONS.map((c) => (
                <button
                  key={c.code}
                  type="button"
                  data-testid={`apply-coupon-${c.code}`}
                  className={`coupon-option-card${cart.coupon_code === c.code ? " active" : ""}`}
                  onClick={() => void handleApplyCoupon(cart.coupon_code === c.code ? "" : c.code)}
                >
                  <span className="coupon-code-pill num">{c.code}</span>
                  <span className="coupon-option-desc">{c.desc}</span>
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
              <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 8, marginBottom: 8 }}>
                <div style={{ fontSize: 13, fontWeight: 700 }}>
                  Payment Method
                </div>
                <Link href="/payments" style={{ fontSize: 12, fontWeight: 700, color: "var(--brand)" }}>
                  Razorpay Test Portal →
                </Link>
              </div>
              <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginBottom: 14 }}>
                {(
                  [
                    { id: "UPI", label: "UPI" },
                    { id: "CARD", label: "CARD" },
                    { id: "COD", label: "COD" },
                    { id: "RAZORPAY", label: "Razorpay Test" },
                  ] as const
                ).map((m) => (
                  <button
                    key={m.id}
                    type="button"
                    data-testid={`payment-method-${m.id}`}
                    className={`chip${paymentMethod === m.id ? " active" : ""}`}
                    onClick={() => setPaymentMethod(m.id)}
                  >
                    {m.label}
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
                {placing
                  ? "Starting checkout…"
                  : paymentMethod === "RAZORPAY"
                    ? `Pay via Razorpay Test · ₹${cart.bill.grand_total}`
                    : `Place Order · ₹${cart.bill.grand_total}`}
              </button>
            </div>
          </section>
        </div>
      </div>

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
          }}
        />
      )}
    </div>
  );
}
