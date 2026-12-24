export interface HandlerOrderItem {
  menu_item_id: string;
  name: string;
  quantity: number;
  is_veg: boolean;
  has_allergen_warning: boolean;
  matched_allergens: string[];
  allergen_note: string;
}

export interface HandlerOrder {
  id: string;
  restaurant_id: string;
  status: string;
  placed_at: string;
  updated_at: string;
  packed_at: string | null;
  ready_at: string | null;
  picked_up_at: string | null;
  delivered_at: string | null;
  customer_first_name: string;
  drop_area: string;
  cooking_instructions: string;
  opt_out_cutlery: boolean;
  has_any_allergen_alert: boolean;
  items: HandlerOrderItem[];
  handled_by_user_id: string | null;
  handled_by_name: string | null;
  handled_by_role: string | null;
  assigned_partner_name: string | null;
  partner_notified: boolean;
  qr_key: string | null;
  qr_label_pasted: boolean;
  qr_deleted: boolean;
}

export interface PortalIngredientInput {
  name: string;
  quantity: string;
  note: string;
}

export interface PortalDishIngredient {
  name: string;
  quantity: string;
  note: string;
  is_allergen?: boolean;
}

export interface AnalyzedIngredientDto {
  name: string;
  quantity: string;
  note: string;
  grams_estimated: number;
  calories: number;
  protein_g: number;
  carbs_g: number;
  fat_g: number;
  fiber_g: number;
  is_allergen: boolean;
  allergen_groups: string[];
  diet_class: string;
  source: string;
}

export interface NutritionAnalysisDto {
  calories: number;
  protein_g: number;
  carbs_g: number;
  fat_g: number;
  fiber_g: number;
  serving_weight_g: number;
  is_veg: boolean;
  dietary_classification: string;
  dietary_tags: string[];
  allergens: string[];
  ingredients: AnalyzedIngredientDto[];
  nutrition_source: string;
  suggested_description: string;
}

export interface MenuStockSummaryDto {
  business_date: string;
  is_open: boolean;
  morning_stock_recorded: boolean;
  morning_stock_recorded_at: string | null;
  morning_stock_by_name: string | null;
  total_dishes: number;
  in_stock_dishes: number;
  low_stock_dishes: number;
  out_of_stock_dishes: number;
  total_available_servings: number;
  total_reserved_servings: number;
}

export interface HandlerMenuItem {
  id: string;
  category: string;
  name: string;
  is_veg: boolean;
  is_bestseller: boolean;
  spice_level: string;
  calories?: number;
  protein_g?: number;
  carbs_g?: number;
  fat_g?: number;
  fiber_g?: number;
  dietary_tags?: string[];
  allergens: string[];
  is_available: boolean;
  stock_quantity?: number;
  reserved_quantity?: number;
  opening_stock_quantity?: number;
  picked_up_count?: number;
  manual_out_of_stock?: boolean;
  last_stocked_at?: string | null;
}

export interface HandlerOverview {
  restaurant_id: string;
  restaurant_name: string;
  station_label: string;
  is_open: boolean;
  prep_sla_mins: number;
  counts: Record<string, number>;
  morning_stock_recorded?: boolean;
  out_of_stock_dishes?: number;
  low_stock_dishes?: number;
}

export interface MatchedQrOrder {
  qr_key: string;
  order_id: string;
  restaurant_id: string;
  restaurant_name: string;
  pickup_locality: string;
  drop_area: string;
  status: string;
  cooking_instructions: string;
  opt_out_cutlery: boolean;
  has_any_allergen_alert: boolean;
  items: HandlerOrderItem[];
}

export interface QrLabelData {
  qr_key: string;
  qr_payload: string;
  qr_svg: string;
  label_pasted: boolean;
  generated_at: string;
}

export interface OperationalActionResult {
  order_id: string;
  status: string;
  qr_key: string | null;
  qr_deleted: boolean;
  partner_notified: boolean;
  message: string;
}

export interface OwnerOrderItem {
  menu_item_id: string;
  name: string;
  quantity: number;
  unit_price: number;
  line_total: number;
  is_veg: boolean;
  has_allergen_warning: boolean;
  matched_allergens: string[];
  allergen_note: string;
}

export interface OwnerOrder {
  id: string;
  restaurant_id: string;
  status: string;
  placed_at: string;
  updated_at: string;
  packed_at: string | null;
  ready_at: string | null;
  picked_up_at: string | null;
  delivered_at: string | null;
  customer_name: string;
  drop_area: string;
  cooking_instructions: string;
  opt_out_cutlery: boolean;
  has_any_allergen_alert: boolean;
  items: OwnerOrderItem[];
  handled_by_user_id: string | null;
  handled_by_name: string | null;
  handled_by_role: string | null;
  assigned_partner_name: string | null;
  partner_notified: boolean;
  qr_key: string | null;
  qr_label_pasted: boolean;
  qr_deleted: boolean;
  gross_amount: number;
  commission_amount: number;
  food_cost_amount: number;
  net_amount: number;
  profit_amount: number;
  profit_margin_pct: number;
  settlement_status: string;
}

export interface OwnerTrendPoint {
  date: string;
  label: string;
  turnover: number;
  net_payout: number;
  profit: number;
  orders: number;
  margin_pct: number;
}

export interface OwnerHandlerStat {
  user_id: string;
  full_name: string;
  email: string;
  phone?: string;
  role: "OWNER" | "HANDLER";
  station_label: string;
  is_active: boolean;
  created_at?: string;
  orders_processed: number;
  active_orders: number;
  turnover: number;
}

export interface OwnerTopDish {
  menu_item_id: string;
  name: string;
  is_veg: boolean;
  quantity_sold: number;
  turnover: number;
  estimated_profit: number;
  food_cost_pct: number;
  margin_pct: number;
}

export interface OwnerReview {
  id: string;
  customer_name: string;
  rating: number;
  dish_highlight: string;
  comment: string;
  created_at: string;
}

export interface OwnerDashboardData {
  restaurant: {
    id: string;
    name: string;
    locality: string;
    is_open: boolean;
    rating: number;
    rating_count: number;
    commission_rate_pct: number;
    credited_balance: number;
  };
  range_key: "today" | "7d" | "30d";
  business_date: string;
  kpis: {
    gross_turnover: number;
    net_payout: number;
    net_profit: number;
    profit_margin_pct: number;
    total_commission: number;
    orders_count: number;
    avg_order_value: number;
    cached_credits: number;
    cached_orders_count: number;
    credited_balance: number;
    early_claims_used: number;
    early_claims_remaining: number;
  };
  active_counts: Record<string, number>;
  trend_series: OwnerTrendPoint[];
  handler_breakdown: OwnerHandlerStat[];
  top_dishes: OwnerTopDish[];
  reviews_summary: {
    average_rating: number;
    total_reviews: number;
    distribution: Array<{ stars: number; count: number }>;
    recent: OwnerReview[];
  };
}

export interface OwnerStaffMember {
  user_id: string;
  full_name: string;
  email: string;
  phone: string;
  role: "OWNER" | "HANDLER";
  station_label: string;
  is_active: boolean;
  created_at: string;
  orders_handled: number;
  active_orders: number;
}

export interface CachedPaymentRow {
  id: string;
  order_id: string;
  business_date: string;
  customer_name: string;
  gross_amount: number;
  commission_amount: number;
  food_cost_amount: number;
  net_amount: number;
  profit_amount: number;
  cached_at: string;
}

export interface SettlementBatchRow {
  id: string;
  business_date: string;
  trigger_type: "EARLY_CLAIM" | "KITCHEN_CLOSED" | "END_OF_DAY";
  claim_number: number | null;
  order_count: number;
  gross_total: number;
  commission_total: number;
  net_credited_amount: number;
  initiated_by_name: string;
  created_at: string;
}

export interface OwnerSettlementsData {
  business_date: string;
  is_open: boolean;
  credited_balance: number;
  commission_rate_pct: number;
  early_claims_used: number;
  early_claims_limit: number;
  early_claims_remaining: number;
  cached_total_net: number;
  cached_total_gross: number;
  cached_payments: CachedPaymentRow[];
  batches: SettlementBatchRow[];
}

export interface OwnerMenuItem {
  id: string;
  category: string;
  name: string;
  description: string;
  price: number;
  food_cost_pct: number;
  estimated_profit: number;
  margin_pct: number;
  is_veg: boolean;
  is_bestseller: boolean;
  spice_level: string;
  is_available: boolean;
  rating: number;
  rating_count: number;
  calories?: number;
  protein_g?: number;
  carbs_g?: number;
  fat_g?: number;
  fiber_g?: number;
  serving_weight_g?: number;
  ingredients?: PortalDishIngredient[];
  allergens?: string[];
  dietary_tags?: string[];
  nutrition_source?: string;
  stock_quantity?: number;
  reserved_quantity?: number;
  opening_stock_quantity?: number;
  picked_up_count?: number;
  manual_out_of_stock?: boolean;
  last_stocked_at?: string | null;
}

export interface RestaurantGenieOrderCard {
  type: "order";
  order_id: string;
  status: string;
  customer_name: string;
  drop_area: string;
  item_count: number;
  items_preview: string;
  handled_by_name?: string | null;
  has_any_allergen_alert?: boolean;
  gross_amount?: number;
  profit_amount?: number;
  settlement_status?: string;
}

export interface RestaurantGenieStockCard {
  type: "stock";
  dish_id: string;
  name: string;
  category: string;
  stock_quantity: number;
  reserved_quantity: number;
  is_available: boolean;
  manual_out_of_stock: boolean;
  is_veg: boolean;
}

export interface RestaurantGenieMetricCard {
  type: "metric";
  label: string;
  value: string;
  sub?: string;
}

export interface RestaurantGenieStaffCard {
  type: "staff";
  user_id: string;
  full_name: string;
  role: "OWNER" | "HANDLER";
  station_label: string;
  is_active: boolean;
  orders_handled: number;
  active_orders: number;
}

export type RestaurantGenieCard =
  | RestaurantGenieOrderCard
  | RestaurantGenieStockCard
  | RestaurantGenieMetricCard
  | RestaurantGenieStaffCard;

export interface RestaurantGenieOverview {
  role: "OWNER" | "HANDLER";
  restaurant_id: string;
  restaurant_name: string;
  station_label: string;
  is_open: boolean;
  llm_status: {
    gemini_configured?: boolean;
    primary_model?: string;
    openrouter_configured?: boolean;
    failsafe_model?: string;
    active_mode?: string;
    agent_enabled?: boolean;
  };
  live_snapshot: {
    active_orders: number;
    incoming_orders: number;
    cooking_orders: number;
    ready_orders: number;
    low_stock_dishes: number;
    out_of_stock_dishes: number;
    cached_credits?: number;
    credited_balance?: number;
    early_claims_remaining?: number;
  };
  quick_prompts: string[];
}

export interface RestaurantGenieChatResponse {
  reply: string;
  tool_used: string | null;
  role: "OWNER" | "HANDLER";
  provider_used: string;
  model_used: string | null;
  fallback_triggered: boolean;
  cards: RestaurantGenieCard[];
  follow_ups: string[];
  action_performed: boolean;
}
