export type AccountType =
  | "CUSTOMER"
  | "RESTAURANT"
  | "DELIVERY_PARTNER"
  | "CUSTOMER_RELATIONSHIP_AGENT"
  | "CUSTOMER_RELATIONSHIP_MANAGER";

export type RestaurantMembershipRole = "OWNER" | "HANDLER";

export type AuthProviderKind = "PASSWORD" | "GOOGLE" | "HYBRID";

export interface RestaurantMembership {
  restaurantId: string;
  restaurantName: string;
  role: RestaurantMembershipRole;
  stationLabel: string;
  isOpen: boolean;
}

export interface SessionInfo {
  sessionId: string;
  authMethod: "PASSWORD" | "GOOGLE";
  deviceLabel: string;
  ipAddress: string;
  createdAt: string;
  lastActivityAt: string;
  expiresAt: string;
  idleExpiresAt: string;
  expiresInSeconds: number;
  idleExpiresInSeconds: number;
  idleTimeoutSeconds: number;
  isActive: boolean;
  isCurrent: boolean;
}

export interface AuthProvidersConfig {
  passwordEnabled: boolean;
  googleEnabled: boolean;
  googleClientId: string | null;
  googleOauthRedirectEnabled: boolean;
  demoCredentialsEnabled?: boolean;
  sessionTtlSeconds: number;
  idleTimeoutSeconds: number;
}

/** Server-provided identity. The client never sets or modifies accountType. */
export interface AuthUser {
  id: string;
  email: string;
  fullName?: string;
  phone?: string;
  accountType: AccountType;
  authProvider?: AuthProviderKind;
  avatarUrl?: string;
  emailVerified?: boolean;
  restaurantMemberships?: RestaurantMembership[];
}

export interface DeliveryPartnerRegisterInput {
  fullName: string;
  email: string;
  phone: string;
  password: string;
  displayName?: string;
  vehicleLabel: string;
}

export interface RestaurantOwnerRegisterInput {
  fullName: string;
  email: string;
  phone: string;
  password: string;
  restaurantName: string;
  locality: string;
  cuisineTags?: string[];
  fssaiLicense?: string;
  costForTwo?: number;
  isPureVeg?: boolean;
}

export interface AuthState {
  user: AuthUser | null;
  token: string | null;
  session: SessionInfo | null;
  isAuthenticated: boolean;
  isLoading: boolean;
  sessionWarningSeconds: number | null;
  sessionNotice: string | null;
  clearSessionNotice: () => void;
  login: (email: string, password: string) => Promise<AuthUser>;
  loginWithGoogle: (credential: string) => Promise<AuthUser>;
  exchangeGoogleCode: (code: string) => Promise<AuthUser>;
  register: (fullName: string, email: string, password: string, phone?: string) => Promise<AuthUser>;
  registerDeliveryPartner: (input: DeliveryPartnerRegisterInput) => Promise<AuthUser>;
  registerRestaurantOwner: (input: RestaurantOwnerRegisterInput) => Promise<AuthUser>;
  refreshSession: () => Promise<SessionInfo | null>;
  logout: (options?: { reason?: string; skipServerCall?: boolean }) => Promise<void>;
  logoutAll: (keepCurrent?: boolean) => Promise<number>;
  refreshUser: () => Promise<void>;
}
