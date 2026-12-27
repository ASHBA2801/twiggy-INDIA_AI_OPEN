export interface IngredientItem {
  name: string;
  quantity: string;
  note: string;
  is_allergen: boolean;
}

export interface MenuItem {
  id: string;
  restaurant_id: string;
  category: string;
  name: string;
  description: string;
  price: number;
  is_veg: boolean;
  is_bestseller: boolean;
  spice_level: string;
  calories: number;
  protein_g: number;
  carbs_g: number;
  fat_g: number;
  fiber_g?: number;
  serving_weight_g?: number;
  rating: number;
  rating_count: number;
  ingredients: IngredientItem[];
  allergens: string[];
  dietary_tags?: string[];
  nutrition_source?: string;
  matched_allergens?: string[];
  has_allergen_warning?: boolean;
  image_url?: string;
  is_available: boolean;
  available_stock?: number;
}

export interface RestaurantSummary {
  id: string;
  name: string;
  slug: string;
  cuisine_tags: string[];
  rating: number;
  rating_count: number;
  delivery_time_mins: number;
  cost_for_two: number;
  distance_km: number;
  lat: number;
  lng: number;
  locality: string;
  offer_text: string;
  is_pure_veg: boolean;
  fssai_license: string;
  hero_theme: string;
  image_url?: string;
  is_open: boolean;
  is_favourite: boolean;
}

export interface RestaurantReview {
  id: string;
  customer_name: string;
  rating: number;
  dish_highlight: string;
  comment: string;
  created_at: string;
}

export interface RestaurantDetail extends RestaurantSummary {
  menu_categories: string[];
  menu_items: MenuItem[];
  reviews?: RestaurantReview[];
}

export interface CustomerAddress {
  id: string;
  label: string;
  line1: string;
  landmark: string;
  area: string;
  city: string;
  pincode: string;
  lat: number;
  lng: number;
  is_default: boolean;
}

export interface CustomerProfile {
  user_id: string;
  email: string;
  full_name: string;
  phone: string;
  diet_preference: string;
  allergens: string[];
  allergen_ingredients: string[];
  spice_level: string;
  default_budget: number;
  favourite_restaurant_ids: string[];
}

export interface CartItem {
  menu_item_id: string;
  name: string;
  price: number;
  quantity: number;
  line_total: number;
  is_veg: boolean;
  category: string;
  dish_allergens?: string[];
  matched_allergens?: string[];
  has_allergen_warning?: boolean;
  allergen_note?: string;
  image_url?: string;
  available_stock?: number;
  is_available?: boolean;
}

export interface CartBill {
  item_total: number;
  delivery_fee: number;
  platform_fee: number;
  tax_amount: number;
  discount_amount: number;
  tip_amount: number;
  grand_total: number;
}

export interface CartState {
  restaurant_id: string | null;
  restaurant_name: string | null;
  restaurant_locality: string | null;
  items: CartItem[];
  item_count: number;
  coupon_code: string | null;
  coupon_error: string | null;
  tip_amount: number;
  opt_out_cutlery: boolean;
  cooking_instructions: string;
  bill: CartBill;
}

export interface CustomerOrder {
  id: string;
  restaurant_id: string;
  restaurant_name: string;
  restaurant_locality: string;
  restaurant_lat: number;
  restaurant_lng: number;
  address: Omit<CustomerAddress, "id" | "is_default">;
  items: CartItem[];
  bill: CartBill;
  coupon_code: string | null;
  payment_method: string;
  cooking_instructions: string;
  opt_out_cutlery: boolean;
  status: string;
  dispatch_status?: string;
  package_tracking_live?: boolean;
  /** Only the single delivery partner assigned to THIS order is exposed. */
  delivery_partner_name: string | null;
  delivery_vehicle: string | null;
  placed_at: string;
  updated_at: string;
  tracking?: TrackingPacket | null;
}

export interface TrackingTimelineStep {
  key: string;
  label: string;
  detail: string;
  completed: boolean;
  active: boolean;
}

export interface TrackingPacket {
  order_id: string;
  status: string;
  dispatch_status?: string;
  package_tracking_live?: boolean;
  progress_pct: number;
  eta_minutes: number;
  rider_lat: number;
  rider_lng: number;
  restaurant_lat: number;
  restaurant_lng: number;
  customer_lat: number;
  customer_lng: number;
  route_polyline: Array<{ lat: number; lng: number }>;
  delivery_partner_name: string | null;
  delivery_vehicle: string | null;
  timeline: TrackingTimelineStep[];
  updated_at?: string;
  timestamp: string;
}

export type TrackingConnectionState =
  | "connecting"
  | "live"
  | "reconnecting"
  | "polling"
  | "stale"
  | "unauthorized"
  | "terminal";

export interface GenieActionCard {
  type: string;
  id: string;
  title: string;
  subtitle: string;
  meta: string;
  href: string;
}

export interface GenieFilterOverrides {
  veg_only?: boolean;
  pure_veg_kitchen_only?: boolean;
  max_price?: number;
  min_protein_g?: number;
  max_calories?: number;
  spice_level?: "Mild" | "Medium" | "Spicy";
  max_delivery_time_mins?: number;
  min_rating?: number;
  cuisine?: string;
  sort_by?: string;
}

export interface GenieDishRecommendation {
  dish_id: string;
  dish_name: string;
  category: string;
  restaurant_id: string;
  restaurant_name: string;
  restaurant_locality: string;
  price: number;
  is_veg: boolean;
  is_bestseller: boolean;
  spice_level: string;
  calories: number;
  protein_g: number;
  rating: number;
  delivery_time_mins: number;
  distance_km: number;
  dietary_tags: string[];
  available_stock: number;
  image_url?: string;
  has_allergen_warning: boolean;
  matched_allergens: string[];
  ingredient_data_complete?: boolean;
  safety_warnings?: string[];
  why_it_fits?: string[];
  score: number;
  match_reasons: string[];
  href: string;
}

export interface GenieProviderStatus {
  gemini_configured: boolean;
  primary_model: string;
  openrouter_configured: boolean;
  failsafe_model: string;
  active_mode: string;
}

export interface GenieProfileSummary {
  diet_preference: string;
  spice_level: string;
  default_budget: number;
  allergens_count: number;
}

export interface GenieQuickFilter {
  key: string;
  label: string;
}

export interface GenieHistoryTurnDto {
  role: "user" | "assistant";
  content: string;
}

export interface GeniePendingActionDetail {
  label: string;
  value: string;
  highlight?: boolean;
}

export interface GenieEditableReviewPreview {
  rating: number;
  original_comment: string;
  enhanced_comment: string;
  dish_highlight: string;
  restaurant_name: string;
}

export interface GeniePendingAction {
  action_id: string;
  action_type: string;
  tool_name: string;
  title: string;
  summary: string;
  status: "PENDING" | "APPROVED" | "REJECTED" | "EXPIRED" | "SUPERSEDED";
  approve_label: string;
  reject_label: string;
  details: GeniePendingActionDetail[];
  selection_reasons: string[];
  editable_review?: GenieEditableReviewPreview | null;
  expires_at: string;
}

export interface GenieRecommendationsOverview {
  profile_summary: GenieProfileSummary;
  recommendations: GenieDishRecommendation[];
  quick_filters: GenieQuickFilter[];
  provider_status: GenieProviderStatus;
  remembered_preferences?: string[];
  saved_history?: GenieHistoryTurnDto[];
  pending_action?: GeniePendingAction | null;
}

export interface GenieChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  toolUsed?: string;
  actionCards?: GenieActionCard[];
  recommendations?: GenieDishRecommendation[];
  rememberedPreferences?: string[];
  appliedFilters?: string[];
  followUpSuggestions?: string[];
  restaurantsFilterHref?: string;
  providerUsed?: string;
  modelUsed?: string;
  fallbackTriggered?: boolean;
  requiresConfirmation?: boolean;
  pendingAction?: GeniePendingAction | null;
  orderPlaced?: boolean;
  reviewSubmitted?: boolean;
}

export type McpClientTarget = "ANY" | "CLAUDE" | "GEMINI" | "OPENAI";
export type McpAgentProvider = "claude" | "gemini" | "openai";

export interface McpAccessTokenDto {
  id: string;
  name: string;
  client_target: McpClientTarget;
  token_prefix: string;
  created_at: string;
  expires_at: string | null;
  last_used_at: string | null;
  revoked_at: string | null;
  is_active: boolean;
}

export interface McpAccessTokenCreatedDto extends McpAccessTokenDto {
  token: string;
}

export interface McpClientProviderInfo {
  provider: McpAgentProvider;
  label: string;
  configured: boolean;
  model: string;
  env_key: string;
}

export interface McpToolSummaryDto {
  name: string;
  description: string;
  read_only: boolean;
  requires_confirmation: boolean;
}

export interface McpQuickConnectDto {
  is_local_url: boolean;
  personal_mcp_url_template: string;
  personal_sse_url_template: string;
  personal_openai_openapi_url_template: string;
  portable_configs: {
    claude_desktop: Record<string, unknown>;
    gemini_cli: Record<string, unknown>;
  };
  one_line_commands: Record<McpAgentProvider, string>;
}

export interface McpClientConfigsResponse {
  mcp_http_url: string;
  mcp_sse_url: string;
  openai_openapi_url: string;
  tool_count: number;
  tools: McpToolSummaryDto[];
  providers: Record<McpAgentProvider, McpClientProviderInfo>;
  configs: {
    claude_desktop: Record<string, unknown>;
    claude_code: Record<string, unknown>;
    gemini_cli: Record<string, unknown>;
    openai_chatgpt: Record<string, unknown>;
  };
  cli_commands: Record<McpAgentProvider, string>;
  quick_connect?: McpQuickConnectDto;
}

export interface McpToolCallTraceDto {
  tool_name: string;
  arguments: Record<string, unknown>;
  is_error: boolean;
  result: unknown;
}

export interface McpAgentChatResponse {
  provider: McpAgentProvider;
  model: string;
  reply: string;
  rounds: number;
  protocol_version: string;
  tool_calls: McpToolCallTraceDto[];
}

export type SupportIssueCategory =
  | "FOOD_QUALITY"
  | "MISSING_ITEM"
  | "MISSING_ORDER"
  | "CANCELLED_ORDER"
  | "DAMAGED_PACKAGING"
  | "WRONG_ORDER"
  | "LATE_DELIVERY"
  | "UNSAFE_FOOD"
  | "RESTAURANT_BEHAVIOUR"
  | "DELIVERY_PARTNER_BEHAVIOUR"
  | "OTHER";

export type SupportResolutionType =
  | "REFUND"
  | "PARTIAL_REFUND"
  | "RETURN"
  | "REPLACEMENT"
  | "QUALITY_AUDIT"
  | "FORMAL_WARNING"
  | "LEGAL_REVIEW";
export type SupportTicketStatus = "OPEN" | "IN_REVIEW" | "RESOLVED";

export interface SupportTicketTimelineStep {
  key: SupportTicketStatus;
  label: string;
  detail: string;
  completed: boolean;
  active: boolean;
}

export interface SupportTicketEvent {
  id: string;
  actor_type: "CUSTOMER" | "RESTAURANT" | "SYSTEM" | "AGENT" | "MANAGER";
  actor_label: string;
  event_type: "CREATED" | "STATUS_CHANGED" | "MESSAGE" | "RESOLVED";
  message: string;
  created_at: string;
}

export interface SupportTicket {
  id: string;
  order_id: string | null;
  restaurant_id: string | null;
  restaurant_name: string | null;
  order_status: string | null;
  order_grand_total: number | null;
  subject: string;
  issue_category: SupportIssueCategory;
  requested_resolution: SupportResolutionType;
  description: string;
  status: SupportTicketStatus;
  resolution_note: string;
  conversation_id?: string | null;
  conversation_summary?: string;
  evidence?: Record<string, unknown>;
  timeline: SupportTicketTimelineStep[];
  events: SupportTicketEvent[];
  created_at: string;
  updated_at: string;
  resolved_at: string | null;
}

export type ScheduleKind = "ONE_TIME" | "DAILY" | "WEEKDAYS" | "WEEKENDS" | "WEEKLY";
export type ScheduleStatus = "ACTIVE" | "PAUSED" | "CANCELLED" | "EXPIRED";
export type ScheduleTimeSemantics = "PLACEMENT" | "DELIVERY";
export type ScheduleExecutionMode = "CART_APPROVAL" | "UNATTENDED_AUTO";

export interface MealScheduleRun {
  id: string;
  schedule_id: string;
  occurrence_key: string;
  scheduled_for: string;
  timezone?: string;
  status: string;
  attempt_count: number;
  max_attempts: number;
  next_retry_at: string | null;
  order_id: string | null;
  pending_action_id: string | null;
  reason: string;
  snapshot: Record<string, unknown>;
  started_at: string;
  completed_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface ScheduleChangeItem {
  code: string;
  severity: "INFO" | "WARNING" | "BLOCKING";
  message: string;
}

export interface ScheduleRunReview {
  run_id: string;
  schedule_id: string;
  occurrence_key: string;
  scheduled_for: string;
  timezone: string;
  status: string;
  reason: string;
  restaurant_id: string;
  restaurant_name: string;
  restaurant_is_open: boolean;
  changes: ScheduleChangeItem[];
  original_items: Array<{ menu_item_id: string; quantity: number; allergen_note?: string }>;
  revised_items: Array<{
    menu_item_id: string;
    name: string;
    quantity: number;
    unit_price: number;
    line_total: number;
    is_veg: boolean;
    protein_g: number;
    calories: number;
    is_available: boolean;
    ingredient_data_complete: boolean;
    matched_allergens: string[];
    safety_warnings: string[];
  }>;
  bill: Record<string, number>;
  spending_limit_rupees: number;
  exceeds_spending_limit: boolean;
  can_approve_one_time: boolean;
  blocking_issues: string[];
  safety_warnings: string[];
  revision_token: string;
  one_time_notice: string;
}

export interface MealSchedule {
  id: string;
  user_id: string;
  title: string;
  status: ScheduleStatus;
  restaurant_id: string;
  restaurant_name: string;
  items: Array<{ menu_item_id: string; quantity: number; allergen_note?: string }>;
  address_id: string;
  address_summary: string;
  schedule_kind: ScheduleKind;
  days_of_week: number[];
  time_of_day: string;
  time_semantics: ScheduleTimeSemantics;
  timezone: string;
  next_run_at: string | null;
  skip_next_occurrence: boolean;
  execution_mode: ScheduleExecutionMode;
  spending_limit_rupees: number;
  permitted_substitutions: string[];
  expires_at: string | null;
  payment_method: string;
  dietary_constraints: Record<string, unknown>;
  confirmed_at: string;
  created_at: string;
  updated_at: string;
  last_run: MealScheduleRun | null;
}

export interface MealSchedulePreview {
  title: string;
  restaurant_id: string;
  restaurant_name: string;
  restaurant_is_open: boolean;
  items: Array<{
    menu_item_id: string;
    name: string;
    quantity: number;
    unit_price: number;
    line_total: number;
    is_veg: boolean;
    protein_g: number;
    calories: number;
    is_available: boolean;
    ingredient_data_complete: boolean;
    matched_allergens: string[];
    safety_warnings: string[];
  }>;
  address_id: string;
  address_summary: string;
  schedule_kind: ScheduleKind;
  days_of_week: number[];
  time_of_day: string;
  time_semantics: ScheduleTimeSemantics;
  timezone: string;
  estimated_delivery_mins: number;
  next_run_at: string;
  next_target_time: string;
  execution_mode: ScheduleExecutionMode;
  spending_limit_rupees: number;
  expires_at: string | null;
  payment_method: string;
  payment_requires_interaction: boolean;
  is_simulated_payment: boolean;
  bill: Record<string, number>;
  safety_warnings: string[];
  blocking_issues: string[];
  can_activate: boolean;
  requires_explicit_confirmation: boolean;
}

export interface RefundTransaction {
  id: string;
  order_id: string;
  ticket_id: string | null;
  user_id: string;
  payment_transaction_id: string | null;
  refund_type: "FULL" | "PARTIAL" | "RECONCILIATION";
  amount_paise: number;
  amount_rupees: number;
  currency: string;
  destination: string;
  is_simulated: boolean;
  provider_mode: string;
  status: string;
  status_label: string;
  idempotency_key: string;
  provider_refund_id: string | null;
  failure_reason: string;
  attempt_count: number;
  created_at: string;
  updated_at: string;
  completed_at: string | null;
}

export interface CreateSupportTicketInput {
  order_id?: string | null;
  issue_category: SupportIssueCategory;
  requested_resolution: SupportResolutionType;
  subject?: string;
  description: string;
}

export type RazorpayMode = "RAZORPAY_TEST" | "TEST_PORTAL";

export interface RazorpayConfigResponse {
  gateway: string;
  mode: RazorpayMode;
  key_id: string | null;
  currency: string;
  test_mode: boolean;
  live_api_configured: boolean;
  test_instruments: {
    upi_success: string;
    upi_failure: string;
    card_number: string;
    card_expiry: string;
    card_cvv: string;
  };
}

export interface RazorpayCreateOrderResponse {
  transaction_id: string;
  mode: RazorpayMode;
  key_id: string | null;
  razorpay_order_id: string;
  amount_paise: number;
  amount_rupees: number;
  currency: string;
  restaurant_name: string;
  receipt: string;
}

export interface RazorpayTransaction {
  id: string;
  user_id: string;
  order_id: string | null;
  gateway: string;
  mode: RazorpayMode;
  razorpay_order_id: string;
  razorpay_payment_id: string | null;
  amount_paise: number;
  amount_rupees: number;
  currency: string;
  payment_method: string;
  status: "CREATED" | "PAID" | "FAILED" | "CANCELLED";
  failure_reason: string;
  created_at: string;
  verified_at: string | null;
  updated_at: string;
}

export interface RazorpayVerifyResponse {
  transaction: RazorpayTransaction;
  order: CustomerOrder;
}
