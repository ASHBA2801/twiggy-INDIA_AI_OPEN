"use client";

import { Suspense, useCallback, useEffect, useRef, useState } from "react";
import { useSearchParams } from "next/navigation";
import { apiFetch, getDeliveryLocationWebSocketUrl } from "@/lib/api";
import { buildGoogleMapsExternalUrl } from "@/lib/delivery-navigation-voice";
import { useAuth } from "@/hooks/use-auth";
import type { DeliveryAssignmentsResponse, DeliveryOrderCard } from "@/types/delivery";
import { DeliveryRouteMap } from "@/components/delivery/delivery-route-map";
import { DeliveryNavigationOverlay } from "@/components/delivery/delivery-navigation-overlay";
import { ExternalLinkIcon, LocateIcon, NavigationIcon } from "@/components/customer/icons";

function ActiveDeliveryContent() {
  const { token } = useAuth();
  const searchParams = useSearchParams();
  const requestedOrderId = searchParams.get("orderId");
  const autostart = searchParams.get("autostart") === "1";

  const [data, setData] = useState<DeliveryAssignmentsResponse | null>(null);
  const [wsConnected, setWsConnected] = useState(false);
  const [liveLat, setLiveLat] = useState(12.9716);
  const [liveLng, setLiveLng] = useState(77.6412);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busyOrderId, setBusyOrderId] = useState<string | null>(null);
  const [navOrderId, setNavOrderId] = useState<string | null>(null);

  const wsRef = useRef<WebSocket | null>(null);
  const stepIndexRef = useRef(0);
  const autoStartedRef = useRef(false);

  const load = useCallback(async (): Promise<DeliveryOrderCard[]> => {
    if (!token) return [];
    try {
      const res = await apiFetch<DeliveryAssignmentsResponse>("/api/delivery/assignments", { token });
      setData(res);
      setLiveLat(res.profile.current_lat);
      setLiveLng(res.profile.current_lng);
      setError(null);
      return res.active_orders;
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load active deliveries.");
      return [];
    }
  }, [token]);

  useEffect(() => {
    void load();
  }, [load]);

  // Auto-open full-screen in-app navigation when launched from Dashboard or Assignments
  useEffect(() => {
    if (!autostart || autoStartedRef.current || !data || data.active_orders.length === 0) return;
    autoStartedRef.current = true;
    const match =
      (requestedOrderId && data.active_orders.find((o) => o.order_id === requestedOrderId)) ||
      data.active_orders[0];
    if (match) {
      setNavOrderId(match.order_id);
    }
  }, [autostart, requestedOrderId, data]);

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

  const sendGps = useCallback((lat: number, lng: number, heading?: number | null) => {
    setLiveLat(lat);
    setLiveLng(lng);
    if (!wsRef.current || wsRef.current.readyState !== WebSocket.OPEN) {
      return;
    }
    const payload: Record<string, number> = { lat, lng };
    if (heading !== undefined && heading !== null && Number.isFinite(heading)) {
      payload.heading = Math.round(heading * 10) / 10;
    }
    wsRef.current.send(JSON.stringify(payload));
  }, []);

  const handleStepAlongRoute = () => {
    const first = data?.active_orders[0];
    if (!first) {
      sendGps(liveLat + 0.0009, liveLng + 0.0006);
      setNotice(`Sent live GPS (${(liveLat + 0.0009).toFixed(5)}, ${(liveLng + 0.0006).toFixed(5)}) via WebSocket.`);
      return;
    }
    const pts = first.route_polyline;
    if (pts.length > 0) {
      stepIndexRef.current = Math.min(pts.length - 1, stepIndexRef.current + 1);
      const pt = pts[stepIndexRef.current];
      sendGps(pt.lat, pt.lng);
      setNotice(`Sent live GPS (${pt.lat.toFixed(5)}, ${pt.lng.toFixed(5)}) via WebSocket.`);
    } else {
      const nextLat = (liveLat + first.drop_lat) / 2;
      const nextLng = (liveLng + first.drop_lng) / 2;
      sendGps(nextLat, nextLng);
      setNotice(`Sent live GPS (${nextLat.toFixed(5)}, ${nextLng.toFixed(5)}) via WebSocket.`);
    }
  };

  const handleBrowserGps = () => {
    if (!navigator.geolocation) {
      setError("Browser geolocation is not available.");
      return;
    }
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        sendGps(pos.coords.latitude, pos.coords.longitude, pos.coords.heading);
        setNotice(
          `Sent live GPS (${pos.coords.latitude.toFixed(5)}, ${pos.coords.longitude.toFixed(5)}) via WebSocket.`,
        );
      },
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

  const firstActiveOrder = data?.active_orders[0] ?? null;

  return (
    <div className="page-container" data-testid="active-delivery-page">
      <div className="page-head delivery-page-head">
        <div>
          <h1>Active Delivery &amp; Navigation</h1>
          <p className="muted-copy" style={{ marginTop: 4, fontSize: 14 }}>
            Launch full-screen in-app turn-by-turn navigation for pickups and customer dropoffs.
          </p>
        </div>
        <div className="delivery-header-actions">
          {firstActiveOrder && (
            <button
              type="button"
              className="btn-primary"
              data-testid="start-first-journey-btn"
              onClick={() => setNavOrderId(firstActiveOrder.order_id)}
            >
              <NavigationIcon size={16} />
              <span>
                {firstActiveOrder.status === "PICKED_UP" || firstActiveOrder.status === "ON_THE_WAY"
                  ? "Start Delivery Journey"
                  : "Start Pickup Journey"}
              </span>
            </button>
          )}
          <button
            type="button"
            className={firstActiveOrder ? "btn-secondary" : "btn-primary"}
            data-testid="step-gps-ws-btn"
            onClick={handleStepAlongRoute}
          >
            Step Along Route (Send Live GPS)
          </button>
          <button type="button" className="btn-secondary" onClick={handleBrowserGps}>
            <LocateIcon size={16} />
            <span>Use Device GPS</span>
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
            const destLat = isPicked ? ord.drop_lat : ord.restaurant_lat;
            const destLng = isPicked ? ord.drop_lng : ord.restaurant_lng;
            const googleMapsUrl = buildGoogleMapsExternalUrl(liveLat, liveLng, destLat, destLng);

            return (
              <article key={ord.order_id} className="surface-card delivery-stop-card">
                <div className="delivery-stop-header">
                  <div>
                    <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
                      <strong>{ord.order_id}</strong>
                      <span className="chip active">{ord.status.replace("_", " ")}</span>
                      {ord.tip_amount > 0 && (
                        <span
                          className="chip num"
                          style={{
                            background: "var(--accent-soft)",
                            color: "var(--accent)",
                            borderColor: "transparent",
                          }}
                        >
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
                  <div className="delivery-stop-actions">
                    <button
                      type="button"
                      className="btn-primary"
                      data-testid={`start-journey-btn-${ord.order_id}`}
                      onClick={() => setNavOrderId(ord.order_id)}
                    >
                      <NavigationIcon size={16} />
                      <span>{isPicked ? "Start Delivery Journey" : "Start Pickup Journey"}</span>
                    </button>
                    <a
                      href={googleMapsUrl}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="btn-ghost delivery-maps-backup-link"
                    >
                      <ExternalLinkIcon size={15} />
                      <span>Google Maps</span>
                    </a>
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
                        className="btn-secondary"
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

      {navOrderId && token && data && data.active_orders.length > 0 && (
        <DeliveryNavigationOverlay
          token={token}
          activeOrders={data.active_orders}
          initialOrderId={navOrderId}
          liveLat={liveLat}
          liveLng={liveLng}
          wsConnected={wsConnected}
          onSendGps={sendGps}
          onOrdersChanged={load}
          onSelectOrder={(oid) => setNavOrderId(oid)}
          onClose={() => setNavOrderId(null)}
        />
      )}
    </div>
  );
}

export default function ActiveDeliveryPage() {
  return (
    <Suspense
      fallback={
        <div className="page-container">
          <div className="surface-card">Loading active delivery navigation…</div>
        </div>
      }
    >
      <ActiveDeliveryContent />
    </Suspense>
  );
}
