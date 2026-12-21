"use client";

import {
  createContext,
  useCallback,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { apiFetch, getStoredToken, setStoredToken } from "@/lib/api";
import type { AccountType, AuthState, AuthUser } from "@/types/auth";

interface ServerUserDto {
  id: string;
  email: string;
  full_name?: string;
  phone?: string;
  account_type: AccountType;
}

interface AuthResponseDto {
  access_token: string;
  token_type: string;
  user: ServerUserDto;
}

const mapUser = (dto: ServerUserDto): AuthUser => ({
  id: dto.id,
  email: dto.email,
  fullName: dto.full_name ?? "",
  phone: dto.phone ?? "",
  accountType: dto.account_type,
});

export const AuthContext = createContext<AuthState>({
  user: null,
  token: null,
  isAuthenticated: false,
  isLoading: true,
  login: async () => {},
  register: async () => {},
  logout: () => {},
  refreshUser: async () => {},
});

/**
 * Real server-verified authentication state.
 * Fails closed to unauthenticated when no valid token exists.
 * Never exposes any client-side method to change accountType.
 */
export function AuthProvider({
  children,
  initialUser = null,
}: {
  children: ReactNode;
  initialUser?: AuthUser | null;
}) {
  const [user, setUser] = useState<AuthUser | null>(initialUser);
  const [token, setToken] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState<boolean>(initialUser === null);

  const refreshUser = useCallback(async () => {
    const stored = getStoredToken();
    if (!stored) {
      setUser(null);
      setToken(null);
      setIsLoading(false);
      return;
    }
    try {
      const dto = await apiFetch<ServerUserDto>("/api/auth/me", { token: stored });
      setToken(stored);
      setUser(mapUser(dto));
    } catch {
      setStoredToken(null);
      setToken(null);
      setUser(null);
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    if (initialUser !== null) {
      setIsLoading(false);
      return;
    }
    void refreshUser();
  }, [initialUser, refreshUser]);

  const login = useCallback(async (email: string, password: string) => {
    const res = await apiFetch<AuthResponseDto>("/api/auth/login", {
      method: "POST",
      token: null,
      body: JSON.stringify({ email, password }),
    });
    setStoredToken(res.access_token);
    setToken(res.access_token);
    setUser(mapUser(res.user));
  }, []);

  const register = useCallback(
    async (fullName: string, email: string, password: string, phone = "") => {
      const res = await apiFetch<AuthResponseDto>("/api/auth/register", {
        method: "POST",
        token: null,
        body: JSON.stringify({ full_name: fullName, email, password, phone }),
      });
      setStoredToken(res.access_token);
      setToken(res.access_token);
      setUser(mapUser(res.user));
    },
    [],
  );

  const logout = useCallback(() => {
    setStoredToken(null);
    setToken(null);
    setUser(null);
  }, []);

  const value = useMemo<AuthState>(
    () => ({
      user,
      token,
      isAuthenticated: user !== null,
      isLoading,
      login,
      register,
      logout,
      refreshUser,
    }),
    [user, token, isLoading, login, register, logout, refreshUser],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
