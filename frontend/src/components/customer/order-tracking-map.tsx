"use client";

import { useEffect, useRef, useState } from "react";
import type { TrackingPacket } from "@/types/customer";

interface GoogleMapsGlobal {
  maps: {
    Map: new (el: HTMLElement, opts: Record<string, unknown>) => {
      fitBounds: (bounds: unknown) => void;
    };
    Marker: new (opts: Record<string, unknown>) => {
      setPosition: (pos: { lat: number; lng: number }) => void;
    };
    Polyline: new (opts: Record<string, unknown>) => unknown;
    LatLngBounds: new () => { extend: (pos: { lat: number; lng: number }) => void };
    SymbolPath: { CIRCLE: unknown };
  };
}

declare global {
  interface Window {
    google?: GoogleMapsGlobal;
  }
}

export function OrderTrackingMap({
  packet,
  wsConnected,
  restaurantName,
}: {
  packet: TrackingPacket | null;
  wsConnected: boolean;
  restaurantName: string;
}) {
  const mapHostRef = useRef<HTMLDivElement | null>(null);
  const riderMarkerRef = useRef<{ setPosition: (pos: { lat: number; lng: number }) => void } | null>(null);
  const [mapsReady, setMapsReady] = useState(false);
  const apiKey = process.env.NEXT_PUBLIC_GOOGLE_MAPS_API_KEY;

  useEffect(() => {
    if (!apiKey || !packet || !mapHostRef.current) return;

    const mountMap = () => {
      if (!window.google || !mapHostRef.current) return;
      const g = window.google.maps;
      const map = new g.Map(mapHostRef.current, {
        center: { lat: packet.rider_lat, lng: packet.rider_lng },
        zoom: 14,
        disableDefaultUI: true,
        zoomControl: true,
      });
      const bounds = new g.LatLngBounds();
      packet.route_polyline.forEach((p) => bounds.extend(p));
      map.fitBounds(bounds);

      new g.Polyline({
        path: packet.route_polyline,
        geodesic: true,
        strokeColor: "#0D6B53",
        strokeOpacity: 0.9,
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
          fillColor: "#C8741A",
          fillOpacity: 1,
          strokeColor: "#FFFFFF",
          strokeWeight: 3,
        },
        map,
      });
      setMapsReady(true);
    };

    if (window.google?.maps) {
      if (!mapsReady) mountMap();
      return;
    }

    const existing = document.getElementById("google-maps-sdk");
    if (existing) {
      existing.addEventListener("load", mountMap);
      return;
    }

    const script = document.createElement("script");
    script.id = "google-maps-sdk";
    script.src = `https://maps.googleapis.com/maps/api/js?key=${encodeURIComponent(apiKey)}`;
    script.async = true;
    script.onload = mountMap;
    document.head.appendChild(script);
  }, [apiKey, packet, mapsReady, restaurantName]);

  useEffect(() => {
    if (riderMarkerRef.current && packet) {
      riderMarkerRef.current.setPosition({ lat: packet.rider_lat, lng: packet.rider_lng });
    }
  }, [packet]);

  // Project lat/lng onto clean vector canvas when Google Maps key is unset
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

  return (
    <div className="map-frame" data-testid="order-tracking-map">
      <div className="map-status-pill">
        <span className="live-dot" style={{ background: wsConnected ? (isLivePackage ? "#34d399" : "#f59e0b") : "#f59e0b" }} />
        <span>
          {isLivePackage
            ? apiKey && mapsReady
              ? "Google Maps SDK · Live Package WebSocket"
              : "Live Package Tracking · WebSocket Connected"
            : "Live package tracking unlocks once your order is picked up"}
        </span>
      </div>

      {apiKey ? (
        <div ref={mapHostRef} style={{ width: "100%", height: 360 }} />
      ) : (
        <svg
          viewBox="0 0 700 360"
          role="img"
          aria-label="Live delivery route map"
          style={{ width: "100%", height: 360, display: "block", background: "#eef4ef" }}
        >
          {/* Subtle city street lines */}
          <g stroke="#d5e2d8" strokeWidth="2">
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
                stroke="#0D6B53"
                strokeWidth="5"
                strokeLinecap="round"
                strokeLinejoin="round"
                strokeDasharray="10 6"
              />
              {/* Kitchen Pin */}
              <g transform={`translate(${projected.kitchen.x}, ${projected.kitchen.y})`}>
                <circle r="13" fill="#0D6B53" stroke="#fff" strokeWidth="3" />
                <text y="4" textAnchor="middle" fill="#fff" fontSize="11" fontWeight="700">
                  K
                </text>
              </g>
              {/* Home Pin */}
              <g transform={`translate(${projected.home.x}, ${projected.home.y})`}>
                <circle r="13" fill="#191815" stroke="#fff" strokeWidth="3" />
                <text y="4" textAnchor="middle" fill="#fff" fontSize="11" fontWeight="700">
                  H
                </text>
              </g>
              {/* Live Rider Pin — shown ONLY once order is picked up */}
              {isLivePackage && (
                <g transform={`translate(${projected.rider.x}, ${projected.rider.y})`}>
                  <circle r="20" fill="#C8741A" fillOpacity="0.22" />
                  <circle r="11" fill="#C8741A" stroke="#fff" strokeWidth="3" />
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
