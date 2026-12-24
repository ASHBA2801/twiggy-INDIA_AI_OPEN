"use client";

import { Suspense, useCallback, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/hooks/use-auth";
import type {
  OperationalActionResult,
  OwnerOrder,
  OwnerStaffMember,
  QrLabelData,
} from "@/types/restaurant-portal";
import { PackingQrLabelModal } from "@/components/restaurant/packing-qr-label-modal";

function OwnerOrdersContent() {
  const searchParams = useSearchParams();
  const initialHandler = searchParams.get("handler_id") ?? "ALL";

  const { user, token } = useAuth();
  const ownerMem = (user?.restaurantMemberships ?? []).find((m) => m.role === "OWNER");
  const restaurantId = ownerMem?.restaurantId ?? "";

  const [handlerFilter, setHandlerFilter] = useState(initialHandler);
  const [statusFilter, setStatusFilter] = useState("ALL");
  const [orders, setOrders] = useState<OwnerOrder[]>([]);
  const [staff, setStaff] = useState<OwnerStaffMember[]>([]);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [labelModal, setLabelModal] = useState<{
    order: OwnerOrder;
    label: QrLabelData;
  } | null>(null);

  const loadData = useCallback(async () => {
    if (!token || !restaurantId) return;
    try {
      const [ordList, staffList] = await Promise.all([
        apiFetch<OwnerOrder[]>(
          `/api/restaurant/${restaurantId}/owner/orders?handler_id=${encodeURIComponent(handlerFilter)}&status_filter=${encodeURIComponent(statusFilter)}`,
          { token },
        ),
        apiFetch<OwnerStaffMember[]>(
          `/api/restaurant/${restaurantId}/owner/handlers`,
          { token },
        ),
      ]);
      setOrders(ordList);
      setStaff(staffList);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load orders.");
    }
  }, [token, restaurantId, handlerFilter, statusFilter]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const handleStatus = async (orderId: string, status: "PREPARING" | "PACKED" | "ORDER_READY") => {
    if (!token) return;
    setBusyId(orderId);
    setError(null);
    setMessage(null);
    try {
      const res = await apiFetch<OperationalActionResult>(
        `/api/restaurant/${restaurantId}/orders/${orderId}/status`,
        {
          method: "POST",
          token,
          body: JSON.stringify({ status }),
        },
      );
      setMessage(res.message);
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Status update failed.");
    } finally {
      setBusyId(null);
    }
  };

  const openQrLabel = async (order: OwnerOrder) => {
    if (!token) return;
    setBusyId(order.id);
    try {
      const label = await apiFetch<QrLabelData>(
        `/api/restaurant/${restaurantId}/orders/${order.id}/qr-label`,
        { method: "POST", token, body: JSON.stringify({}) },
      );
      setLabelModal({ order, label });
      await loadData();
    } finally {
      setBusyId(null);
    }
  };

  const completeDelivery = async (orderId: string) => {
    if (!token) return;
    setBusyId(orderId);
    try {
      const res = await apiFetch<OperationalActionResult>(
        `/api/restaurant/${restaurantId}/orders/${orderId}/complete-delivery-handoff`,
        { method: "POST", token },
      );
      setMessage(res.message);
      await loadData();
    } finally {
      setBusyId(null);
    }
  };

  return (
    <div className="portal-page">
      <div className="page-head">
        <div>
          <h1>All Orders &amp; Kitchen Handling</h1>
          <p className="muted-copy" style={{ marginTop: 4, fontSize: 14 }}>
            Audit orders processed by every handler alongside full financials — and handle live orders directly when needed.
          </p>
        </div>
        <div className="restaurant-filter-controls">
          <select
            className="field-input"
            aria-label="Filter by handler"
            value={handlerFilter}
            onChange={(e) => setHandlerFilter(e.target.value)}
            style={{ flex: "1 1 180px", minWidth: 160 }}
          >
            <option value="ALL">All Staff &amp; Owner</option>
            <option value="UNASSIGNED">Unassigned Incoming</option>
            {staff.map((m) => (
              <option key={m.user_id} value={m.user_id}>
                {m.full_name} ({m.role})
              </option>
            ))}
          </select>
          <select
            className="field-input"
            aria-label="Filter by status"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            style={{ flex: "1 1 160px", minWidth: 150 }}
          >
            <option value="ALL">All Statuses</option>
            <option value="ACTIVE">Active Only</option>
            <option value="CONFIRMED">Incoming</option>
            <option value="PREPARING">Preparing</option>
            <option value="PACKED">Packed</option>
            <option value="ORDER_READY">Order Ready</option>
            <option value="PICKED_UP">Picked Up</option>
            <option value="DELIVERED">Delivered</option>
          </select>
        </div>
      </div>

      {message && <div className="portal-success-banner">{message}</div>}
      {error && <div className="error-banner">{error}</div>}

      <div className="surface-card">
        <div className="portal-table-wrap">
          <table className="portal-table restaurant-responsive-table">
            <thead>
              <tr>
                <th>Order</th>
                <th>Handler</th>
                <th>Status &amp; QR</th>
                <th style={{ textAlign: "right" }}>Turnover</th>
                <th style={{ textAlign: "right" }}>Profit (Margin)</th>
                <th>Settlement</th>
                <th style={{ textAlign: "right" }}>Actions</th>
              </tr>
            </thead>
            <tbody>
              {orders.map((order) => (
                <tr key={order.id}>
                  <td data-label="Order">
                    <div>
                      <div className="num" style={{ fontWeight: 700 }}>{order.id}</div>
                      <div className="muted-copy" style={{ fontSize: 12 }}>
                        {order.customer_name} · {order.items.length} item(s)
                      </div>
                    </div>
                  </td>
                  <td data-label="Handler">
                    <div>
                      <strong>{order.handled_by_name ?? "Unassigned"}</strong>
                      {order.handled_by_role && (
                        <div className="muted-copy" style={{ fontSize: 11.5 }}>
                          {order.handled_by_role}
                        </div>
                      )}
                    </div>
                  </td>
                  <td data-label="Status & QR">
                    <div style={{ display: "flex", flexDirection: "column", gap: 4, alignItems: "flex-start" }}>
                      <span className={`portal-pill small status-${order.status.toLowerCase()}`}>
                        {order.status.replace("_", " ")}
                      </span>
                      {order.qr_key ? (
                        <span className="num" style={{ fontSize: 11.5, color: "var(--brand)", fontWeight: 700 }}>
                          QR: {order.qr_key}
                        </span>
                      ) : order.qr_deleted ? (
                        <span className="muted-copy" style={{ fontSize: 11 }}>QR deleted</span>
                      ) : null}
                    </div>
                  </td>
                  <td data-label="Turnover" className="num" style={{ textAlign: "right", fontWeight: 700 }}>
                    ₹{order.gross_amount}
                  </td>
                  <td data-label="Profit (Margin)" className="num" style={{ textAlign: "right" }}>
                    <span style={{ color: "var(--brand-strong)", fontWeight: 700 }}>
                      ₹{order.profit_amount}
                    </span>{" "}
                    <span className="muted-copy" style={{ fontSize: 12 }}>
                      ({order.profit_margin_pct}%)
                    </span>
                  </td>
                  <td data-label="Settlement">
                    <span
                      className={`portal-pill small ${
                        order.settlement_status === "CREDITED"
                          ? "emerald"
                          : order.settlement_status === "CACHED"
                            ? "amber"
                            : "neutral"
                      }`}
                    >
                      {order.settlement_status}
                    </span>
                  </td>
                  <td data-label="Actions" data-actions="true" style={{ textAlign: "right" }}>
                    <div className="restaurant-row-actions">
                      {order.status === "CONFIRMED" && (
                        <button
                          type="button"
                          className="btn-primary restaurant-row-action-btn"
                          disabled={busyId === order.id}
                          onClick={() => void handleStatus(order.id, "PREPARING")}
                        >
                          Cook
                        </button>
                      )}
                      {(order.status === "PREPARING" || order.status === "PACKED" || order.status === "ORDER_READY") && (
                        <button
                          type="button"
                          className="btn-secondary restaurant-row-action-btn"
                          disabled={busyId === order.id}
                          onClick={() => void openQrLabel(order)}
                        >
                          QR Label
                        </button>
                      )}
                      {order.status === "PICKED_UP" && (
                        <button
                          type="button"
                          className="btn-primary restaurant-row-action-btn"
                          disabled={busyId === order.id}
                          onClick={() => void completeDelivery(order.id)}
                        >
                          Deliver
                        </button>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {labelModal && token && (
        <PackingQrLabelModal
          restaurantId={restaurantId}
          token={token}
          order={labelModal.order}
          label={labelModal.label}
          stationName={ownerMem?.restaurantName ?? "Twiggy Kitchen"}
          onClose={() => setLabelModal(null)}
          onLabelChange={(next) =>
            setLabelModal((prev) => (prev ? { ...prev, label: next } : null))
          }
          onUpdated={(msg) => {
            setMessage(msg);
            void loadData();
          }}
        />
      )}
    </div>
  );
}

export default function OwnerOrdersPage() {
  return (
    <Suspense fallback={<div className="portal-page"><div className="surface-card">Loading orders…</div></div>}>
      <OwnerOrdersContent />
    </Suspense>
  );
}
