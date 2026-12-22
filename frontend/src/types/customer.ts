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
  timestamp: string;
}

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
  has_allergen_warning: boolean;
  matched_allergens: string[];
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
