"use client";

import { useEffect, useRef, useState } from "react";
import {
  loadGoogleMapsSdk,
  type GoogleMapsLoadState,
} from "@/lib/google-maps";
import type {
  DeliveryNavigationResponse,
  DeliveryOrderCard,
  RoutePoint,
} from "@/types/delivery";

export function DeliveryRouteMap({
  partnerLat,
  partnerLng,
  orders,
  wsConnected,
  fullScreen = false,
  navigationRoute = null,
  followGps = false,
  heading = null,
  onUserPan,
}: {
  partnerLat: number;
  partnerLng: number;
  orders: DeliveryOrderCard[];
  wsConnected: boolean;
  fullScreen?: boolean;
  navigationRoute?: DeliveryNavigationResponse | null;
  followGps?: boolean;
  heading?: number | null;
  onUserPan?: () => void;
}) {
  const mapHostRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<{
    fitBounds: (bounds: unknown, padding?: number | Record<string, number>) => void;
    panTo: (pos: { lat: number; lng: number }) => void;
    setCenter: (pos: { lat: number; lng: number }) => void;
    setZoom: (zoom: number) => void;
    addListener: (event: string, handler: () => void) => unknown;
  } | null>(null);
  const partnerMarkerRef = useRef<{
    setPosition: (pos: { lat: number; lng: number }) => void;
    setMap: (map: unknown) => void;
    setIcon: (icon: unknown) => void;
  } | null>(null);
  const overlaysRef = useRef<Array<{ setMap: (map: unknown) => void }>>([]);
  const hasFittedNavRef = useRef<string | null>(null);
  const dragListenerRef = useRef<unknown>(null);
  const onUserPanRef = useRef(onUserPan);

  useEffect(() => {
    onUserPanRef.current = onUserPan;
  }, [onUserPan]);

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

  const navSignature = navigationRoute
    ? `${navigationRoute.order_id}:${navigationRoute.leg}:${navigationRoute.destination_lat},${navigationRoute.destination_lng}:${navigationRoute.route_polyline.length}`
    : "";

  const buildPartnerIcon = (
    g: NonNullable<typeof window.google>["maps"],
    color: string,
    rot: number | null,
  ) => {
    if (rot !== null && Number.isFinite(rot)) {
      return {
        path: g.SymbolPath.FORWARD_CLOSED_ARROW,
        scale: 6.5,
        rotation: rot,
        fillColor: color,
        fillOpacity: 1,
        strokeColor: "#FFFFFF",
        strokeWeight: 2.5,
      };
    }
    return {
      path: g.SymbolPath.CIRCLE,
      scale: fullScreen ? 10 : 9,
      fillColor: color,
      fillOpacity: 1,
      strokeColor: "#FFFFFF",
      strokeWeight: 3,
    };
  };

  useEffect(() => {
    if (sdkState !== "ready" || !window.google?.maps || !mapHostRef.current) return;
    const g = window.google.maps;

    if (!mapRef.current) {
      mapRef.current = new g.Map(mapHostRef.current, {
        center: { lat: partnerLat, lng: partnerLng },
        zoom: fullScreen ? 16 : 14,
        disableDefaultUI: true,
        zoomControl: !fullScreen,
        gestureHandling: "greedy",
      });
      dragListenerRef.current = mapRef.current.addListener("dragstart", () => {
        onUserPanRef.current?.();
      });
    }

    const map = mapRef.current;

    overlaysRef.current.forEach((item) => item.setMap(null));
    overlaysRef.current = [];

    const bounds = new g.LatLngBounds();
    bounds.extend({ lat: partnerLat, lng: partnerLng });

    if (navigationRoute) {
      const isPickup = navigationRoute.leg === "PICKUP";
      const color = isPickup ? "#C46A0E" : "#D13B1F";
      const path =
        navigationRoute.route_polyline.length > 0
          ? navigationRoute.route_polyline
          : [
              { lat: partnerLat, lng: partnerLng },
              { lat: navigationRoute.destination_lat, lng: navigationRoute.destination_lng },
            ];
      path.forEach((p) => bounds.extend(p));

      const poly = new g.Polyline({
        path,
        geodesic: true,
        strokeColor: color,
        strokeOpacity: 0.96,
        strokeWeight: 6,
        map,
      });
      overlaysRef.current.push(poly);

      bounds.extend({
        lat: navigationRoute.destination_lat,
        lng: navigationRoute.destination_lng,
      });
      const destMarker = new g.Marker({
        position: {
          lat: navigationRoute.destination_lat,
          lng: navigationRoute.destination_lng,
        },
        title: navigationRoute.destination_name,
        label: {
          text: isPickup ? "K" : "H",
          color: "#FFFFFF",
          fontWeight: "700",
        },
        map,
      });
      overlaysRef.current.push(destMarker);

      const navFitKey = `${navigationRoute.order_id}:${navigationRoute.leg}`;
      if (hasFittedNavRef.current !== navFitKey) {
        hasFittedNavRef.current = navFitKey;
        map.fitBounds(bounds, { top: 150, bottom: 260, left: 48, right: 64 });
      }
    } else {
      hasFittedNavRef.current = null;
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
    }

    const markerColor = navigationRoute?.leg === "DELIVERY" ? "#D13B1F" : "#C46A0E";
    if (!partnerMarkerRef.current) {
      partnerMarkerRef.current = new g.Marker({
        position: { lat: partnerLat, lng: partnerLng },
        title: "Your Live GPS",
        icon: buildPartnerIcon(g, markerColor, heading),
        map,
      });
    } else {
      partnerMarkerRef.current.setIcon(buildPartnerIcon(g, markerColor, heading));
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sdkState, ordersSignature, navSignature, fullScreen]);

  useEffect(() => {
    if (sdkState !== "ready" || !window.google?.maps) return;
    const g = window.google.maps;
    const markerColor = navigationRoute?.leg === "DELIVERY" ? "#D13B1F" : "#C46A0E";
    if (partnerMarkerRef.current) {
      partnerMarkerRef.current.setPosition({ lat: partnerLat, lng: partnerLng });
      partnerMarkerRef.current.setIcon(buildPartnerIcon(g, markerColor, heading));
    }
    if (followGps && mapRef.current) {
      mapRef.current.panTo({ lat: partnerLat, lng: partnerLng });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sdkState, partnerLat, partnerLng, heading, followGps, navigationRoute?.leg]);

  useEffect(() => {
    return () => {
      if (dragListenerRef.current && window.google?.maps?.event?.removeListener) {
        window.google.maps.event.removeListener(dragListenerRef.current);
      }
    };
  }, []);

  const useGoogleMap = Boolean(apiKey) && sdkState === "ready";

  const allPoints: RoutePoint[] = [{ lat: partnerLat, lng: partnerLng }];
  if (navigationRoute) {
    allPoints.push({
      lat: navigationRoute.destination_lat,
      lng: navigationRoute.destination_lng,
    });
    navigationRoute.route_polyline.forEach((p) => allPoints.push(p));
  } else {
    orders.forEach((o) => {
      if (o.status !== "PICKED_UP" && o.status !== "ON_THE_WAY") {
        allPoints.push({ lat: o.restaurant_lat, lng: o.restaurant_lng });
      }
      allPoints.push({ lat: o.drop_lat, lng: o.drop_lng });
      o.route_polyline.forEach((p) => allPoints.push(p));
    });
  }

  const minLat = Math.min(...allPoints.map((p) => p.lat));
  const maxLat = Math.max(...allPoints.map((p) => p.lat));
  const minLng = Math.min(...allPoints.map((p) => p.lng));
  const maxLng = Math.max(...allPoints.map((p) => p.lng));
  const latSpan = Math.max(maxLat - minLat, 0.012);
  const lngSpan = Math.max(maxLng - minLng, 0.012);

  const svgWidth = 700;
  const svgHeight = fullScreen ? 900 : 320;
  const padX = fullScreen ? 90 : 70;
  const padTop = fullScreen ? 210 : 50;
  const padBottom = fullScreen ? 290 : 50;

  const toXY = (lat: number, lng: number) => ({
    x: padX + ((lng - minLng) / lngSpan) * (svgWidth - padX * 2),
    y: svgHeight - padBottom - ((lat - minLat) / latSpan) * (svgHeight - padTop - padBottom),
  });

  const partnerXY = toXY(partnerLat, partnerLng);
  const mapSource = navigationRoute?.map_source ?? orders[0]?.map_source ?? "haversine_road_estimator";

  return (
    <div
      className={`map-frame${fullScreen ? " map-frame-fullscreen" : ""}`}
      data-testid={fullScreen ? "delivery-fullscreen-map" : "delivery-route-map"}
    >
      {!fullScreen && (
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
      )}

      {Boolean(apiKey) && sdkState !== "error" && (
        <div
          ref={mapHostRef}
          className={`map-canvas${fullScreen ? " map-canvas-fullscreen" : ""}`}
          style={{ display: useGoogleMap ? "block" : "none" }}
        />
      )}

      {!useGoogleMap && (
        <svg
          viewBox={`0 0 ${svgWidth} ${svgHeight}`}
          preserveAspectRatio={fullScreen ? "xMidYMid slice" : "xMidYMid meet"}
          role="img"
          aria-label="Delivery partner route map"
          className={`map-canvas${fullScreen ? " map-canvas-fullscreen" : ""}`}
          style={{ background: "#f9efe7" }}
        >
          {/* Subtle urban road grid */}
          <g stroke="#ead9ce" strokeWidth="2.5">
            {Array.from({ length: Math.ceil(svgHeight / 90) }).map((_, i) => (
              <line key={`h-${i}`} x1="0" y1={(i + 1) * 90} x2={svgWidth} y2={(i + 1) * 90} />
            ))}
            {Array.from({ length: 6 }).map((_, i) => (
              <line key={`v-${i}`} x1={(i + 1) * 110} y1="0" x2={(i + 1) * 110} y2={svgHeight} />
            ))}
          </g>
          {/* Secondary arterial diagonals for navigation feel */}
          {fullScreen && (
            <g stroke="#f0dfd3" strokeWidth="5" strokeLinecap="round">
              <line x1="-20" y1="260" x2="720" y2="180" />
              <line x1="-20" y1="620" x2="720" y2="540" />
              <line x1="180" y1="-20" x2="460" y2="920" />
            </g>
          )}

          {navigationRoute ? (
            (() => {
              const isPickup = navigationRoute.leg === "PICKUP";
              const color = isPickup ? "#C46A0E" : "#D13B1F";
              const poly = (
                navigationRoute.route_polyline.length > 0
                  ? navigationRoute.route_polyline
                  : [
                      { lat: partnerLat, lng: partnerLng },
                      { lat: navigationRoute.destination_lat, lng: navigationRoute.destination_lng },
                    ]
              )
                .map((p) => {
                  const xy = toXY(p.lat, p.lng);
                  return `${xy.x.toFixed(1)},${xy.y.toFixed(1)}`;
                })
                .join(" ");
              const destXY = toXY(
                navigationRoute.destination_lat,
                navigationRoute.destination_lng,
              );
              return (
                <g>
                  <polyline
                    points={poly}
                    fill="none"
                    stroke="#FFFFFF"
                    strokeWidth="12"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                  />
                  <polyline
                    points={poly}
                    fill="none"
                    stroke={color}
                    strokeWidth="7"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                  />
                  <g transform={`translate(${destXY.x}, ${destXY.y})`}>
                    <circle r="22" fill={color} fillOpacity="0.2" />
                    <circle r="15" fill={isPickup ? color : "#1F1614"} stroke="#fff" strokeWidth="3.5" />
                    <text y="5" textAnchor="middle" fill="#fff" fontSize="12" fontWeight="800">
                      {isPickup ? "K" : "H"}
                    </text>
                  </g>
                </g>
              );
            })()
          ) : (
            orders.map((ord, idx) => {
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
            })
          )}

          <g transform={`translate(${partnerXY.x}, ${partnerXY.y})`}>
            <circle
              r={fullScreen ? "28" : "20"}
              fill={navigationRoute?.leg === "DELIVERY" ? "#D13B1F" : "#C46A0E"}
              fillOpacity="0.24"
            />
            {heading !== null && Number.isFinite(heading) ? (
              <g transform={`rotate(${heading})`}>
                <polygon
                  points="0,-16 11,12 0,7 -11,12"
                  fill={navigationRoute?.leg === "DELIVERY" ? "#D13B1F" : "#C46A0E"}
                  stroke="#fff"
                  strokeWidth="2.5"
                  strokeLinejoin="round"
                />
              </g>
            ) : (
              <circle
                r={fullScreen ? "13" : "11"}
                fill={navigationRoute?.leg === "DELIVERY" ? "#D13B1F" : "#C46A0E"}
                stroke="#fff"
                strokeWidth="3.5"
              />
            )}
          </g>
        </svg>
      )}

      {!fullScreen && (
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
      )}
    </div>
  );
}
