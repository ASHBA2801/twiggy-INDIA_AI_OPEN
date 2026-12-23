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
  account_type: AccountType;
  is_active: boolean;
  is_admin: boolean;
  created_at: string;
  updated_at: string;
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
