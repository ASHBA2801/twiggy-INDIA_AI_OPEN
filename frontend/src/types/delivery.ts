export type DeliveryAvailabilityStatus = "AVAILABLE" | "BUSY" | "NOT_AVAILABLE";
export type NavigationLeg = "PICKUP" | "DELIVERY";

export interface RoutePoint {
  lat: number;
  lng: number;
}

export interface NavigationStep {
  instruction: string;
  maneuver: string;
  distance_meters: number;
  duration_seconds: number;
  start_lat: number;
  start_lng: number;
  end_lat: number;
  end_lng: number;
}

export interface DeliveryNavigationResponse {
  order_id: string;
  order_status: string;
  leg: NavigationLeg;
  origin_lat: number;
  origin_lng: number;
  destination_name: string;
  destination_address: string;
  destination_lat: number;
  destination_lng: number;
  distance_km: number;
  eta_mins: number;
  map_source: string;
  route_polyline: RoutePoint[];
  steps: NavigationStep[];
  has_qr_label: boolean;
  payout_amount: number;
  tip_amount: number;
  customer_first_name: string;
  restaurant_name: string;
  restaurant_locality: string;
  drop_area: string;
  drop_line1: string;
}

export interface DeliveryPartnerProfile {
  partner_id: string;
  display_name: string;
  vehicle_label: string;
  rating: number;
  rating_count: number;
  availability_status: DeliveryAvailabilityStatus;
  current_lat: number;
  current_lng: number;
  location_updated_at: string | null;
  maps_sdk_enabled: boolean;
  today_order_count: number;
}

export interface DeliveryOrderCard {
  order_id: string;
  restaurant_id: string;
  restaurant_name: string;
  restaurant_locality: string;
  restaurant_lat: number;
  restaurant_lng: number;
  customer_first_name: string;
  drop_area: string;
  drop_line1: string;
  drop_lat: number;
  drop_lng: number;
  status: string;
  dispatch_status: string;
  waitlist_reason: string;
  item_count: number;
  grand_total: number;
  payout_amount: number;
  tip_amount: number;
  has_qr_label: boolean;
  distance_km: number;
  eta_mins: number;
  map_source: string;
  route_polyline: RoutePoint[];
  placed_at: string;
  picked_up_at: string | null;
  delivered_at: string | null;
}

export interface BatchableOrderCard extends DeliveryOrderCard {
  pickup_distance_km: number;
  drop_distance_km: number;
  added_delay_mins: number;
  eligibility_reason: string;
}

export interface WaitingOrderSummary {
  order_id: string;
  restaurant_name: string;
  restaurant_locality?: string;
  drop_area: string;
  status: string;
  item_count?: number;
  grand_total: number;
  payout_amount?: number;
  tip_amount?: number;
  waitlist_reason: string;
  released_by_partner?: boolean;
  placed_at: string;
}

export interface DeliveryDashboardResponse {
  profile: PartnerProfileSummaryAlias;
  today_deliveries_count: number;
  total_deliveries_count: number;
  today_amount_received: number;
  total_amount_received: number;
  today_delivery_payout: number;
  total_delivery_payout: number;
  today_tips_count: number;
  total_tips_count: number;
  today_tips_amount: number;
  total_tips_amount: number;
  active_orders_count: number;
  nearby_batchable_count: number;
  waiting_queue_count: number;
  requeued_orders_count?: number;
  active_orders: DeliveryOrderCard[];
}

export type PartnerProfileSummaryAlias = DeliveryPartnerProfile;

export interface DeliveryAssignmentsResponse {
  profile: DeliveryPartnerProfile;
  active_orders: DeliveryOrderCard[];
  nearby_batchable_orders: BatchableOrderCard[];
  waiting_orders_summary: WaitingOrderSummary[];
}

export interface EarningsLedgerEntry {
  order_id: string;
  restaurant_name: string;
  drop_area: string;
  delivered_at: string;
  payout_amount: number;
  tip_amount: number;
  total_received: number;
  has_tip: boolean;
}

export interface DeliveryEarningsResponse {
  deliveries_done_count: number;
  today_deliveries_count: number;
  total_amount_received: number;
  today_amount_received: number;
  delivery_payout_total: number;
  tips_received_count: number;
  today_tips_count: number;
  tips_received_amount: number;
  today_tips_amount: number;
  ledger: EarningsLedgerEntry[];
}

export interface DeliveryWellnessPreferences {
  partner_id: string;
  health_data_opt_in: boolean;
  consent_granted_at: string | null;
  consent_revoked_at: string | null;
  preferred_break_interval_mins: number;
  dietary_preference: "ANY" | "VEG" | "VEGAN" | "LIGHT";
  hydration_goal_ml: number;
  manual_fatigue_level: "LOW" | "MODERATE" | "HIGH" | null;
  manual_steps_today: number | null;
  manual_hydration_ml: number | null;
  manual_last_break_at: string | null;
  wearable_integration_available: boolean;
  manual_fallback_enabled: boolean;
  data_collection_notice: string;
  updated_at: string | null;
}

export interface DeliveryWellnessRecommendations {
  advisory_only: boolean;
  disclaimer: string;
  availability_status: DeliveryAvailabilityStatus;
  availability_auto_changed: boolean;
  active_navigation_quiet_mode: boolean;
  wearable_integration_available: boolean;
  manual_fallback_active: boolean;
  consent_enabled: boolean;
  context: {
    shift_duration_mins: number;
    completed_deliveries_today: number;
    active_orders_count: number;
  };
  suggestions: Array<{
    type: string;
    title: string;
    detail: string;
  }>;
  nearby_refreshment_stops: Array<{
    id: string;
    name: string;
    locality: string;
    distance_km: number;
    is_pure_veg: boolean;
    suggestion: string;
  }>;
  preferences: DeliveryWellnessPreferences;
}
