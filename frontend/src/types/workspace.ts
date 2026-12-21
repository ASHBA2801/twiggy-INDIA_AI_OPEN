export type WorkspaceType = "CUSTOMER" | "RESTAURANT" | "DELIVERY";

export interface WorkspaceMetadata {
  type: WorkspaceType;
  label: string;
  defaultRoute: string;
}

export interface WorkspaceNavItem {
  label: string;
  href: string;
}

export const WORKSPACES: Record<WorkspaceType, WorkspaceMetadata> = {
  CUSTOMER: { type: "CUSTOMER", label: "Customer", defaultRoute: "/genie" },
  RESTAURANT: { type: "RESTAURANT", label: "Restaurant", defaultRoute: "/restaurant/dashboard" },
  DELIVERY: { type: "DELIVERY", label: "Delivery", defaultRoute: "/delivery/dashboard" },
};

export const WORKSPACE_NAV: Record<WorkspaceType, WorkspaceNavItem[]> = {
  CUSTOMER: [
    { label: "Genie", href: "/genie" },
    { label: "Restaurants", href: "/restaurants" },
    { label: "Cart", href: "/cart" },
    { label: "Orders", href: "/orders" },
    { label: "Profile", href: "/profile" },
  ],
  RESTAURANT: [
    { label: "Dashboard", href: "/restaurant/dashboard" },
    { label: "Menu", href: "/restaurant/menu" },
    { label: "Orders", href: "/restaurant/orders" },
    { label: "Analytics", href: "/restaurant/analytics" },
    { label: "Staff", href: "/restaurant/staff" },
    { label: "Settings", href: "/restaurant/settings" },
  ],
  DELIVERY: [
    { label: "Dashboard", href: "/delivery/dashboard" },
    { label: "Assignments", href: "/delivery/assignments" },
    { label: "Active Delivery", href: "/delivery/active-delivery" },
    { label: "History", href: "/delivery/history" },
    { label: "Earnings", href: "/delivery/earnings" },
  ],
};
