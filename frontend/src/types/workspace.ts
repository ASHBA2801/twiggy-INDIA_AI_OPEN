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
  CUSTOMER: { type: "CUSTOMER", label: "Customer", defaultRoute: "/restaurants" },
  RESTAURANT: { type: "RESTAURANT", label: "Restaurant", defaultRoute: "/restaurant/dashboard" },
  DELIVERY: { type: "DELIVERY", label: "Delivery", defaultRoute: "/delivery/dashboard" },
};

export const WORKSPACE_NAV: Record<WorkspaceType, WorkspaceNavItem[]> = {
  CUSTOMER: [
    { label: "Restaurants", href: "/restaurants" },
    { label: "Orders", href: "/orders" },
    { label: "Cart", href: "/cart" },
    { label: "Profile", href: "/profile" },
    { label: "Genie", href: "/genie" },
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
