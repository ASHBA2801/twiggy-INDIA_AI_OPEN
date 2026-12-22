"use client";

import { useState } from "react";
import { apiFetch } from "@/lib/api";
import type {
  HandlerOrder,
  OperationalActionResult,
  OwnerOrder,
  QrLabelData,
} from "@/types/restaurant-portal";
import { CloseIcon } from "@/components/customer/icons";

type AnyOrder = HandlerOrder | OwnerOrder;

export function PackingQrLabelModal({
  restaurantId,
  token,
  order,
  label,
  stationName,
  onClose,
  onUpdated,
  onLabelChange,
}: {
  restaurantId: string;
  token: string;
  order: AnyOrder;
  label: QrLabelData;
  stationName?: string;
  onClose: () => void;
  onUpdated: (message: string) => void;
  onLabelChange: (next: QrLabelData) => void;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [scanInput, setScanInput] = useState("");

  const restaurantName = stationName?.trim() || "Twiggy Kitchen";
  const customerName =
    "customer_name" in order ? order.customer_name : order.customer_first_name;
  const totalQty = order.items.reduce((sum, item) => sum + item.quantity, 0);
  const parsedDate = order.placed_at ? new Date(order.placed_at) : null;
  const placedLabel =
    parsedDate && !Number.isNaN(parsedDate.getTime())
      ? parsedDate.toLocaleString("en-IN", {
          day: "2-digit",
          month: "short",
          hour: "2-digit",
          minute: "2-digit",
        })
      : order.placed_at || "—";

  const handleMarkReady = async () => {
    setBusy(true);
    setError(null);
    try {
      const res = await apiFetch<OperationalActionResult>(
        `/api/restaurant/${restaurantId}/orders/${order.id}/status`,
        {
          method: "POST",
          token,
          body: JSON.stringify({ status: "ORDER_READY" }),
        },
      );
      onLabelChange({ ...label, label_pasted: true });
      onUpdated(res.message);
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not mark order ready.");
    } finally {
      setBusy(false);
    }
  };

  const handleVerifyPickup = async () => {
    setBusy(true);
    setError(null);
    try {
      const res = await apiFetch<OperationalActionResult>(
        `/api/restaurant/${restaurantId}/orders/${order.id}/verify-pickup-qr`,
        {
          method: "POST",
          token,
          body: JSON.stringify({ scanned_value: scanInput }),
        },
      );
      onUpdated(res.message);
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Verification failed.");
    } finally {
      setBusy(false);
    }
  };

  const isReady = order.status === "ORDER_READY" || order.status === "PACKED";

  return (
    <div
      className="modal-backdrop"
      role="dialog"
      aria-modal="true"
      aria-label={`Packing and pickup label ${label.qr_key}`}
      data-testid="packing-qr-modal"
    >
      <div className="modal-panel" style={{ maxWidth: 520, width: "100%" }}>
        <div className="modal-header no-print">
          <h2 style={{ margin: 0, fontSize: 19 }}>Packing &amp; Pickup Label</h2>
          <button
            type="button"
            className="icon-btn"
            onClick={onClose}
            aria-label="Close packing label modal"
          >
            <CloseIcon size={18} />
          </button>
        </div>

        <div className="modal-body" style={{ display: "flex", flexDirection: "column", gap: 16 }}>
          {error && (
            <div className="error-banner no-print" role="alert">
              {error}
            </div>
          )}

          {/* Printable Thermal-Friendly Dispatch Label (strictly non-financial) */}
          <div className="qr-label-sheet" data-testid="qr-label-sheet">
            <div className="qr-label-header">
              <div>
                <span className="qr-label-brand">TWIGGY</span>
                <div className="qr-label-restaurant" data-testid="qr-label-restaurant">
                  {restaurantName}
                </div>
              </div>
              <div className="qr-label-order-meta">
                <span className="qr-label-order-id num">{order.id}</span>
                <span>{placedLabel}</span>
                <span className="portal-pill small neutral num">
                  {totalQty} {totalQty === 1 ? "item" : "items"}
                </span>
              </div>
            </div>

            {order.has_any_allergen_alert && (
              <div className="qr-label-allergen-banner" role="alert">
                ALLERGEN ALERT: Check item notes before sealing.
              </div>
            )}

            <div className="qr-label-meta-grid">
              <div className="qr-label-meta-item">
                <span className="qr-label-meta-label">Customer</span>
                <span className="qr-label-meta-value">{customerName}</span>
              </div>
              <div className="qr-label-meta-item">
                <span className="qr-label-meta-label">Drop Area</span>
                <span className="qr-label-meta-value">{order.drop_area}</span>
              </div>
              <div className="qr-label-meta-item">
                <span className="qr-label-meta-label">Cutlery</span>
                <span className="qr-label-meta-value">
                  {order.opt_out_cutlery ? "No cutlery" : "Include cutlery"}
                </span>
              </div>
              <div className="qr-label-meta-item">
                <span className="qr-label-meta-label">Delivery Partner</span>
                <span className="qr-label-meta-value">
                  {order.assigned_partner_name ?? "Assigning at pickup"}
                </span>
              </div>
              {order.handled_by_name && (
                <div className="qr-label-meta-item">
                  <span className="qr-label-meta-label">Packed By</span>
                  <span className="qr-label-meta-value">{order.handled_by_name}</span>
                </div>
              )}
            </div>

            <div className="qr-label-items" data-testid="qr-label-items">
              <div className="qr-label-section-title">Ordered Items ({totalQty})</div>
              {order.items.map((item) => (
                <div key={item.menu_item_id} className="qr-label-item-row">
                  <div className="qr-label-item-main">
                    <span className={item.is_veg ? "fssai-mark veg" : "fssai-mark non-veg"} />
                    <span className="num" style={{ fontWeight: 800 }}>
                      {item.quantity}×
                    </span>
                    <span style={{ fontWeight: 600 }}>{item.name}</span>
                  </div>
                  {(item.has_allergen_warning || item.allergen_note) && (
                    <div className="qr-label-item-note">
                      {item.has_allergen_warning && item.matched_allergens.length > 0 && (
                        <span>Flagged: {item.matched_allergens.join(", ")}. </span>
                      )}
                      {item.allergen_note && <span>Note: {item.allergen_note}</span>}
                    </div>
                  )}
                </div>
              ))}
            </div>

            {order.cooking_instructions && (
              <div className="qr-label-kitchen-note">
                <strong>Kitchen note:</strong> {order.cooking_instructions}
              </div>
            )}

            <div className="qr-label-qr-footer">
              <div
                className="qr-svg-box"
                dangerouslySetInnerHTML={{ __html: label.qr_svg }}
              />
              <div className="qr-label-code-block">
                <span className="qr-label-code-heading">Pickup Verification Code</span>
                <div className="qr-key-display num" data-testid="pickup-qr-key">
                  {label.qr_key}
                </div>
                <span className="qr-label-code-help">
                  Scan QR or match 6-char code at handover
                </span>
              </div>
            </div>
          </div>

          <div className="no-print" style={{ display: "flex", flexWrap: "wrap", gap: 10 }}>
            <button
              type="button"
              className="btn-secondary"
              onClick={() => window.print()}
            >
              Print Label
            </button>
            {order.status !== "ORDER_READY" && order.status !== "PICKED_UP" && order.status !== "DELIVERED" && (
              <button
                type="button"
                className="btn-primary"
                data-testid="confirm-label-mark-ready-btn"
                disabled={busy}
                onClick={() => void handleMarkReady()}
                style={{ flex: 1 }}
              >
                {busy ? "Notifying partners…" : "Confirm Label Pasted & Mark Order Ready"}
              </button>
            )}
          </div>

          {isReady && (
            <div className="portal-subpanel no-print">
              <div style={{ fontWeight: 700, fontSize: 13.5, marginBottom: 6 }}>
                Verify Pickup Code
              </div>
              <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                <input
                  type="text"
                  className="field-input num"
                  data-testid="verify-qr-input"
                  maxLength={6}
                  placeholder="Enter 6-char code"
                  value={scanInput}
                  onChange={(e) => setScanInput(e.target.value.toUpperCase())}
                  style={{ flex: "1 1 150px" }}
                />
                <button
                  type="button"
                  className="btn-primary"
                  data-testid="verify-qr-submit-btn"
                  disabled={busy || scanInput.trim().length !== 6}
                  onClick={() => void handleVerifyPickup()}
                >
                  Verify &amp; Hand Over
                </button>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
