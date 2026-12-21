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
      aria-label={`Pickup QR code ${label.qr_key}`}
      data-testid="packing-qr-modal"
    >
      <div className="modal-panel" style={{ maxWidth: 440, width: "100%" }}>
        <div className="modal-header">
          <h2 style={{ margin: 0, fontSize: 19 }}>Pickup QR Code</h2>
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
            <div className="error-banner" role="alert">
              {error}
            </div>
          )}

          {/* Minimal Printable QR Sticker: ONLY the QR and its 6-digit alphanumeric code */}
          <div
            className="qr-label-sheet"
            data-testid="qr-label-sheet"
            style={{ alignItems: "center", textAlign: "center", padding: "24px 16px" }}
          >
            <div
              className="qr-svg-box"
              dangerouslySetInnerHTML={{ __html: label.qr_svg }}
            />
            <div className="qr-key-display num" data-testid="pickup-qr-key">
              {label.qr_key}
            </div>
          </div>

          <div style={{ display: "flex", flexWrap: "wrap", gap: 10 }}>
            <button
              type="button"
              className="btn-secondary"
              onClick={() => window.print()}
            >
              Print QR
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
            <div className="portal-subpanel">
              <div style={{ fontWeight: 700, fontSize: 13.5, marginBottom: 6 }}>
                Verify Pickup Code
              </div>
              <div style={{ display: "flex", gap: 8 }}>
                <input
                  type="text"
                  className="field-input num"
                  data-testid="verify-qr-input"
                  maxLength={6}
                  placeholder="Enter 6-char code"
                  value={scanInput}
                  onChange={(e) => setScanInput(e.target.value.toUpperCase())}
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
