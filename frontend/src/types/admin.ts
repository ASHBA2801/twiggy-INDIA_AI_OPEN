import type { AccountType } from "@/types/auth";
import type { SupportTicket } from "@/types/customer";

export interface AdminPageResult<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}

export interface AdminHealth {
  status: "ok" | "degraded";
  database: "ok" | "unavailable";
  uptime_seconds: number;
  users_total: number | null;
  users_active: number | null;
  sessions_active: number | null;
  restaurants_total: number | null;
  delivery_partners_total: number | null;
  delivery_partners_available: number | null;
  orders_total: number | null;
  reviews_total: number | null;
  complaints_open: number | null;
  complaints_in_review: number | null;
  complaints_resolved: number | null;
}

export interface AdminUser {
  id: string;
  email: string;
  full_name: string;
  phone: string;
  account_type: AccountType;
  is_active: boolean;
  is_admin: boolean;
  created_at: string;
  updated_at: string;
}

export interface CreateAdminUserPayload {
  email: string;
  full_name: string;
  phone?: string;
  account_type: AccountType;
  temporary_password?: string;
  is_active: boolean;
  restaurant_id?: string;
  membership_role?: "OWNER" | "HANDLER";
  station_label?: string;
  vehicle_label?: string;
}

export interface CreateAdminUserResult {
  user: AdminUser;
  temporary_password: string;
}

export interface UpdateAdminUserPayload {
  is_active?: boolean;
  full_name?: string;
  email?: string;
  phone?: string;
  temporary_password?: string;
}

export interface AdminRestaurant {
  id: string;
  name: string;
  slug: string;
  locality: string;
  cuisine_tags: string[];
  rating: number;
  rating_count: number;
  delivery_time_mins: number;
  cost_for_two: number;
  is_pure_veg: boolean;
  fssai_license: string;
  offer_text: string;
  is_open: boolean;
  commission_rate_pct: number;
  prep_sla_mins: number;
  users_count: number;
  owners_count: number;
  handlers_count: number;
}

export interface AdminRestaurantUser extends AdminUser {
  membership_id: string;
  restaurant_id: string;
  membership_role: "OWNER" | "HANDLER";
  station_label: string;
  membership_is_active: boolean;
}

export interface CreateAdminRestaurantPayload {
  name: string;
  locality: string;
  cuisine_tags: string[];
  cost_for_two: number;
  delivery_time_mins: number;
  is_pure_veg: boolean;
  fssai_license?: string;
  offer_text?: string;
  commission_rate_pct: number;
  prep_sla_mins: number;
  is_open: boolean;
  owner_full_name: string;
  owner_email: string;
  owner_phone?: string;
  temporary_password?: string;
}

export interface CreateAdminRestaurantResult {
  restaurant: AdminRestaurant;
  owner: AdminRestaurantUser;
  temporary_password: string;
}

export interface DeleteAdminUserResult {
  deleted: boolean;
  id: string;
}

export type DeliveryPartnerAvailability = "AVAILABLE" | "BUSY" | "NOT_AVAILABLE";

export interface AdminDeliveryPartner {
  partner_id: string;
  user_id: string;
  display_name: string;
  full_name: string;
  email: string;
  phone: string;
  vehicle_label: string;
  rating: number;
  rating_count: number;
  availability_status: DeliveryPartnerAvailability;
  is_active: boolean;
  is_admin: boolean;
  active_orders_count: number;
  completed_deliveries_count: number;
  total_payout_earned: number;
  total_tips_earned: number;
  today_deliveries_count: number;
  today_payout_due: number;
  today_tips_due: number;
  today_transfer_due: number;
  month_deliveries_count: number;
  month_payout_due: number;
  month_tips_due: number;
  month_transfer_due: number;
  location_updated_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface CreateAdminDeliveryPartnerPayload {
  full_name: string;
  display_name?: string;
  email: string;
  phone?: string;
  vehicle_label: string;
  availability_status: "AVAILABLE" | "NOT_AVAILABLE";
  is_active: boolean;
  temporary_password?: string;
}

export interface CreateAdminDeliveryPartnerResult {
  partner: AdminDeliveryPartner;
  temporary_password: string;
}

export interface UpdateAdminDeliveryPartnerPayload {
  full_name?: string;
  display_name?: string;
  email?: string;
  phone?: string;
  vehicle_label?: string;
  availability_status?: "AVAILABLE" | "NOT_AVAILABLE";
  is_active?: boolean;
  temporary_password?: string;
}

export interface DeleteAdminDeliveryPartnerResult {
  deleted: boolean;
  partner_id: string;
  user_id: string;
}

export interface AdminReview {
  id: string;
  restaurant_id: string;
  restaurant_name: string;
  order_id: string | null;
  user_id: string | null;
  menu_item_id: string | null;
  customer_name: string;
  rating: number;
  dish_highlight: string;
  comment: string;
  created_at: string;
}

export type AdminComplaint = Pick<
  SupportTicket,
  "id" | "order_id" | "restaurant_id" | "restaurant_name" | "subject" |
  "issue_category" | "requested_resolution" | "status" | "created_at" | "updated_at"
> & { user_id: string };

export type AdminComplaintDetail = SupportTicket & {
  user_id: string;
  events: (Omit<SupportTicket["events"][number], "actor_type"> & {
    actor_type: SupportTicket["events"][number]["actor_type"] | "ADMIN";
  })[];
};

export interface AdminAgent {
  agent: "genie" | "mcp";
  enabled: boolean;
  updated_at: string | null;
}

export interface AdminProvider {
  provider: "gemini" | "openrouter" | "anthropic" | "openai";
  enabled: boolean;
  configured: boolean;
  key_source: "environment" | "managed" | "removed";
  updated_at: string | null;
  agents: AdminAgent["agent"][];
}

export interface AdminProviders {
  providers: AdminProvider[];
  key_management_available: boolean;
}

export type AuditPeriod = "daily" | "weekly" | "monthly";

export interface PartnerTransferWindow {
  deliveries_count: number;
  delivery_payout: number;
  tips: number;
  total_transfer_due: number;
}

export interface DeliveryPartnerPayoutRow {
  partner_id: string;
  user_id: string;
  display_name: string;
  email: string;
  vehicle_label: string;
  availability_status: DeliveryPartnerAvailability;
  is_active: boolean;
  eod_deliveries_count: number;
  eod_payout: number;
  eod_tips: number;
  eod_transfer_due: number;
  month_deliveries_count: number;
  month_payout: number;
  month_tips: number;
  month_transfer_due: number;
}

export interface AdminDeliveryPartnersPayoutSummary {
  business_date: string;
  month: string;
  partners_with_eod_due: number;
  eod_deliveries_count: number;
  eod_delivery_payouts: number;
  eod_tips: number;
  eod_total_transfer_due: number;
  month_deliveries_count: number;
  month_delivery_payouts: number;
  month_tips: number;
  month_total_transfer_due: number;
  partner_eod_breakdown: DeliveryPartnerPayoutRow[];
}

export interface PartnerOrderRating {
  review_id: string;
  order_id: string | null;
  restaurant_name: string;
  customer_name: string;
  rating: number;
  comment: string;
  created_at: string;
}

export interface PartnerDeliveredOrder {
  order_id: string;
  restaurant_id: string;
  restaurant_name: string;
  customer_name: string;
  drop_area: string;
  item_count: number;
  grand_total: number;
  delivery_fee: number;
  partner_payout_amount: number;
  tip_amount: number;
  total_payable: number;
  payment_method: string;
  placed_at: string;
  picked_up_at: string | null;
  delivered_at: string | null;
  business_date: string;
}

export interface AdminDeliveryPartnerDetail {
  partner: AdminDeliveryPartner;
  business_date: string;
  selected_month: string;
  eod_summary: PartnerTransferWindow;
  monthly_summary: PartnerTransferWindow;
  all_time_summary: PartnerTransferWindow;
  recent_ratings: PartnerOrderRating[];
  delivered_orders: AdminPageResult<PartnerDeliveredOrder>;
}

export interface BusinessFinancialSummary {
  total_orders: number;
  delivered_orders: number;
  active_orders: number;
  cancelled_orders: number;
  completion_rate_pct: number;
  average_order_value: number;
  gmv_total: number;
  gross_food_sales: number;
  total_discounts: number;
  taxable_food_value: number;
  gst_collected: number;
  delivery_fees_collected: number;
  platform_fees_collected: number;
  restaurant_commission_revenue: number;
  platform_gross_revenue: number;
  platform_net_revenue: number;
  hotel_owners_total_payable: number;
  hotel_owners_credited: number;
  hotel_owners_pending: number;
  delivery_partners_total_payable: number;
  delivery_partner_payouts: number;
  delivery_partner_tips: number;
  delivery_partners_eod_due: number;
}

export interface AuditBucketRow {
  date: string;
  delivered_orders: number;
  cancelled_orders: number;
  gmv_total: number;
  platform_gross_revenue: number;
  gst_collected: number;
  hotel_owners_payable: number;
  delivery_partners_payable: number;
}

export interface RestaurantPayoutAuditRow {
  restaurant_id: string;
  restaurant_name: string;
  locality: string;
  fssai_license: string;
  commission_rate_pct: number;
  delivered_orders: number;
  gross_food_sales: number;
  discounts: number;
  taxable_food_value: number;
  gst_collected: number;
  commission_amount: number;
  net_payable: number;
  credited_amount: number;
  pending_amount: number;
}

export interface DeliveryPartnerPayoutAuditRow {
  partner_id: string;
  display_name: string;
  email: string;
  vehicle_label: string;
  rating: number;
  rating_count: number;
  delivered_orders: number;
  delivery_payouts: number;
  tips: number;
  total_payable: number;
}

export interface PaymentMethodBreakdown {
  method: string;
  orders_count: number;
  amount_total: number;
}

export interface AdminBusinessStatistics {
  period: AuditPeriod;
  period_label: string;
  start_date: string;
  end_date: string;
  generated_at: string;
  current_business_date: string;
  summary: BusinessFinancialSummary;
  timeline: AuditBucketRow[];
  restaurant_payouts: RestaurantPayoutAuditRow[];
  delivery_partner_payouts: DeliveryPartnerPayoutAuditRow[];
  payment_methods: PaymentMethodBreakdown[];
}

export interface AuditOrderEntry {
  order_id: string;
  business_date: string;
  delivered_at: string | null;
  placed_at: string;
  status: string;
  restaurant_id: string;
  restaurant_name: string;
  customer_name: string;
  partner_name: string | null;
  payment_method: string;
  item_total: number;
  discount_amount: number;
  taxable_food_value: number;
  tax_amount: number;
  delivery_fee: number;
  platform_fee: number;
  tip_amount: number;
  grand_total: number;
  commission_amount: number;
  owner_net_payable: number;
  owner_settlement_status: string;
  partner_payout_amount: number;
}

export interface AdminAuditReport {
  period: AuditPeriod;
  period_label: string;
  start_date: string;
  end_date: string;
  generated_at: string;
  prepared_by_email: string;
  prepared_by_name: string;
  summary: BusinessFinancialSummary;
  timeline: AuditBucketRow[];
  restaurant_payouts: RestaurantPayoutAuditRow[];
  delivery_partner_payouts: DeliveryPartnerPayoutAuditRow[];
  orders: AdminPageResult<AuditOrderEntry>;
}

export interface GstEntityInfo {
  legal_name: string;
  trade_name: string;
  state_name: string;
  state_code: string;
  gst_regime_note: string;
}

export interface GstDocumentSummary {
  invoice_prefix: string;
  delivered_invoices_count: number;
  cancelled_orders_count: number;
  first_invoice_id: string | null;
  last_invoice_id: string | null;
}

export interface GstTaxLine {
  sac_code: string;
  description: string;
  rate_pct: number;
  orders_count: number;
  taxable_value: number;
  cgst_amount: number;
  sgst_amount: number;
  igst_amount: number;
  total_tax: number;
}

export interface GstRestaurantScheduleRow {
  restaurant_id: string;
  restaurant_name: string;
  locality: string;
  fssai_license: string;
  orders_count: number;
  gross_value: number;
  discounts: number;
  taxable_value: number;
  cgst_amount: number;
  sgst_amount: number;
  total_food_gst: number;
  commission_amount: number;
  net_payable_to_owner: number;
}

export interface GstDailyRegisterRow {
  date: string;
  orders_count: number;
  taxable_value: number;
  cgst_amount: number;
  sgst_amount: number;
  total_food_gst: number;
  grand_total: number;
}

export interface AdminGstFilingReport {
  month: string;
  period_label: string;
  start_date: string;
  end_date: string;
  generated_at: string;
  prepared_by_email: string;
  prepared_by_name: string;
  entity: GstEntityInfo;
  document_summary: GstDocumentSummary;
  food_section_9_5: GstTaxLine;
  platform_commission_service: GstTaxLine;
  delivery_service: GstTaxLine;
  exempt_tips_total: number;
  combined_cgst: number;
  combined_sgst: number;
  combined_igst: number;
  combined_total_gst: number;
  hsn_sac_summary: GstTaxLine[];
  restaurant_schedule: GstRestaurantScheduleRow[];
  daily_register: GstDailyRegisterRow[];
  tcs_note: string;
}

export type AdminOrderStatus =
  | "CONFIRMED"
  | "PREPARING"
  | "PACKED"
  | "ORDER_READY"
  | "PICKED_UP"
  | "ON_THE_WAY"
  | "DELIVERED"
  | "CANCELLED";

export type AdminOrderInvoiceStatus = "TAX_INVOICE_ISSUED" | "PROFORMA" | "VOID";

export type AdminOrderPaymentStatus =
  | "PAID"
  | "COLLECTED_ON_DELIVERY"
  | "PENDING_COD"
  | "VOID";

export interface AdminOrderSummary {
  order_id: string;
  invoice_number: string;
  invoice_status: AdminOrderInvoiceStatus;
  invoice_generated_at: string | null;
  status: AdminOrderStatus;
  dispatch_status: string;
  settlement_status: string;
  customer_id: string;
  customer_name: string;
  customer_email: string;
  customer_phone: string;
  restaurant_id: string;
  restaurant_name: string;
  restaurant_locality: string;
  handler_user_id: string | null;
  handler_name: string | null;
  handler_role: string | null;
  handler_station: string | null;
  delivery_partner_id: string | null;
  delivery_partner_name: string | null;
  delivery_partner_vehicle: string | null;
  item_count: number;
  item_total: number;
  discount_amount: number;
  tax_amount: number;
  delivery_fee: number;
  platform_fee: number;
  tip_amount: number;
  grand_total: number;
  coupon_code: string | null;
  payment_method: string;
  transaction_id: string;
  payment_status: AdminOrderPaymentStatus;
  placed_at: string;
  delivered_at: string | null;
  estimated_delivery_mins: number;
  total_duration_mins: number | null;
  elapsed_mins: number | null;
  prep_duration_mins: number | null;
  delivery_duration_mins: number | null;
}

export interface AdminOrdersOverviewSummary {
  total_orders: number;
  active_orders: number;
  delivered_orders: number;
  cancelled_orders: number;
  delivered_gmv: number;
  avg_delivery_mins: number | null;
}

export interface AdminOrdersListResponse {
  summary: AdminOrdersOverviewSummary;
  orders: AdminPageResult<AdminOrderSummary>;
}

export interface AdminOrderCustomer {
  id: string;
  full_name: string;
  email: string;
  phone: string;
  address: Record<string, unknown>;
}

export interface AdminOrderRestaurant {
  id: string;
  name: string;
  locality: string;
  fssai_license: string;
  commission_rate_pct: number;
  prep_sla_mins: number;
}

export interface AdminOrderHandler {
  user_id: string;
  full_name: string;
  email: string;
  phone: string;
  membership_role: string;
  station_label: string;
}

export interface AdminOrderDeliveryPartner {
  partner_id: string;
  user_id: string | null;
  display_name: string;
  full_name: string;
  email: string;
  phone: string;
  vehicle_label: string;
  rating: number;
  rating_count: number;
  availability_status: string;
}

export interface AdminOrderTiming {
  placed_at: string;
  assigned_at: string | null;
  packed_at: string | null;
  ready_at: string | null;
  picked_up_at: string | null;
  delivered_at: string | null;
  updated_at: string;
  estimated_delivery_mins: number;
  prep_duration_mins: number | null;
  pickup_wait_mins: number | null;
  delivery_duration_mins: number | null;
  total_duration_mins: number | null;
  elapsed_mins: number | null;
  sla_met: boolean | null;
}

export interface AdminOrderItem {
  menu_item_id: string;
  name: string;
  quantity: number;
  unit_price: number;
  line_total: number;
  is_veg: boolean;
  allergen_note: string;
  matched_allergens: string[];
}

export interface AdminOrderBill {
  item_total: number;
  discount_amount: number;
  coupon_code: string | null;
  taxable_food_value: number;
  cgst_amount: number;
  sgst_amount: number;
  tax_amount: number;
  delivery_fee: number;
  platform_fee: number;
  tip_amount: number;
  grand_total: number;
}

export interface AdminOrderPayment {
  payment_method: string;
  transaction_id: string;
  payment_status: AdminOrderPaymentStatus;
  payment_reference_note: string;
  commission_rate_pct: number;
  commission_amount: number;
  owner_net_payable: number;
  owner_settlement_status: string;
  settlement_batch_id: string | null;
  credited_at: string | null;
  partner_payout_amount: number;
  partner_tip_amount: number;
  partner_total_payable: number;
}

export interface AdminOrderReviewNote {
  review_id: string;
  rating: number;
  dish_highlight: string;
  comment: string;
  created_at: string;
}

export interface AdminOrderComplaintNote {
  ticket_id: string;
  subject: string;
  issue_category: string;
  status: string;
  created_at: string;
}

export interface AdminOrderDetail {
  order_id: string;
  invoice_number: string;
  invoice_status: AdminOrderInvoiceStatus;
  invoice_generated_at: string | null;
  business_date: string;
  status: AdminOrderStatus;
  dispatch_status: string;
  waitlist_reason: string;
  stock_state: string;
  cooking_instructions: string;
  opt_out_cutlery: boolean;
  pickup_qr_active: boolean;
  label_pasted: boolean;
  customer: AdminOrderCustomer;
  restaurant: AdminOrderRestaurant;
  handler: AdminOrderHandler | null;
  delivery_partner: AdminOrderDeliveryPartner | null;
  timing: AdminOrderTiming;
  items: AdminOrderItem[];
  bill: AdminOrderBill;
  payment: AdminOrderPayment;
  review: AdminOrderReviewNote | null;
  complaints: AdminOrderComplaintNote[];
}

export interface AdminTrackingPoint {
  lat: number;
  lng: number;
}

export interface AdminTrackingTimelineStep {
  status: string;
  label: string;
  description: string;
  completed: boolean;
  current: boolean;
}

export interface AdminTrackedOrder {
  order_id: string;
  invoice_number: string;
  status: AdminOrderStatus;
  dispatch_status: string;
  waitlist_reason: string;
  customer_name: string;
  customer_phone: string;
  drop_area: string;
  drop_address: string;
  restaurant_id: string;
  restaurant_name: string;
  restaurant_locality: string;
  handler_name: string | null;
  handler_station: string | null;
  delivery_partner_id: string | null;
  delivery_partner_name: string | null;
  delivery_partner_vehicle: string | null;
  delivery_partner_phone: string | null;
  delivery_partner_availability: string | null;
  item_count: number;
  grand_total: number;
  payment_method: string;
  placed_at: string;
  packed_at: string | null;
  ready_at: string | null;
  picked_up_at: string | null;
  delivered_at: string | null;
  estimated_delivery_mins: number;
  elapsed_mins: number | null;
  eta_minutes: number;
  sla_status: string;
  progress_pct: number;
  stage_label: string;
  stage_description: string;
  package_tracking_live: boolean;
  restaurant_lat: number;
  restaurant_lng: number;
  customer_lat: number;
  customer_lng: number;
  rider_lat: number;
  rider_lng: number;
  rider_location_updated_at: string | null;
  route_polyline: AdminTrackingPoint[];
  timeline: AdminTrackingTimelineStep[];
}

export interface AdminOrderTrackingSummary {
  active_count: number;
  kitchen_stage_count: number;
  ready_for_pickup_count: number;
  in_transit_count: number;
  unassigned_count: number;
  delayed_count: number;
  on_track_count: number;
}

export interface AdminOrderTrackingResponse {
  summary: AdminOrderTrackingSummary;
  orders: AdminTrackedOrder[];
}

export interface AdminMcpToken {
  id: string;
  name: string;
  token_prefix: string;
  created_at: string;
  expires_at: string;
  last_used_at: string | null;
  revoked_at: string | null;
  is_active: boolean;
}

export interface AdminMcpTokenCreated extends AdminMcpToken {
  token: string;
}

export type AdminGenieCard =
  | { type: "metric"; label: string; value: string; sub?: string }
  | {
      type: "tracking";
      order_id: string;
      status: string;
      sla_status: string;
      restaurant_name: string;
      customer_name: string;
      partner_name?: string | null;
      eta_minutes?: number | null;
      progress_pct: number;
    }
  | {
      type: "order";
      order_id: string;
      invoice_number: string;
      status: string;
      restaurant_name: string;
      customer_name: string;
      grand_total: number;
      payment_method: string;
    }
  | {
      type: "restaurant";
      id: string;
      name: string;
      locality: string;
      is_open: boolean;
      owners_count: number;
      handlers_count: number;
    }
  | {
      type: "partner";
      partner_id: string;
      name: string;
      vehicle: string;
      availability_status: string;
      active_orders_count: number;
      today_transfer_due: number;
    }
  | {
      type: "user";
      id: string;
      full_name: string;
      email: string;
      account_type: string;
      is_active: boolean;
    }
  | {
      type: "complaint";
      id: string;
      order_id?: string | null;
      subject: string;
      status: string;
      restaurant_name?: string | null;
    }
  | {
      type: "ai_control";
      kind: "agent" | "provider";
      name: string;
      enabled: boolean;
      detail: string;
    };

export interface AdminGenieOverview {
  genie_enabled: boolean;
  llm_status: {
    active_mode: string;
    primary_provider: string | null;
    failsafe_provider: string | null;
    gemini_configured: boolean;
    openrouter_configured: boolean;
  };
  live_snapshot: {
    active_orders: number;
    ready_orders: number;
    open_complaints: number;
    restaurants_open: number;
    restaurants_total: number;
    partners_available: number;
    today_orders: number;
    today_gmv: number;
  };
  quick_prompts: string[];
}

export interface AdminGenieChatResponse {
  reply: string;
  tool_used: string | null;
  provider_used: string;
  model_used: string | null;
  fallback_triggered: boolean;
  cards: AdminGenieCard[];
  follow_ups: string[];
  action_performed: boolean;
}
