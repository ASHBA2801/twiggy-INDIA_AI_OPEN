"use client";

import { useEffect, useState } from "react";
import { useAuth } from "@/hooks/use-auth";
import { ApiError, apiFetch } from "@/lib/api";

type Access = "allowed" | "denied" | "error" | "checking" | "signed-out";

export function useAdminAccess() {
  const { token, user, isLoading } = useAuth();
  const [attempt, setAttempt] = useState(0);
  const [result, setResult] = useState<{
    token: string;
    attempt: number;
    access: Access;
  } | null>(null);
  const signedIn = !isLoading && Boolean(user);

  useEffect(() => {
    if (!signedIn || !token) return;
    const controller = new AbortController();
    apiFetch<{ is_admin: boolean }>("/api/admin/access", {
      token,
      cache: "no-store",
      signal: controller.signal,
    }).then(
      (response) => {
        if (!controller.signal.aborted) {
          setResult({ token, attempt, access: response?.is_admin === true ? "allowed" : "denied" });
        }
      },
      (error: unknown) => {
        if (!controller.signal.aborted) {
          const access = error instanceof ApiError && [401, 403].includes(error.status) ? "denied" : "error";
          setResult({ token, attempt, access });
        }
      },
    );
    return () => controller.abort();
  }, [signedIn, token, attempt]);

  let access: Access = "checking";
  if (!isLoading && (!user || !token)) access = "signed-out";
  else if (signedIn && result?.token === token && result?.attempt === attempt) access = result.access;

  return { access, token, retry: () => setAttempt((current) => current + 1) };
}
