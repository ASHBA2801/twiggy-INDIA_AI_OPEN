"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { OrderTrackingMap } from "@/components/customer/order-tracking-map";
import {
  BikeIcon,
  ClockIcon,
  ExternalLinkIcon,
  HomeIcon,
  MapPinIcon,
  RotateCcwIcon,
  SearchIcon,
  UserIcon,
} from "@/components/customer/icons";
import type { AdminOrderTrackingResponse, AdminTrackedOrder } from "@/types/admin";
import type { TrackingPacket } from "@/types/customer";
import { Badge, RequestError, formatCount, useAdminResource } from "./admin-ui";
import styles from "./admin.module.css";

const STAGE_FILTERS = [
  { id: "ALL_ACTIVE", label: "All active" },
  { id: "CONFIRMED", label: "Confirmed" },
  { id: "PREPARING", label: "Preparing" },
  { id: "PACKED", label: "Packed" },
  { id: "ORDER_READY", label: "Ready" },
  { id: "PICKED_UP", label: "Picked up" },
  { id: "ON_THE_WAY", label: "On the way" },
  { id: "DELIVERED", label: "Delivered" },
] as const;

function slaTone(sla: string): "brand" | "danger" | "neutral" {
  if (sla === "DELAYED" || sla === "AT_RISK") return "danger";
  if (sla === "ON_TRACK") return "brand";
  return "neutral";
}

function statusLabel(status: string): string {
  return status.replace(/_/g, " ");
}

function formatTime(value: string | null): string {
  if (!value) return "—";
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return value;
  return d.toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit" });
}

function toTrackingPacket(order: AdminTrackedOrder): TrackingPacket {
  return {
    order_id: order.order_id,
    status: order.status,
    dispatch_status: order.dispatch_status,
    package_tracking_live: order.package_tracking_live,
    progress_pct: order.progress_pct,
    eta_minutes: order.eta_minutes,
    rider_lat: order.rider_lat,
    rider_lng: order.rider_lng,
    restaurant_lat: order.restaurant_lat,
    restaurant_lng: order.restaurant_lng,
    customer_lat: order.customer_lat,
    customer_lng: order.customer_lng,
    route_polyline: order.route_polyline,
    delivery_partner_name: order.delivery_partner_name,
    delivery_vehicle: order.delivery_partner_vehicle,
    timeline: order.timeline.map((step) => ({
      key: step.status,
      label: step.label,
      detail: step.description,
      completed: step.completed,
      active: step.current,
    })),
    timestamp: order.rider_location_updated_at ?? order.placed_at,
  };
}

export function AdminOrderTracking({
  token,
  standalone = false,
}: {
  token: string;
  standalone?: boolean;
}) {
  const [search, setSearch] = useState("");
  const [stage, setStage] = useState<string>("ALL_ACTIVE");
  const [slaOnly, setSlaOnly] = useState(false);
  const [includeCompleted, setIncludeCompleted] = useState(false);
  const [autoRefresh, setAutoRefresh] = useState(true);
  const [selectedOrderId, setSelectedOrderId] = useState<string | null>(null);

  const query = useMemo(() => {
    const params = new URLSearchParams();
    if (search.trim()) params.set("q", search.trim());
    params.set("stage", stage);
    if (slaOnly) params.set("sla_only", "true");
    if (includeCompleted || stage === "DELIVERED") params.set("include_completed", "true");
    return `/orders/tracking?${params.toString()}`;
  }, [search, stage, slaOnly, includeCompleted]);

  const { data, failed, pending, reload } = useAdminResource<AdminOrderTrackingResponse>(token, query);

  useEffect(() => {
    if (!autoRefresh) return;
    const id = window.setInterval(() => {
      reload();
    }, 10_000);
    return () => window.clearInterval(id);
  }, [autoRefresh, reload]);

  const orders = data?.orders ?? [];
  const selectedOrder = useMemo(() => {
    if (orders.length === 0) return null;
    return orders.find((o) => o.order_id === selectedOrderId) ?? orders[0];
  }, [orders, selectedOrderId]);

  const summary = data?.summary;

  return (
    <section className={styles.section} aria-labelledby="tracking-heading">
      <div className={styles.sectionHeading}>
        <div>
          <h2 id="tracking-heading">Live order tracking</h2>
          <p>Monitor kitchen prep, pickup readiness, SLA status, and rider GPS positions in real time.</p>
        </div>
        <div className={styles.actionRow}>
          <label className={styles.trackingToggle}>
            <input
              type="checkbox"
              checked={autoRefresh}
              onChange={(e) => setAutoRefresh(e.target.checked)}
            />
            <span>Auto-refresh (10s)</span>
          </label>
          <button type="button" className={styles.secondary} disabled={pending} onClick={reload}>
            <RotateCcwIcon size={15} /> Refresh
          </button>
          {!standalone && (
            <Link href="/admin/orders" className={styles.secondary}>
              <ExternalLinkIcon size={15} /> Separate page
            </Link>
          )}
        </div>
      </div>

      {summary && (
        <div className={styles.kpiGrid}>
          <div className={styles.kpiCard}>
            <span className={styles.kpiLabel}>Active orders</span>
            <strong className={styles.kpiValue}>{formatCount(summary.active_count)}</strong>
            <span className={styles.kpiMeta}>{formatCount(summary.on_track_count)} on track</span>
          </div>
          <div className={styles.kpiCard}>
            <span className={styles.kpiLabel}>In kitchen</span>
            <strong className={styles.kpiValue}>{formatCount(summary.kitchen_stage_count)}</strong>
            <span className={styles.kpiMeta}>Confirmed / Preparing / Packed</span>
          </div>
          <div className={styles.kpiCard}>
            <span className={styles.kpiLabel}>Ready for pickup</span>
            <strong className={styles.kpiValue}>{formatCount(summary.ready_for_pickup_count)}</strong>
            <span className={styles.kpiMeta}>{formatCount(summary.unassigned_count)} unassigned</span>
          </div>
          <div className={styles.kpiCard}>
            <span className={styles.kpiLabel}>In transit</span>
            <strong className={styles.kpiValue}>{formatCount(summary.in_transit_count)}</strong>
            <span className={styles.kpiMeta}>Picked up / On the way</span>
          </div>
          <div className={styles.kpiCard}>
            <span className={styles.kpiLabel}>SLA at risk / delayed</span>
            <strong className={styles.kpiValue}>{formatCount(summary.delayed_count)}</strong>
            <span className={styles.kpiMeta}>Needs dispatcher attention</span>
          </div>
        </div>
      )}

      <div className={styles.trackingToolbar}>
        <label className={styles.trackingSearch}>
          <SearchIcon size={16} />
          <input
            type="search"
            placeholder="Search order ID, restaurant, customer, rider, or area…"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            aria-label="Search tracked orders"
          />
        </label>
        <div className={styles.trackingCheckboxRow}>
          <label className={styles.trackingToggle}>
            <input
              type="checkbox"
              checked={slaOnly}
              onChange={(e) => setSlaOnly(e.target.checked)}
            />
            <span>Delayed / At risk only</span>
          </label>
          <label className={styles.trackingToggle}>
            <input
              type="checkbox"
              checked={includeCompleted}
              onChange={(e) => setIncludeCompleted(e.target.checked)}
            />
            <span>Include delivered</span>
          </label>
        </div>
      </div>

      <div className={styles.stagePills} role="tablist" aria-label="Filter orders by stage">
        {STAGE_FILTERS.map((f) => (
          <button
            key={f.id}
            type="button"
            role="tab"
            aria-selected={stage === f.id}
            className={`${styles.stagePill}${stage === f.id ? ` ${styles.stagePillActive}` : ""}`}
            onClick={() => setStage(f.id)}
          >
            {f.label}
          </button>
        ))}
      </div>

      {failed && <RequestError message="Live order tracking could not be loaded." retry={reload} />}
      {pending && !data && <p className={styles.empty} role="status">Loading live orders…</p>}

      {data && orders.length === 0 && (
        <p className={styles.empty}>No orders match the current tracking filters.</p>
      )}

      {selectedOrder && (
        <div className={styles.trackingBoard}>
          <div className={styles.trackingList} role="listbox" aria-label="Tracked orders">
            {orders.map((ord) => {
              const isSelected = ord.order_id === selectedOrder.order_id;
              return (
                <button
                  key={ord.order_id}
                  type="button"
                  role="option"
                  aria-selected={isSelected}
                  className={`${styles.trackingItem}${isSelected ? ` ${styles.trackingItemActive}` : ""}`}
                  onClick={() => setSelectedOrderId(ord.order_id)}
                >
                  <div className={styles.trackingItemTop}>
                    <strong className={styles.monoCode}>{ord.order_id}</strong>
                    <Badge tone={slaTone(ord.sla_status)}>{ord.sla_status.replace(/_/g, " ")}</Badge>
                  </div>
                  <div className={styles.trackingItemTitle}>{ord.restaurant_name}</div>
                  <div className={styles.trackingItemMeta}>
                    <span>{statusLabel(ord.status)}</span>
                    <span>·</span>
                    <span>{ord.customer_name}</span>
                  </div>
                  <div className={styles.trackingItemFooter}>
                    <span>{ord.delivery_partner_name ?? "Unassigned"}</span>
                    <span>
                      {ord.status === "DELIVERED"
                        ? `Delivered ${formatTime(ord.delivered_at)}`
                        : `ETA ${ord.eta_minutes}m`}
                    </span>
                  </div>
                </button>
              );
            })}
          </div>

          <div className={styles.trackingDetail}>
            <div className={styles.card}>
              <div className={styles.trackingDetailHead}>
                <div>
                  <div className={styles.trackingDetailTitle}>
                    <h3 className={styles.monoCode}>{selectedOrder.order_id}</h3>
                    <Badge tone={selectedOrder.package_tracking_live ? "brand" : "neutral"}>
                      {selectedOrder.stage_label}
                    </Badge>
                    <Badge tone={slaTone(selectedOrder.sla_status)}>
                      {selectedOrder.sla_status.replace(/_/g, " ")}
                    </Badge>
                  </div>
                  <p className={styles.mutedLine}>
                    Invoice <span className={styles.monoCode}>{selectedOrder.invoice_number}</span> · {selectedOrder.item_count} item(s) · ₹{selectedOrder.grand_total} ({selectedOrder.payment_method})
                  </p>
                </div>
                <div className={styles.trackingEtaBox}>
                  <ClockIcon size={15} />
                  <span>
                    {selectedOrder.status === "DELIVERED"
                      ? `Completed in ${selectedOrder.elapsed_mins ?? "—"}m`
                      : `ETA ${selectedOrder.eta_minutes} min`}
                  </span>
                </div>
              </div>

              <div className={styles.trackingMapWrap}>
                <OrderTrackingMap
                  key={selectedOrder.order_id}
                  packet={toTrackingPacket(selectedOrder)}
                  wsConnected={selectedOrder.package_tracking_live}
                  restaurantName={selectedOrder.restaurant_name}
                />
              </div>

              <div className={styles.trackingTelemetryGrid}>
                <div className={styles.trackingTelemetryCard}>
                  <div className={styles.trackingTelemetryHead}>
                    <HomeIcon size={15} /> <strong>Kitchen &amp; Handler</strong>
                  </div>
                  <div>{selectedOrder.restaurant_name}</div>
                  <div className={styles.mutedLine}>{selectedOrder.restaurant_locality || "Bengaluru"}</div>
                  <div className={styles.mutedLine}>
                    Handler: {selectedOrder.handler_name ?? "Not assigned"}
                    {selectedOrder.handler_station ? ` (${selectedOrder.handler_station})` : ""}
                  </div>
                </div>

                <div className={styles.trackingTelemetryCard}>
                  <div className={styles.trackingTelemetryHead}>
                    <BikeIcon size={15} /> <strong>Delivery Partner</strong>
                  </div>
                  <div>{selectedOrder.delivery_partner_name ?? "Unassigned"}</div>
                  <div className={styles.mutedLine}>
                    {selectedOrder.delivery_partner_vehicle ?? "Waiting for dispatch"}
                  </div>
                  <div className={styles.mutedLine}>
                    {selectedOrder.delivery_partner_phone || "No phone"}
                    {selectedOrder.delivery_partner_availability
                      ? ` · ${selectedOrder.delivery_partner_availability}`
                      : ""}
                  </div>
                </div>

                <div className={styles.trackingTelemetryCard}>
                  <div className={styles.trackingTelemetryHead}>
                    <UserIcon size={15} /> <strong>Customer Drop</strong>
                  </div>
                  <div>{selectedOrder.customer_name}</div>
                  <div className={styles.mutedLine}>
                    <MapPinIcon size={12} /> {selectedOrder.drop_address || selectedOrder.drop_area || "—"}
                  </div>
                  <div className={styles.mutedLine}>{selectedOrder.customer_phone || "No phone"}</div>
                </div>
              </div>

              <div className={styles.trackingTimeline}>
                <h4>Delivery progress</h4>
                <ol className={styles.trackingSteps}>
                  {selectedOrder.timeline.map((step) => (
                    <li
                      key={step.status}
                      className={`${styles.trackingStep}${step.completed ? ` ${styles.trackingStepDone}` : ""}${step.current ? ` ${styles.trackingStepCurrent}` : ""}`}
                    >
                      <span className={styles.trackingStepDot} aria-hidden="true" />
                      <div>
                        <strong>{step.label}</strong>
                        <p>{step.description}</p>
                      </div>
                    </li>
                  ))}
                </ol>
                <div className={styles.trackingTimestamps}>
                  <span>Placed: {formatTime(selectedOrder.placed_at)}</span>
                  <span>Packed: {formatTime(selectedOrder.packed_at)}</span>
                  <span>Ready: {formatTime(selectedOrder.ready_at)}</span>
                  <span>Picked up: {formatTime(selectedOrder.picked_up_at)}</span>
                  <span>Delivered: {formatTime(selectedOrder.delivered_at)}</span>
                </div>
              </div>
            </div>
          </div>
        </div>
      )}
    </section>
  );
}
