"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { apiFetch } from "@/lib/api";
import {
  buildGoogleMapsExternalUrl,
  buildStepVoiceAnnouncement,
  computeBearingDegrees,
  formatDistanceMeters,
  haversineMeters,
  isBrowserTtsSupported,
  speakNavigationCue,
  stopNavigationSpeech,
  type NavigationVoiceEvent,
  type NavigationVoiceEventType,
} from "@/lib/delivery-navigation-voice";
import type {
  DeliveryNavigationResponse,
  DeliveryOrderCard,
  NavigationLeg,
} from "@/types/delivery";
import {
  ArrowUpRightIcon,
  ChevronDownIcon,
  CloseIcon,
  ExternalLinkIcon,
  ListIcon,
  LocateIcon,
  MapPinIcon,
  NavigationIcon,
  QrCodeIcon,
  VolumeIcon,
} from "@/components/customer/icons";
import { DeliveryRouteMap } from "@/components/delivery/delivery-route-map";
import { PickupQrScanner } from "@/components/delivery/pickup-qr-scanner";

function ManeuverGlyph({ maneuver }: { maneuver: string }) {
  const m = maneuver.toUpperCase();
  if (m === "ARRIVE") return <MapPinIcon size={24} />;
  if (m.includes("LEFT")) {
    return (
      <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.3" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <path d="M18 20V9a3 3 0 0 0-3-3H5" />
        <path d="m9 2-4 4 4 4" />
      </svg>
    );
  }
  if (m.includes("RIGHT")) {
    return (
      <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.3" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <path d="M6 20V9a3 3 0 0 1 3-3h10" />
        <path d="m15 2 4 4-4 4" />
      </svg>
    );
  }
  if (m.includes("UTURN")) {
    return (
      <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.3" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <path d="M17 20V8a5 5 0 0 0-10 0v9" />
        <path d="m3 13 4 4 4-4" />
      </svg>
    );
  }
  return <ArrowUpRightIcon size={24} />;
}

function minDistanceToPolylineMeters(
  lat: number,
  lng: number,
  polyline: Array<{ lat: number; lng: number }>,
): number {
  if (polyline.length === 0) return 0;
  let min = Infinity;
  for (const pt of polyline) {
    const d = haversineMeters(lat, lng, pt.lat, pt.lng);
    if (d < min) min = d;
  }
  return min;
}

export function DeliveryNavigationOverlay({
  token,
  activeOrders,
  initialOrderId,
  liveLat,
  liveLng,
  wsConnected,
  onSendGps,
  onOrdersChanged,
  onSelectOrder,
  onClose,
  onVoiceEvent,
}: {
  token: string;
  activeOrders: DeliveryOrderCard[];
  initialOrderId: string;
  liveLat: number;
  liveLng: number;
  wsConnected: boolean;
  onSendGps: (lat: number, lng: number, heading?: number | null) => void;
  onOrdersChanged: () => Promise<DeliveryOrderCard[]>;
  onSelectOrder: (orderId: string) => void;
  onClose: () => void;
  onVoiceEvent?: (event: NavigationVoiceEvent) => void;
}) {
  const [selectedOrderId, setSelectedOrderId] = useState(initialOrderId);
  const [navData, setNavData] = useState<DeliveryNavigationResponse | null>(null);
  const [loadingRoute, setLoadingRoute] = useState(true);
  const [routeError, setRouteError] = useState<string | null>(null);
  const [stepIdx, setStepIdx] = useState(0);
  const [followGps, setFollowGps] = useState(true);
  const [heading, setHeading] = useState<number | null>(null);
  const [ttsEnabled, setTtsEnabled] = useState(false);
  const [showStepsDrawer, setShowStepsDrawer] = useState(false);
  const [sheetExpanded, setSheetExpanded] = useState(true);
  const [scannerOpen, setScannerOpen] = useState(false);
  const [qrCode, setQrCode] = useState("");
  const [busyAction, setBusyAction] = useState(false);
  const [banner, setBanner] = useState<{ kind: "success" | "info" | "error"; text: string } | null>(null);

  const simIndexRef = useRef(0);
  const lastGeoSentRef = useRef<{ lat: number; lng: number; at: number } | null>(null);
  const lastRerouteAtRef = useRef(0);
  const announcedStepKeyRef = useRef<string>("");
  const announcedJourneyKeyRef = useRef<string>("");
  const ttsSupported = useMemo(() => isBrowserTtsSupported(), []);

  const currentOrder = useMemo(
    () => activeOrders.find((o) => o.order_id === selectedOrderId) ?? activeOrders[0] ?? null,
    [activeOrders, selectedOrderId],
  );

  const emitVoice = useCallback(
    (type: NavigationVoiceEventType, text: string, leg: NavigationLeg, orderId: string) => {
      onVoiceEvent?.({
        type,
        orderId,
        leg,
        text,
        timestamp: new Date().toISOString(),
      });
      speakNavigationCue(text, ttsEnabled);
    },
    [onVoiceEvent, ttsEnabled],
  );

  const fetchRoute = useCallback(
    async (orderId: string, originLat?: number, originLng?: number, silent = false) => {
      if (!silent) setLoadingRoute(true);
      setRouteError(null);
      try {
        const qs =
          originLat !== undefined && originLng !== undefined
            ? `?origin_lat=${encodeURIComponent(originLat.toFixed(6))}&origin_lng=${encodeURIComponent(originLng.toFixed(6))}`
            : "";
        const res = await apiFetch<DeliveryNavigationResponse>(
          `/api/delivery/orders/${orderId}/navigation${qs}`,
          { token },
        );
        setNavData(res);
        setStepIdx(0);
        simIndexRef.current = 0;

        const journeyKey = `${res.order_id}:${res.leg}`;
        if (announcedJourneyKeyRef.current !== journeyKey) {
          announcedJourneyKeyRef.current = journeyKey;
          const label =
            res.leg === "PICKUP"
              ? `Pickup journey started to ${res.destination_name}. ${res.eta_mins} minutes away.`
              : `Delivery journey started to ${res.destination_address}. ${res.eta_mins} minutes away.`;
          emitVoice("journey_started", label, res.leg, res.order_id);
        } else if (silent) {
          emitVoice("rerouted", `Route updated. ${res.eta_mins} minutes remaining.`, res.leg, res.order_id);
        }
      } catch (err) {
        setRouteError(err instanceof Error ? err.message : "Could not load navigation route.");
      } finally {
        if (!silent) setLoadingRoute(false);
      }
    },
    [token, emitVoice],
  );

  useEffect(() => {
    setSelectedOrderId(initialOrderId);
  }, [initialOrderId]);

  useEffect(() => {
    if (!currentOrder) return;
    void fetchRoute(currentOrder.order_id, liveLat, liveLng);
    // Re-fetch when switching order or order pickup status transitions leg
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [currentOrder?.order_id, currentOrder?.status]);

  // Body scroll lock & Escape handler
  useEffect(() => {
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !scannerOpen) {
        onClose();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => {
      document.body.style.overflow = prevOverflow;
      window.removeEventListener("keydown", onKeyDown);
      stopNavigationSpeech();
    };
  }, [onClose, scannerOpen]);

  // Device geolocation watcher (throttled to ~3s or >10m movement)
  useEffect(() => {
    if (typeof navigator === "undefined" || !navigator.geolocation) return;
    const watchId = navigator.geolocation.watchPosition(
      (pos) => {
        const { latitude, longitude, heading: geoHeading } = pos.coords;
        const now = Date.now();
        const prev = lastGeoSentRef.current;
        if (prev) {
          const moved = haversineMeters(prev.lat, prev.lng, latitude, longitude);
          if (moved < 10 && now - prev.at < 3000) return;
          if (moved >= 4) {
            const nextBearing =
              geoHeading !== null && Number.isFinite(geoHeading)
                ? geoHeading
                : computeBearingDegrees(prev.lat, prev.lng, latitude, longitude);
            setHeading(nextBearing);
          }
        }
        lastGeoSentRef.current = { lat: latitude, lng: longitude, at: now };
        onSendGps(latitude, longitude, geoHeading ?? null);
      },
      () => {
        // Silent fallback: partner can still simulate step or use manual GPS
      },
      { enableHighAccuracy: true, maximumAge: 2500, timeout: 10000 },
    );
    return () => navigator.geolocation.clearWatch(watchId);
  }, [onSendGps]);

  // Auto-advance step within 45m & auto-reroute if off-route (>150m)
  useEffect(() => {
    if (!navData || navData.steps.length === 0) return;
    const currentStep = navData.steps[stepIdx];
    if (currentStep && stepIdx < navData.steps.length - 1) {
      const distToStepEnd = haversineMeters(
        liveLat,
        liveLng,
        currentStep.end_lat,
        currentStep.end_lng,
      );
      if (distToStepEnd <= 45) {
        const nextIdx = stepIdx + 1;
        setStepIdx(nextIdx);
        const nextStep = navData.steps[nextIdx];
        const stepKey = `${navData.order_id}:${navData.leg}:${nextIdx}`;
        if (nextStep && announcedStepKeyRef.current !== stepKey) {
          announcedStepKeyRef.current = stepKey;
          const cue = buildStepVoiceAnnouncement(nextStep, navData.leg);
          emitVoice(
            nextStep.maneuver === "ARRIVE" ? "approaching_destination" : "step_changed",
            cue,
            navData.leg,
            navData.order_id,
          );
        }
      }
    }

    const now = Date.now();
    if (
      navData.route_polyline.length >= 2 &&
      now - lastRerouteAtRef.current > 20000
    ) {
      const offRouteMeters = minDistanceToPolylineMeters(
        liveLat,
        liveLng,
        navData.route_polyline,
      );
      if (offRouteMeters > 150) {
        lastRerouteAtRef.current = now;
        void fetchRoute(navData.order_id, liveLat, liveLng, true);
      }
    }
  }, [liveLat, liveLng, navData, stepIdx, emitVoice, fetchRoute]);

  const handleToggleTts = () => {
    const next = !ttsEnabled;
    setTtsEnabled(next);
    if (!next) {
      stopNavigationSpeech();
      return;
    }
    const activeStep = navData?.steps[stepIdx];
    if (navData && activeStep) {
      speakNavigationCue(buildStepVoiceAnnouncement(activeStep, navData.leg), true);
    } else if (navData) {
      speakNavigationCue(`Voice guidance enabled for ${navData.destination_name}.`, true);
    }
  };

  const handleSimulateStep = () => {
    if (!navData || navData.route_polyline.length === 0) {
      onSendGps(liveLat + 0.0008, liveLng + 0.0005, heading);
      return;
    }
    const pts = navData.route_polyline;
    const prevPt = pts[Math.min(simIndexRef.current, pts.length - 1)] ?? {
      lat: liveLat,
      lng: liveLng,
    };
    simIndexRef.current = Math.min(pts.length - 1, simIndexRef.current + 1);
    const nextPt = pts[simIndexRef.current];
    const nextBearing = computeBearingDegrees(prevPt.lat, prevPt.lng, nextPt.lat, nextPt.lng);
    setHeading(nextBearing);
    setFollowGps(true);
    onSendGps(nextPt.lat, nextPt.lng, nextBearing);

    // Advance displayed turn cue smoothly during simulation
    const progressRatio = pts.length > 1 ? simIndexRef.current / (pts.length - 1) : 1;
    const targetStep = Math.min(
      navData.steps.length - 1,
      Math.floor(progressRatio * navData.steps.length),
    );
    if (targetStep > stepIdx) {
      setStepIdx(targetStep);
      const st = navData.steps[targetStep];
      if (st) {
        emitVoice(
          st.maneuver === "ARRIVE" ? "approaching_destination" : "step_changed",
          buildStepVoiceAnnouncement(st, navData.leg),
          navData.leg,
          navData.order_id,
        );
      }
    }
  };

  const handleConfirmPickup = async (overrideCode?: string) => {
    if (!currentOrder) return;
    const code = (overrideCode ?? qrCode).trim().toUpperCase();
    setBusyAction(true);
    setBanner(null);
    try {
      await apiFetch(`/api/delivery/orders/${currentOrder.order_id}/pickup`, {
        method: "POST",
        token,
        body: JSON.stringify({ qr_key: code }),
      });
      setQrCode("");
      emitVoice(
        "pickup_confirmed",
        `Pickup confirmed for order ${currentOrder.order_id}. Starting delivery journey.`,
        "DELIVERY",
        currentOrder.order_id,
      );
      setBanner({
        kind: "success",
        text: "Pickup confirmed! Routing you to customer dropoff.",
      });
      await onOrdersChanged();
      await fetchRoute(currentOrder.order_id, liveLat, liveLng);
    } catch (err) {
      setBanner({
        kind: "error",
        text: err instanceof Error ? err.message : "Could not confirm pickup.",
      });
    } finally {
      setBusyAction(false);
    }
  };

  const handleMarkOnTheWay = async () => {
    if (!currentOrder) return;
    setBusyAction(true);
    setBanner(null);
    try {
      await apiFetch(`/api/delivery/orders/${currentOrder.order_id}/on-the-way`, {
        method: "POST",
        token,
      });
      setBanner({ kind: "info", text: `Order ${currentOrder.order_id} marked On the Way.` });
      await onOrdersChanged();
    } catch (err) {
      setBanner({
        kind: "error",
        text: err instanceof Error ? err.message : "Could not update order status.",
      });
    } finally {
      setBusyAction(false);
    }
  };

  const handleCompleteDelivery = async () => {
    if (!currentOrder) return;
    setBusyAction(true);
    setBanner(null);
    try {
      await apiFetch(`/api/delivery/orders/${currentOrder.order_id}/deliver`, {
        method: "POST",
        token,
      });
      emitVoice(
        "delivery_completed",
        `Order ${currentOrder.order_id} delivered. Great job!`,
        "DELIVERY",
        currentOrder.order_id,
      );
      const remaining = await onOrdersChanged();
      if (remaining.length > 0) {
        const nextOrder = remaining[0];
        setSelectedOrderId(nextOrder.order_id);
        onSelectOrder(nextOrder.order_id);
        setBanner({
          kind: "success",
          text: `Delivered ${currentOrder.order_id}! Switched to next stop ${nextOrder.order_id}.`,
        });
      } else {
        onClose();
      }
    } catch (err) {
      setBanner({
        kind: "error",
        text: err instanceof Error ? err.message : "Could not complete delivery.",
      });
    } finally {
      setBusyAction(false);
    }
  };

  const currentStep = navData?.steps[stepIdx] ?? null;
  const nextStep = navData?.steps[stepIdx + 1] ?? null;
  const isPickupLeg = (navData?.leg ?? "PICKUP") === "PICKUP";
  const canPickupNow =
    currentOrder?.status === "PACKED" || currentOrder?.status === "ORDER_READY";
  const externalMapsUrl = navData
    ? buildGoogleMapsExternalUrl(
        liveLat,
        liveLng,
        navData.destination_lat,
        navData.destination_lng,
      )
    : null;

  return (
    <div
      className="delivery-nav-overlay"
      role="dialog"
      aria-modal="true"
      aria-label="In-app delivery navigation"
      data-testid="delivery-navigation-overlay"
    >
      {/* Full-bleed Map Layer */}
      <div className="delivery-nav-map-layer">
        <DeliveryRouteMap
          fullScreen
          navigationRoute={navData}
          partnerLat={liveLat}
          partnerLng={liveLng}
          heading={heading}
          followGps={followGps}
          onUserPan={() => setFollowGps(false)}
          orders={currentOrder ? [currentOrder] : activeOrders}
          wsConnected={wsConnected}
        />
      </div>

      {/* Top Floating Turn-by-Turn Maneuver HUD */}
      <header className={`delivery-nav-hud${isPickupLeg ? " pickup" : " delivery"}`}>
        <div className="delivery-nav-hud-top">
          <div className="delivery-nav-leg-row">
            <span className={`delivery-nav-leg-pill${isPickupLeg ? " pickup" : " delivery"}`}>
              <span
                className="live-dot"
                style={{ background: wsConnected ? "#FF6B3D" : "#F59E0B" }}
              />
              {isPickupLeg ? "PICKUP JOURNEY" : "DELIVERY JOURNEY"}
            </span>
            {navData?.map_source === "google_maps_sdk" ? (
              <span className="delivery-nav-source-pill">Live Road Route</span>
            ) : (
              <span className="delivery-nav-source-pill">In-App Route</span>
            )}
          </div>
          <div className="delivery-nav-hud-actions">
            {ttsSupported && (
              <button
                type="button"
                className={`delivery-nav-icon-btn${ttsEnabled ? " active" : ""}`}
                onClick={handleToggleTts}
                aria-label={ttsEnabled ? "Mute voice guidance" : "Enable voice guidance"}
                title={ttsEnabled ? "Voice guidance ON" : "Voice guidance OFF (TTS)"}
                data-testid="nav-tts-toggle"
              >
                <VolumeIcon size={19} muted={!ttsEnabled} />
              </button>
            )}
            <button
              type="button"
              className="delivery-nav-icon-btn"
              onClick={onClose}
              aria-label="Exit full-screen navigation"
              data-testid="nav-exit-btn"
            >
              <CloseIcon size={20} />
            </button>
          </div>
        </div>

        <div className="delivery-nav-maneuver-row">
          <div className={`delivery-nav-maneuver-badge${isPickupLeg ? " pickup" : " delivery"}`}>
            <ManeuverGlyph maneuver={currentStep?.maneuver ?? "DEPART"} />
          </div>
          <div className="delivery-nav-maneuver-copy">
            {loadingRoute ? (
              <div className="delivery-nav-instruction">Calculating route…</div>
            ) : routeError ? (
              <div className="delivery-nav-instruction">{routeError}</div>
            ) : (
              <>
                <div className="delivery-nav-step-dist num">
                  {currentStep?.maneuver === "ARRIVE"
                    ? "Arriving"
                    : formatDistanceMeters(currentStep?.distance_meters ?? 0)}
                </div>
                <div className="delivery-nav-instruction" data-testid="nav-current-instruction">
                  {currentStep?.instruction ?? `Navigate to ${navData?.destination_name ?? "stop"}`}
                </div>
                {nextStep && (
                  <div className="delivery-nav-then">
                    Then: {nextStep.instruction}
                  </div>
                )}
              </>
            )}
          </div>
        </div>
      </header>

      {/* Right-Edge Floating Map Controls */}
      <div className="delivery-nav-fab-stack">
        <button
          type="button"
          className={`delivery-nav-fab${!followGps ? " highlight" : ""}`}
          onClick={() => setFollowGps(true)}
          aria-label="Recenter on live GPS"
          title="Recenter on GPS"
          data-testid="nav-recenter-btn"
        >
          <LocateIcon size={20} />
        </button>
        <button
          type="button"
          className="delivery-nav-fab"
          onClick={handleSimulateStep}
          aria-label="Advance simulated GPS step"
          title="Step along route (Send GPS)"
          data-testid="nav-simulate-step-btn"
        >
          <NavigationIcon size={19} />
        </button>
        <button
          type="button"
          className={`delivery-nav-fab${showStepsDrawer ? " highlight" : ""}`}
          onClick={() => setShowStepsDrawer((prev) => !prev)}
          aria-label="Toggle turn-by-turn steps list"
          title="All turn steps"
          data-testid="nav-steps-toggle-btn"
        >
          <ListIcon size={20} />
        </button>
        {externalMapsUrl && (
          <a
            href={externalMapsUrl}
            target="_blank"
            rel="noopener noreferrer"
            className="delivery-nav-fab"
            aria-label="Open in Google Maps"
            title="Open in Google Maps"
            data-testid="nav-google-maps-link"
          >
            <ExternalLinkIcon size={18} />
          </a>
        )}
      </div>

      {/* Expandable Turn-by-Turn Steps Drawer */}
      {showStepsDrawer && navData && (
        <aside className="delivery-nav-steps-drawer" data-testid="nav-steps-drawer">
          <div className="delivery-nav-steps-head">
            <strong>Turn-by-Turn Steps ({navData.steps.length})</strong>
            <button
              type="button"
              className="btn-ghost"
              style={{ minHeight: 36, padding: "0 10px" }}
              onClick={() => setShowStepsDrawer(false)}
            >
              Close
            </button>
          </div>
          <ol className="delivery-nav-steps-list">
            {navData.steps.map((st, idx) => (
              <li
                key={`${idx}-${st.maneuver}`}
                className={idx === stepIdx ? "active" : idx < stepIdx ? "done" : ""}
              >
                <span className="num delivery-nav-step-num">{idx + 1}</span>
                <div>
                  <div className="delivery-nav-step-text">{st.instruction}</div>
                  {st.distance_meters > 0 && (
                    <div className="delivery-nav-step-meta num">
                      {formatDistanceMeters(st.distance_meters)}
                      {st.duration_seconds > 0 ? ` · ${Math.max(1, Math.round(st.duration_seconds / 60))} min` : ""}
                    </div>
                  )}
                </div>
              </li>
            ))}
          </ol>
        </aside>
      )}

      {/* Bottom Collapsible Journey Action Sheet */}
      <section className={`delivery-nav-sheet${sheetExpanded ? "" : " collapsed"}`}>
        <button
          type="button"
          className="delivery-nav-sheet-handle"
          onClick={() => setSheetExpanded((prev) => !prev)}
          aria-label={sheetExpanded ? "Collapse journey sheet" : "Expand journey sheet"}
        >
          <span className="delivery-nav-grabber" />
          <ChevronDownIcon
            size={16}
            style={{
              transform: sheetExpanded ? "rotate(0deg)" : "rotate(180deg)",
              transition: "transform 0.18s ease",
              color: "var(--muted)",
            }}
          />
        </button>

        {activeOrders.length > 1 && (
          <div className="delivery-nav-stop-pills" role="tablist" aria-label="Switch active stop">
            {activeOrders.map((ord) => (
              <button
                key={ord.order_id}
                type="button"
                role="tab"
                aria-selected={ord.order_id === currentOrder?.order_id}
                className={`delivery-nav-stop-pill${ord.order_id === currentOrder?.order_id ? " active" : ""}`}
                onClick={() => {
                  setSelectedOrderId(ord.order_id);
                  onSelectOrder(ord.order_id);
                  setBanner(null);
                  setQrCode("");
                }}
              >
                {ord.order_id} · {ord.status === "PICKED_UP" || ord.status === "ON_THE_WAY" ? "Drop" : "Pickup"}
              </button>
            ))}
          </div>
        )}

        <div className="delivery-nav-summary">
          <div className="delivery-nav-eta-block">
            <span className="delivery-nav-eta num">{navData?.eta_mins ?? currentOrder?.eta_mins ?? "—"} min</span>
            <span className="delivery-nav-dist num">
              {navData ? `${navData.distance_km.toFixed(1)} km` : currentOrder ? `${currentOrder.distance_km.toFixed(1)} km` : ""}
            </span>
          </div>
          <div className="delivery-nav-dest-block">
            <div className="delivery-nav-dest-name">
              {navData?.destination_name ?? (isPickupLeg ? currentOrder?.restaurant_name : currentOrder?.customer_first_name)}
            </div>
            <div className="delivery-nav-dest-addr">
              {navData?.destination_address ?? (isPickupLeg ? currentOrder?.restaurant_locality : currentOrder?.drop_area)}
            </div>
          </div>
          {currentOrder && (
            <div className="delivery-nav-payout num">
              ₹{currentOrder.payout_amount}
              {currentOrder.tip_amount > 0 && <span>+₹{currentOrder.tip_amount} tip</span>}
            </div>
          )}
        </div>

        {banner && (
          <div
            className={`toast-inline ${banner.kind}`}
            style={{ marginBottom: 8, padding: "8px 12px", fontSize: 13 }}
          >
            {banner.text}
          </div>
        )}

        {sheetExpanded && currentOrder && (
          <div className="delivery-nav-actions">
            {isPickupLeg ? (
              canPickupNow ? (
                <>
                  <div className="delivery-nav-qr-row">
                    {currentOrder.has_qr_label && (
                      <>
                        <button
                          type="button"
                          className="btn-secondary delivery-nav-btn"
                          data-testid="nav-scan-qr-btn"
                          disabled={busyAction}
                          onClick={() => {
                            setBanner(null);
                            setScannerOpen(true);
                          }}
                        >
                          <QrCodeIcon size={17} />
                          <span>Scan QR</span>
                        </button>
                        <input
                          type="text"
                          className="field-input num delivery-nav-qr-input"
                          maxLength={6}
                          placeholder="6-char code"
                          value={qrCode}
                          onChange={(e) => setQrCode(e.target.value.toUpperCase())}
                          data-testid="nav-qr-input"
                        />
                      </>
                    )}
                  </div>
                  <button
                    type="button"
                    className="btn-primary delivery-nav-btn-full"
                    data-testid="nav-confirm-pickup-btn"
                    disabled={busyAction}
                    onClick={() => void handleConfirmPickup()}
                  >
                    {busyAction ? "Verifying Pickup…" : "Confirm Pickup & Start Delivery"}
                  </button>
                </>
              ) : (
                <div className="delivery-nav-status-note">
                  Kitchen is preparing this order ({currentOrder.status.replace("_", " ")}). Navigate to pickup counter.
                </div>
              )
            ) : (
              <div className="delivery-nav-delivery-btns">
                {currentOrder.status === "PICKED_UP" && (
                  <button
                    type="button"
                    className="btn-secondary delivery-nav-btn"
                    disabled={busyAction}
                    onClick={() => void handleMarkOnTheWay()}
                    data-testid="nav-on-the-way-btn"
                  >
                    Mark On the Way
                  </button>
                )}
                <button
                  type="button"
                  className="btn-primary delivery-nav-btn-full"
                  data-testid="nav-complete-delivery-btn"
                  disabled={busyAction}
                  onClick={() => void handleCompleteDelivery()}
                >
                  {busyAction ? "Completing…" : "Complete Delivery"}
                </button>
              </div>
            )}
          </div>
        )}
      </section>

      {scannerOpen && currentOrder && (
        <PickupQrScanner
          orderId={currentOrder.order_id}
          onClose={() => setScannerOpen(false)}
          onDetected={(code) => {
            setScannerOpen(false);
            setQrCode(code);
            void handleConfirmPickup(code);
          }}
        />
      )}
    </div>
  );
}
