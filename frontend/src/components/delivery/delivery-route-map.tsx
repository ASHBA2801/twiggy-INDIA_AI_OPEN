"use client";

import type { DeliveryOrderCard, RoutePoint } from "@/types/delivery";

export function DeliveryRouteMap({
  partnerLat,
  partnerLng,
  orders,
  wsConnected,
}: {
  partnerLat: number;
  partnerLng: number;
  orders: DeliveryOrderCard[];
  wsConnected: boolean;
}) {
  const allPoints: RoutePoint[] = [{ lat: partnerLat, lng: partnerLng }];
  orders.forEach((o) => {
    if (o.status !== "PICKED_UP" && o.status !== "ON_THE_WAY") {
      allPoints.push({ lat: o.restaurant_lat, lng: o.restaurant_lng });
    }
    allPoints.push({ lat: o.drop_lat, lng: o.drop_lng });
    o.route_polyline.forEach((p) => allPoints.push(p));
  });

  const minLat = Math.min(...allPoints.map((p) => p.lat));
  const maxLat = Math.max(...allPoints.map((p) => p.lat));
  const minLng = Math.min(...allPoints.map((p) => p.lng));
  const maxLng = Math.max(...allPoints.map((p) => p.lng));
  const latSpan = Math.max(maxLat - minLat, 0.012);
  const lngSpan = Math.max(maxLng - minLng, 0.012);

  const toXY = (lat: number, lng: number) => ({
    x: 70 + ((lng - minLng) / lngSpan) * 560,
    y: 270 - ((lat - minLat) / latSpan) * 200,
  });

  const partnerXY = toXY(partnerLat, partnerLng);
  const mapSource = orders[0]?.map_source ?? "haversine_road_estimator";

  return (
    <div className="map-frame" data-testid="delivery-route-map">
      <div className="map-status-pill">
        <span className="live-dot" style={{ background: wsConnected ? "#34d399" : "#f59e0b" }} />
        <span>
          {mapSource === "google_maps_sdk"
            ? "Google Maps SDK · Live GPS WebSocket"
            : "Route Map Ready · Live GPS WebSocket"}
        </span>
      </div>

      <svg
        viewBox="0 0 700 320"
        role="img"
        aria-label="Delivery partner route map"
        style={{ width: "100%", height: 320, display: "block", background: "#eef4ef" }}
      >
        <g stroke="#d5e2d8" strokeWidth="2">
          <line x1="0" y1="80" x2="700" y2="80" />
          <line x1="0" y1="160" x2="700" y2="160" />
          <line x1="0" y1="240" x2="700" y2="240" />
          <line x1="140" y1="0" x2="140" y2="320" />
          <line x1="300" y1="0" x2="300" y2="320" />
          <line x1="460" y1="0" x2="460" y2="320" />
          <line x1="600" y1="0" x2="600" y2="320" />
        </g>

        {orders.map((ord, idx) => {
          const poly = ord.route_polyline
            .map((p) => {
              const xy = toXY(p.lat, p.lng);
              return `${xy.x.toFixed(1)},${xy.y.toFixed(1)}`;
            })
            .join(" ");
          const kXY = toXY(ord.restaurant_lat, ord.restaurant_lng);
          const hXY = toXY(ord.drop_lat, ord.drop_lng);
          const picked = ord.status === "PICKED_UP" || ord.status === "ON_THE_WAY";
          const color = idx === 0 ? "#0D6B53" : "#C8741A";

          return (
            <g key={ord.order_id}>
              {poly && (
                <polyline
                  points={poly}
                  fill="none"
                  stroke={color}
                  strokeWidth="4"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  strokeDasharray={picked ? undefined : "8 6"}
                />
              )}
              {!picked && (
                <g transform={`translate(${kXY.x}, ${kXY.y})`}>
                  <circle r="13" fill={color} stroke="#fff" strokeWidth="3" />
                  <text y="4" textAnchor="middle" fill="#fff" fontSize="10" fontWeight="700">
                    K{idx + 1}
                  </text>
                </g>
              )}
              <g transform={`translate(${hXY.x}, ${hXY.y})`}>
                <circle r="13" fill="#191815" stroke="#fff" strokeWidth="3" />
                <text y="4" textAnchor="middle" fill="#fff" fontSize="10" fontWeight="700">
                  H{idx + 1}
                </text>
              </g>
            </g>
          );
        })}

        <g transform={`translate(${partnerXY.x}, ${partnerXY.y})`}>
          <circle r="20" fill="#C8741A" fillOpacity="0.24" />
          <circle r="11" fill="#C8741A" stroke="#fff" strokeWidth="3" />
        </g>
      </svg>

      <div
        style={{
          display: "flex",
          flexWrap: "wrap",
          justifyContent: "space-between",
          gap: 10,
          padding: "10px 14px",
          background: "var(--card)",
          borderTop: "1px solid var(--border)",
          fontSize: 12.5,
        }}
      >
        <span className="num" data-testid="delivery-partner-coords">
          Your GPS: {partnerLat.toFixed(5)}, {partnerLng.toFixed(5)}
        </span>
        <span style={{ color: "var(--muted)" }}>
          {orders.length} active {orders.length === 1 ? "stop" : "stops"} ·{" "}
          {wsConnected ? "WebSocket Connected" : "Reconnecting GPS…"}
        </span>
      </div>
    </div>
  );
}
