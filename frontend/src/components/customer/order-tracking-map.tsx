"use client";

import { useEffect, useRef, useState } from "react";
import {
  loadGoogleMapsSdk,
  type GoogleMapsLoadState,
} from "@/lib/google-maps";
import type { TrackingConnectionState, TrackingPacket } from "@/types/customer";

export function OrderTrackingMap({
  packet,
  wsConnected,
  restaurantName,
  connectionState,
  lastUpdatedAt,
}: {
  packet: TrackingPacket | null;
  wsConnected: boolean;
  restaurantName: string;
  connectionState?: TrackingConnectionState;
  lastUpdatedAt?: string | null;
}) {
  const mapHostRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<{ fitBounds: (bounds: unknown) => void } | null>(null);
  const riderMarkerRef = useRef<{
    setPosition: (pos: { lat: number; lng: number }) => void;
    setMap: (map: unknown) => void;
  } | null>(null);
  const mountedRef = useRef(false);

  const apiKey = process.env.NEXT_PUBLIC_GOOGLE_MAPS_API_KEY;
  const [sdkState, setSdkState] = useState<GoogleMapsLoadState>(
    apiKey ? "loading" : "unconfigured",
  );

  useEffect(() => {
    return loadGoogleMapsSdk(apiKey, setSdkState);
  }, [apiKey]);

  useEffect(() => {
    if (
      sdkState !== "ready" ||
      !window.google?.maps ||
      !packet ||
      !mapHostRef.current ||
      mountedRef.current
    ) {
      return;
    }

    const g = window.google.maps;
    const map = new g.Map(mapHostRef.current, {
      center: { lat: packet.rider_lat, lng: packet.rider_lng },
      zoom: 14,
      disableDefaultUI: true,
      zoomControl: true,
    });
    mapRef.current = map;

    const bounds = new g.LatLngBounds();
    packet.route_polyline.forEach((p) => bounds.extend(p));
    bounds.extend({ lat: packet.restaurant_lat, lng: packet.restaurant_lng });
    bounds.extend({ lat: packet.customer_lat, lng: packet.customer_lng });
    map.fitBounds(bounds);

    new g.Polyline({
      path: packet.route_polyline,
      geodesic: true,
      strokeColor: "#D13B1F",
      strokeOpacity: 0.92,
      strokeWeight: 4,
      map,
    });
    new g.Marker({
      position: { lat: packet.restaurant_lat, lng: packet.restaurant_lng },
      title: restaurantName,
      label: "K",
      map,
    });
    new g.Marker({
      position: { lat: packet.customer_lat, lng: packet.customer_lng },
      title: "Delivery Address",
      label: "H",
      map,
    });
    riderMarkerRef.current = new g.Marker({
      position: { lat: packet.rider_lat, lng: packet.rider_lng },
      title: packet.delivery_partner_name ?? "Delivery Partner",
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
    mountedRef.current = true;
  }, [sdkState, packet, restaurantName]);

  useEffect(() => {
    if (sdkState === "ready" && riderMarkerRef.current && packet) {
      riderMarkerRef.current.setPosition({ lat: packet.rider_lat, lng: packet.rider_lng });
    }
  }, [sdkState, packet]);

  const useGoogleMap = Boolean(apiKey) && sdkState === "ready" && Boolean(packet);

  // Project lat/lng onto clean vector canvas when Google Maps key is unset or fails auth
  const projectPoints = () => {
    if (!packet || packet.route_polyline.length === 0) return null;
    const pts = [
      ...packet.route_polyline,
      { lat: packet.rider_lat, lng: packet.rider_lng },
    ];
    const minLat = Math.min(...pts.map((p) => p.lat));
    const maxLat = Math.max(...pts.map((p) => p.lat));
    const minLng = Math.min(...pts.map((p) => p.lng));
    const maxLng = Math.max(...pts.map((p) => p.lng));
    const latSpan = Math.max(maxLat - minLat, 0.008);
    const lngSpan = Math.max(maxLng - minLng, 0.008);

    const toXY = (lat: number, lng: number) => ({
      x: 70 + ((lng - minLng) / lngSpan) * 560,
      y: 290 - ((lat - minLat) / latSpan) * 210,
    });

    return {
      poly: packet.route_polyline.map((p) => {
        const xy = toXY(p.lat, p.lng);
        return `${xy.x.toFixed(1)},${xy.y.toFixed(1)}`;
      }).join(" "),
      kitchen: toXY(packet.restaurant_lat, packet.restaurant_lng),
      home: toXY(packet.customer_lat, packet.customer_lng),
      rider: toXY(packet.rider_lat, packet.rider_lng),
    };
  };

  const projected = projectPoints();
  const isLivePackage = Boolean(packet?.package_tracking_live);
  const effState: TrackingConnectionState =
    connectionState ?? (wsConnected ? "live" : "reconnecting");
  const dotColor =
    effState === "live"
      ? isLivePackage
        ? "#ff5a26"
        : "#16a34a"
      : effState === "terminal"
        ? "#16a34a"
        : effState === "stale" || effState === "unauthorized"
          ? "#dc2626"
          : "#f59e0b";
  const pillText = (() => {
    if (effState === "unauthorized") return "Tracking stopped · Authorization error";
    if (effState === "terminal") return "Order complete · Tracking closed";
    if (effState === "stale") return "Connection stale · Reconnecting & polling fallback";
    if (effState === "polling") return "Live socket down · Polling fallback active";
    if (effState === "reconnecting") return "Reconnecting live tracking… (keeping last state)";
    if (isLivePackage) {
      return useGoogleMap
        ? "Google Maps SDK · Live Package WebSocket"
        : sdkState === "error"
          ? "Live Tracking Fallback · Check Google Maps API Key"
          : "Live Package Tracking · WebSocket Connected";
    }
    return "Live package tracking unlocks once your order is picked up";
  })();

  return (
    <div className="map-frame" data-testid="order-tracking-map">
      <div className="map-status-pill" data-testid="map-connection-pill">
        <span className="live-dot" style={{ background: dotColor }} />
        <span>
          {pillText}
          {lastUpdatedAt ? ` · Updated ${new Date(lastUpdatedAt).toLocaleTimeString()}` : ""}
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
          viewBox="0 0 700 360"
          role="img"
          aria-label="Live delivery route map"
          className="map-canvas"
          style={{ background: "#fbf3ec" }}
        >
          {/* Subtle city street lines */}
          <g stroke="#ead9ce" strokeWidth="2">
            <line x1="0" y1="90" x2="700" y2="90" />
            <line x1="0" y1="180" x2="700" y2="180" />
            <line x1="0" y1="270" x2="700" y2="270" />
            <line x1="140" y1="0" x2="140" y2="360" />
            <line x1="300" y1="0" x2="300" y2="360" />
            <line x1="460" y1="0" x2="460" y2="360" />
            <line x1="600" y1="0" x2="600" y2="360" />
          </g>

          {projected && (
            <>
              <polyline
                points={projected.poly}
                fill="none"
                stroke="#D13B1F"
                strokeWidth="5"
                strokeLinecap="round"
                strokeLinejoin="round"
                strokeDasharray="10 6"
              />
              {/* Kitchen Pin */}
              <g transform={`translate(${projected.kitchen.x}, ${projected.kitchen.y})`}>
                <circle r="13" fill="#D13B1F" stroke="#fff" strokeWidth="3" />
                <text y="4" textAnchor="middle" fill="#fff" fontSize="11" fontWeight="700">
                  K
                </text>
              </g>
              {/* Home Pin */}
              <g transform={`translate(${projected.home.x}, ${projected.home.y})`}>
                <circle r="13" fill="#1F1614" stroke="#fff" strokeWidth="3" />
                <text y="4" textAnchor="middle" fill="#fff" fontSize="11" fontWeight="700">
                  H
                </text>
              </g>
              {/* Live Rider Pin — shown ONLY once order is picked up */}
              {isLivePackage && (
                <g transform={`translate(${projected.rider.x}, ${projected.rider.y})`}>
                  <circle r="20" fill="#C46A0E" fillOpacity="0.24" />
                  <circle r="11" fill="#C46A0E" stroke="#fff" strokeWidth="3" />
                </g>
              )}
            </>
          )}
        </svg>
      )}

      {packet && (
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
          <span className="num" data-testid="rider-coords">
            {isLivePackage
              ? `Live Package: ${packet.rider_lat.toFixed(5)}, ${packet.rider_lng.toFixed(5)}`
              : `Package at kitchen: ${packet.rider_lat.toFixed(5)}, ${packet.rider_lng.toFixed(5)} · Live GPS unlocks on pickup`}
          </span>
          <span className="num" style={{ color: "var(--brand)", fontWeight: 700 }}>
            {packet.progress_pct}% complete · ETA {packet.eta_minutes} min
          </span>
        </div>
      )}
    </div>
  );
}
