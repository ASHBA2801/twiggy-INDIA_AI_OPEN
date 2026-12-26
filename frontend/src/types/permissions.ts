/**
 * UX-ONLY mirror of backend/app/core/permissions.py.
 * The backend is authoritative and re-validates every request; nothing here grants access.
 */
import type { AccountType, RestaurantMembershipRole } from "./auth";
import type { WorkspaceType } from "./workspace";

export const CUSTOMER_PERMISSIONS = [
  "customer:browse_restaurants",
  "customer:view_menu",
  "customer:use_genie",
  "customer:manage_cart",
  "customer:place_order",
  "customer:track_order",
  "customer:cancel_order",
  "customer:view_order_history",
  "customer:manage_profile",
  "customer:manage_addresses",
  "customer:manage_preferences",
] as const;

export const RESTAURANT_HANDLER_PERMISSIONS = [
  "restaurant:view_dashboard",
  "restaurant:view_orders",
  "restaurant:manage_orders",
  "restaurant:update_order_status",
  "restaurant:toggle_dish_availability",
] as const;

export const RESTAURANT_OWNER_ONLY_PERMISSIONS = [
  "restaurant:manage_profile",
  "restaurant:manage_menu",
  "restaurant:manage_pricing",
  "restaurant:manage_hours",
  "restaurant:view_analytics",
  "restaurant:manage_staff",
  "restaurant:manage_settings",
] as const;

export const DELIVERY_PERMISSIONS = [
  "delivery:view_dashboard",
  "delivery:manage_availability",
  "delivery:view_assignments",
  "delivery:accept_assignment",
  "delivery:confirm_pickup",
  "delivery:update_status",
  "delivery:complete_delivery",
  "delivery:view_history",
  "delivery:view_earnings",
] as const;

export const SUPPORT_AGENT_PERMISSIONS = [
  "support_agent:view_queue",
  "support_agent:chat",
  "support_agent:track_orders",
  "support_agent:file_formal_complaint",
  "support_agent:use_genie",
  "support_agent:manage_mcp",
] as const;

export const SUPPORT_MANAGER_ONLY_PERMISSIONS = [
  "support_manager:view_all_queries",
  "support_manager:manage_agents",
  "support_manager:reassign_queries",
  "support_manager:legal_assistance",
  "support_manager:use_genie",
  "support_manager:manage_mcp",
] as const;

export const SUPPORT_MANAGER_PERMISSIONS = [
  ...SUPPORT_AGENT_PERMISSIONS,
  ...SUPPORT_MANAGER_ONLY_PERMISSIONS,
] as const;

export type Permission =
  | (typeof CUSTOMER_PERMISSIONS)[number]
  | (typeof RESTAURANT_HANDLER_PERMISSIONS)[number]
  | (typeof RESTAURANT_OWNER_ONLY_PERMISSIONS)[number]
  | (typeof DELIVERY_PERMISSIONS)[number]
  | (typeof SUPPORT_AGENT_PERMISSIONS)[number]
  | (typeof SUPPORT_MANAGER_ONLY_PERMISSIONS)[number];

export const WORKSPACE_ACCESS_MATRIX: Record<AccountType, readonly WorkspaceType[]> = {
  CUSTOMER: ["CUSTOMER"],
  RESTAURANT: ["RESTAURANT"],
  DELIVERY_PARTNER: ["CUSTOMER", "DELIVERY"],
  CUSTOMER_RELATIONSHIP_AGENT: ["SUPPORT_AGENT"],
  CUSTOMER_RELATIONSHIP_MANAGER: ["SUPPORT_MANAGER"],
};

export function getAllowedWorkspaces(accountType: AccountType): readonly WorkspaceType[] {
  return WORKSPACE_ACCESS_MATRIX[accountType] ?? [];
}

export function canAccessWorkspace(accountType: AccountType, workspace: WorkspaceType): boolean {
  return getAllowedWorkspaces(accountType).includes(workspace);
}

export function getRestaurantRolePermissions(role: RestaurantMembershipRole): readonly Permission[] {
  if (role === "OWNER") return [...RESTAURANT_HANDLER_PERMISSIONS, ...RESTAURANT_OWNER_ONLY_PERMISSIONS];
  if (role === "HANDLER") return RESTAURANT_HANDLER_PERMISSIONS;
  return [];
}

export function hasPermission(
  accountType: AccountType,
  permission: Permission,
  restaurantRole?: RestaurantMembershipRole | null,
): boolean {
  if (permission.startsWith("restaurant:")) {
    return accountType === "RESTAURANT" && !!restaurantRole && getRestaurantRolePermissions(restaurantRole).includes(permission);
  }
  if (permission.startsWith("delivery:")) {
    return accountType === "DELIVERY_PARTNER" && (DELIVERY_PERMISSIONS as readonly string[]).includes(permission);
  }
  if (permission.startsWith("support_manager:")) {
    return (
      accountType === "CUSTOMER_RELATIONSHIP_MANAGER" &&
      (SUPPORT_MANAGER_ONLY_PERMISSIONS as readonly string[]).includes(permission)
    );
  }
  if (permission.startsWith("support_agent:")) {
    return (
      (accountType === "CUSTOMER_RELATIONSHIP_AGENT" ||
        accountType === "CUSTOMER_RELATIONSHIP_MANAGER") &&
      (SUPPORT_AGENT_PERMISSIONS as readonly string[]).includes(permission)
    );
  }
  return (
    (accountType === "CUSTOMER" || accountType === "DELIVERY_PARTNER") &&
    (CUSTOMER_PERMISSIONS as readonly string[]).includes(permission)
  );
}
