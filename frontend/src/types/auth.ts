export type AccountType = "CUSTOMER" | "RESTAURANT" | "DELIVERY_PARTNER";

export type RestaurantMembershipRole = "OWNER" | "HANDLER";

export interface RestaurantMembership {
  restaurantId: string;
  role: RestaurantMembershipRole;
}

/** Server-provided identity. The client never sets or modifies accountType. */
export interface AuthUser {
  id: string;
  email: string;
  accountType: AccountType;
}

export interface AuthState {
  user: AuthUser | null;
  isAuthenticated: boolean;
  isLoading: boolean;
}
