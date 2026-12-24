"use client";

import { useEffect, useRef, useState } from "react";
import {
  loadGoogleMapsSdk,
  type GoogleMapsLoadState,
} from "@/lib/google-maps";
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
  const mapHostRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<{ fitBounds: (bounds: unknown) => void } | null>(null);
  const partnerMarkerRef = useRef<{
    setPosition: (pos: { lat: number; lng: number }) => void;
    setMap: (map: unknown) => void;
  } | null>(null);
  const overlaysRef = useRef<Array<{ setMap: (map: unknown) => void }>>([]);

  const apiKey = process.env.NEXT_PUBLIC_GOOGLE_MAPS_API_KEY;
  const [sdkState, setSdkState] = useState<GoogleMapsLoadState>(
    apiKey ? "loading" : "unconfigured",
  );

  useEffect(() => {
    return loadGoogleMapsSdk(apiKey, setSdkState);
  }, [apiKey]);

  const ordersSignature = orders
    .map(
      (o) =>
        `${o.order_id}:${o.status}:${o.restaurant_lat},${o.restaurant_lng}:${o.drop_lat},${o.drop_lng}:${o.route_polyline.length}`,
    )
    .join("|");

  useEffect(() => {
    if (sdkState !== "ready" || !window.google?.maps || !mapHostRef.current) return;
    const g = window.google.maps;

    if (!mapRef.current) {
      mapRef.current = new g.Map(mapHostRef.current, {
        center: { lat: partnerLat, lng: partnerLng },
        zoom: 14,
        disableDefaultUI: true,
        zoomControl: true,
      });
    }

    const map = mapRef.current;

    // Clear previous route overlays before redrawing stops
    overlaysRef.current.forEach((item) => item.setMap(null));
    overlaysRef.current = [];

    const bounds = new g.LatLngBounds();
    bounds.extend({ lat: partnerLat, lng: partnerLng });

    orders.forEach((ord, idx) => {
      const picked = ord.status === "PICKED_UP" || ord.status === "ON_THE_WAY";
      const color = idx === 0 ? "#D13B1F" : "#C46A0E";
      const path =
        ord.route_polyline.length > 0
          ? ord.route_polyline
          : [
              { lat: ord.restaurant_lat, lng: ord.restaurant_lng },
              { lat: ord.drop_lat, lng: ord.drop_lng },
            ];
      path.forEach((p) => bounds.extend(p));

      const poly = new g.Polyline({
        path,
        geodesic: true,
        strokeColor: color,
        strokeOpacity: picked ? 0.95 : 0.72,
        strokeWeight: 4,
        map,
      });
      overlaysRef.current.push(poly);

      if (!picked) {
        bounds.extend({ lat: ord.restaurant_lat, lng: ord.restaurant_lng });
        const kitchenMarker = new g.Marker({
          position: { lat: ord.restaurant_lat, lng: ord.restaurant_lng },
          title: `${ord.restaurant_name} (Pickup K${idx + 1})`,
          label: `K${idx + 1}`,
          map,
        });
        overlaysRef.current.push(kitchenMarker);
      }

      bounds.extend({ lat: ord.drop_lat, lng: ord.drop_lng });
      const dropMarker = new g.Marker({
        position: { lat: ord.drop_lat, lng: ord.drop_lng },
        title: `${ord.drop_area} (Drop H${idx + 1})`,
        label: `H${idx + 1}`,
        map,
      });
      overlaysRef.current.push(dropMarker);
    });

    if (orders.length > 0) {
      map.fitBounds(bounds);
    }

    if (!partnerMarkerRef.current) {
      partnerMarkerRef.current = new g.Marker({
        position: { lat: partnerLat, lng: partnerLng },
        title: "Your Live GPS",
        icon: {
          path: g.SymbolPath.CIRCLE,
          scale: 9,
          fillColor: "#C46A0E",
          fillOpacity: 1,
          strokeColor: "#FFFFFF",
          strokeWeight: 3,
        },
        map,
      });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sdkState, ordersSignature]);

  useEffect(() => {
    if (sdkState === "ready" && partnerMarkerRef.current) {
      partnerMarkerRef.current.setPosition({ lat: partnerLat, lng: partnerLng });
    }
  }, [sdkState, partnerLat, partnerLng]);

  const useGoogleMap = Boolean(apiKey) && sdkState === "ready";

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
        <span className="live-dot" style={{ background: wsConnected ? "#ff5a26" : "#f59e0b" }} />
        <span>
          {useGoogleMap
            ? mapSource === "google_maps_sdk"
              ? "Google Maps · Live Road Route"
              : "Google Maps · Estimated Line (Enable Routes API)"
            : sdkState === "error"
              ? "Route Map Fallback · Check Google Maps API Key"
              : "Route Map Ready · Live GPS WebSocket"}
        </span>
      </div>

      {Boolean(apiKey) && sdkState !== "error" && (
        <div
          ref={mapHostRef}
          className="map-canvas"
          style={{ display: useGoogleMap ? "block" : "none" }}
        />
      )}

      {!useGoogleMap && (
        <svg
          viewBox="0 0 700 320"
          role="img"
          aria-label="Delivery partner route map"
          className="map-canvas"
          style={{ background: "#fbf3ec" }}
        >
          <g stroke="#ead9ce" strokeWidth="2">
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
            const color = idx === 0 ? "#D13B1F" : "#C46A0E";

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
                  <circle r="13" fill="#1F1614" stroke="#fff" strokeWidth="3" />
                  <text y="4" textAnchor="middle" fill="#fff" fontSize="10" fontWeight="700">
                    H{idx + 1}
                  </text>
                </g>
              </g>
            );
          })}

          <g transform={`translate(${partnerXY.x}, ${partnerXY.y})`}>
            <circle r="20" fill="#C46A0E" fillOpacity="0.24" />
            <circle r="11" fill="#C46A0E" stroke="#fff" strokeWidth="3" />
          </g>
        </svg>
      )}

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
