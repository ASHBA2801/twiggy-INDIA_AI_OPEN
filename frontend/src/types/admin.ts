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
