export type AccountType = "CUSTOMER" | "RESTAURANT" | "DELIVERY_PARTNER";

export type RestaurantMembershipRole = "OWNER" | "HANDLER";

export interface RestaurantMembership {
  restaurantId: string;
  restaurantName: string;
  role: RestaurantMembershipRole;
  stationLabel: string;
  isOpen: boolean;
}

/** Server-provided identity. The client never sets or modifies accountType. */
export interface AuthUser {
  id: string;
  email: string;
  fullName?: string;
  phone?: string;
  accountType: AccountType;
  restaurantMemberships?: RestaurantMembership[];
}

export interface AuthState {
  user: AuthUser | null;
  token: string | null;
  isAuthenticated: boolean;
  isLoading: boolean;
  login: (email: string, password: string) => Promise<AuthUser>;
  register: (fullName: string, email: string, password: string, phone?: string) => Promise<void>;
  logout: () => void;
  refreshUser: () => Promise<void>;
}
