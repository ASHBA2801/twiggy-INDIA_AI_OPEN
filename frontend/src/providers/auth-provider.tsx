"use client";

import { createContext, useMemo, type ReactNode } from "react";
import type { AuthState, AuthUser } from "@/types/auth";

export const AuthContext = createContext<AuthState>({
  user: null,
  isAuthenticated: false,
  isLoading: false,
});

/**
 * Scaffolding: no login exists yet, so the default state is unauthenticated (fail closed).
 * `initialUser` is for future server-side session hydration or tests only.
 * There is intentionally no client-side API to change a user's account type.
 */
export function AuthProvider({
  children,
  initialUser = null,
}: {
  children: ReactNode;
  initialUser?: AuthUser | null;
}) {
  const value = useMemo<AuthState>(
    () => ({ user: initialUser, isAuthenticated: initialUser !== null, isLoading: false }),
    [initialUser],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
