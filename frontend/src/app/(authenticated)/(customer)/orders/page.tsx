"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/hooks/use-auth";
import { useCart } from "@/providers/cart-provider";
import type { CustomerOrder } from "@/types/customer";
import { BikeIcon, SupportIcon } from "@/components/customer/icons";

export default function OrdersPage() {
  const { token } = useAuth();
  const router = useRouter();
  const { setItemQuantity, showToast } = useCart();
  const [orders, setOrders] = useState<CustomerOrder[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    if (!token) return;
    apiFetch<CustomerOrder[]>("/api/customer/orders", { token })
      .then(setOrders)
      .finally(() => setLoading(false));
  }, [token]);

  const handleReorder = async (order: CustomerOrder) => {
    for (let i = 0; i < order.items.length; i++) {
      const it = order.items[i];
      await setItemQuantity(it.menu_item_id, it.quantity, i === 0, it.allergen_note);
    }
    showToast("Items added to cart");
    router.push("/cart");
  };

  return (
    <div className="page-container">
      <div className="page-head">
        <div>
          <h1>Your orders</h1>
          <p className="muted-copy" style={{ marginTop: 4, fontSize: 14 }}>
            Track active deliveries live, reorder past favourites, or raise a complaint.
          </p>
        </div>
        <Link href="/support" className="btn-secondary">
          <SupportIcon size={16} />
          Track Support Requests
        </Link>
      </div>

      {loading ? (
        <div className="surface-card">Loading orders…</div>
      ) : orders.length === 0 ? (
        <div className="surface-card" style={{ maxWidth: 520, display: "flex", flexDirection: "column", gap: 12 }}>
          <h2 style={{ margin: 0, fontSize: 19 }}>No orders placed yet</h2>
          <p className="muted-copy">
            Once you place an order, you can track its route live here with WebSocket updates.
          </p>
          <Link href="/restaurants" className="btn-primary" style={{ width: "fit-content" }}>
            Explore restaurants
          </Link>
        </div>
      ) : (
        <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
          {orders.map((order) => {
            const isActive = !["DELIVERED", "CANCELLED"].includes(order.status);
            return (
              <article key={order.id} className="surface-card" style={{ display: "flex", flexDirection: "column", gap: 12 }}>
                <div style={{ display: "flex", flexWrap: "wrap", justifyContent: "space-between", gap: 10 }}>
                  <div>
                    <h2 style={{ margin: "0 0 4px", fontSize: 18 }}>{order.restaurant_name}</h2>
                    <div className="num muted-copy" style={{ fontSize: 12.5 }}>
                      {order.id} · {order.items.length} item(s) · ₹{order.bill.grand_total}
                    </div>
                  </div>
                  <span
                    className="chip num"
                    style={{
                      background: isActive ? "var(--brand-soft)" : "var(--bg-subtle)",
                      color: isActive ? "var(--brand-strong)" : "var(--muted)",
                      borderColor: "transparent",
                    }}
                  >
                    {order.status.replace("_", " ")}
                  </span>
                </div>

                <div className="muted-copy" style={{ fontSize: 13.5 }}>
                  {order.items.map((i) => `${i.quantity}× ${i.name}`).join(", ")}
                </div>
                {order.items.some((i) => i.has_allergen_warning || i.allergen_note) && (
                  <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
                    {order.items
                      .filter((i) => i.has_allergen_warning || i.allergen_note)
                      .map((i) => (
                        <div key={i.menu_item_id} className="order-item-allergen-meta">
                          <strong>{i.name}:</strong>{" "}
                          {i.has_allergen_warning && i.matched_allergens?.length
                            ? `Allergen warning (${i.matched_allergens.join(", ")}). `
                            : ""}
                          {i.allergen_note ? `Allergen details: ${i.allergen_note}` : ""}
                        </div>
                      ))}
                  </div>
                )}

                {order.delivery_partner_name && (
                  <div style={{ display: "inline-flex", alignItems: "center", gap: 6, fontSize: 13, color: "var(--fg)" }}>
                    <BikeIcon size={15} />
                    <span>
                      Delivery partner: <strong>{order.delivery_partner_name}</strong>
                    </span>
                  </div>
                )}

                <div style={{ display: "flex", flexWrap: "wrap", gap: 10, paddingTop: 6 }}>
                  <Link href={`/orders/${order.id}`} className="btn-primary">
                    {isActive ? "Track Live" : "View Tracking"}
                  </Link>
                  <button
                    type="button"
                    className="btn-secondary"
                    onClick={() => void handleReorder(order)}
                  >
                    Reorder
                  </button>
                  <Link
                    href={`/support?orderId=${order.id}&compose=1`}
                    className="btn-ghost"
                  >
                    <SupportIcon size={15} />
                    Report Issue
                  </Link>
                </div>
              </article>
            );
          })}
        </div>
      )}
    </div>
  );
}
