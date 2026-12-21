"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { apiFetch, getDeliveryLocationWebSocketUrl } from "@/lib/api";
import { useAuth } from "@/hooks/use-auth";
import type { DeliveryAssignmentsResponse } from "@/types/delivery";
import { DeliveryRouteMap } from "@/components/delivery/delivery-route-map";

export default function ActiveDeliveryPage() {
  const { token } = useAuth();
  const [data, setData] = useState<DeliveryAssignmentsResponse | null>(null);
  const [wsConnected, setWsConnected] = useState(false);
  const [liveLat, setLiveLat] = useState(12.9716);
  const [liveLng, setLiveLng] = useState(77.6412);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busyOrderId, setBusyOrderId] = useState<string | null>(null);
  const wsRef = useRef<WebSocket | null>(null);
  const stepIndexRef = useRef(0);

  const load = useCallback(async () => {
    if (!token) return;
    try {
      const res = await apiFetch<DeliveryAssignmentsResponse>("/api/delivery/assignments", { token });
      setData(res);
      setLiveLat(res.profile.current_lat);
      setLiveLng(res.profile.current_lng);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load active deliveries.");
    }
  }, [token]);

  useEffect(() => {
    void load();
  }, [load]);

  // WebSocket ONLY for live partner GPS tracking
  useEffect(() => {
    if (!token) return;
    const ws = new WebSocket(getDeliveryLocationWebSocketUrl(token));
    wsRef.current = ws;
    ws.onopen = () => setWsConnected(true);
    ws.onmessage = (evt) => {
      try {
        const msg = JSON.parse(evt.data);
        if (typeof msg.lat === "number" && typeof msg.lng === "number") {
          setLiveLat(msg.lat);
          setLiveLng(msg.lng);
        }
      } catch {
        // ignore malformed packets
      }
    };
    ws.onclose = () => setWsConnected(false);
    return () => {
      ws.close();
      wsRef.current = null;
    };
  }, [token]);

  const sendGps = (lat: number, lng: number) => {
    if (!wsRef.current || wsRef.current.readyState !== WebSocket.OPEN) {
      setError("Location WebSocket is not connected yet.");
      return;
    }
    wsRef.current.send(JSON.stringify({ lat, lng }));
    setNotice(`Sent live GPS (${lat.toFixed(5)}, ${lng.toFixed(5)}) via WebSocket.`);
  };

  const handleStepAlongRoute = () => {
    const first = data?.active_orders[0];
    if (!first) {
      sendGps(liveLat + 0.0009, liveLng + 0.0006);
      return;
    }
    const pts = first.route_polyline;
    if (pts.length > 0) {
      stepIndexRef.current = Math.min(pts.length - 1, stepIndexRef.current + 1);
      const pt = pts[stepIndexRef.current];
      sendGps(pt.lat, pt.lng);
    } else {
      sendGps((liveLat + first.drop_lat) / 2, (liveLng + first.drop_lng) / 2);
    }
  };

  const handleBrowserGps = () => {
    if (!navigator.geolocation) {
      setError("Browser geolocation is not available.");
      return;
    }
    navigator.geolocation.getCurrentPosition(
      (pos) => sendGps(pos.coords.latitude, pos.coords.longitude),
      () => setError("Could not read device GPS location."),
    );
  };

  const handleMarkOnTheWay = async (orderId: string) => {
    if (!token) return;
    setBusyOrderId(orderId);
    setError(null);
    try {
      await apiFetch(`/api/delivery/orders/${orderId}/on-the-way`, {
        method: "POST",
        token,
      });
      setNotice(`Order ${orderId} marked On the Way.`);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not update order.");
    } finally {
      setBusyOrderId(null);
    }
  };

  const handleCompleteDelivery = async (orderId: string) => {
    if (!token) return;
    setBusyOrderId(orderId);
    setError(null);
    try {
      const res = await apiFetch<{ partner_availability_status: string | null }>(
        `/api/delivery/orders/${orderId}/deliver`,
        { method: "POST", token },
      );
      setNotice(
        `Order ${orderId} delivered! Status is now ${res.partner_availability_status ?? "AVAILABLE"}.`,
      );
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not complete delivery.");
    } finally {
      setBusyOrderId(null);
    }
  };

  return (
    <div className="page-container" data-testid="active-delivery-page">
      <div className="page-head">
        <div>
          <h1>Active Delivery &amp; Live GPS</h1>
          <p className="muted-copy" style={{ marginTop: 4, fontSize: 14 }}>
            WebSocket streams your live GPS strictly for package tracking once orders are picked up.
          </p>
        </div>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          <button
            type="button"
            className="btn-primary"
            data-testid="step-gps-ws-btn"
            onClick={handleStepAlongRoute}
          >
            Step Along Route (Send Live GPS)
          </button>
          <button type="button" className="btn-secondary" onClick={handleBrowserGps}>
            Use Device GPS
          </button>
        </div>
      </div>

      {notice && <div className="toast-inline success">{notice}</div>}
      {error && <div className="error-banner" role="alert">{error}</div>}

      <DeliveryRouteMap
        partnerLat={liveLat}
        partnerLng={liveLng}
        orders={data?.active_orders ?? []}
        wsConnected={wsConnected}
      />

      <section style={{ display: "flex", flexDirection: "column", gap: 12 }}>
        <h2 style={{ margin: 0, fontSize: 18 }}>Active Stops ({data?.active_orders.length ?? 0})</h2>
        {!data || data.active_orders.length === 0 ? (
          <div className="surface-card muted-copy">
            No active orders assigned. Switch to Available on your dashboard to receive pickups.
          </div>
        ) : (
          data.active_orders.map((ord) => {
            const isPicked = ord.status === "PICKED_UP" || ord.status === "ON_THE_WAY";
            return (
              <article key={ord.order_id} className="surface-card delivery-stop-card">
                <div className="delivery-stop-header">
                  <div>
                    <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
                      <strong>{ord.order_id}</strong>
                      <span className="chip active">{ord.status.replace("_", " ")}</span>
                      {ord.tip_amount > 0 && (
                        <span className="chip num" style={{ background: "var(--accent-soft)", color: "var(--accent)", borderColor: "transparent" }}>
                          Tip ₹{ord.tip_amount}
                        </span>
                      )}
                    </div>
                    <p style={{ margin: "6px 0 2px", fontWeight: 700 }}>
                      {ord.restaurant_name} → {ord.customer_first_name} ({ord.drop_area})
                    </p>
                    <p className="muted-copy num" style={{ fontSize: 12.5 }}>
                      {ord.distance_km.toFixed(1)} km · ETA {ord.eta_mins} min · Payout ₹{ord.payout_amount}
                    </p>
                  </div>
                  <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                    {ord.status === "PICKED_UP" && (
                      <button
                        type="button"
                        className="btn-secondary"
                        disabled={busyOrderId === ord.order_id}
                        onClick={() => void handleMarkOnTheWay(ord.order_id)}
                      >
                        Mark On the Way
                      </button>
                    )}
                    {isPicked && (
                      <button
                        type="button"
                        className="btn-primary"
                        data-testid={`complete-delivery-btn-${ord.order_id}`}
                        disabled={busyOrderId === ord.order_id}
                        onClick={() => void handleCompleteDelivery(ord.order_id)}
                      >
                        Complete Delivery
                      </button>
                    )}
                  </div>
                </div>
              </article>
            );
          })
        )}
      </section>
    </div>
  );
}
