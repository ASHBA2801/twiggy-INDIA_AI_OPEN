export const TOKEN_STORAGE_KEY = "twiggy:access_token";

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

export function getStoredToken(): string | null {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem(TOKEN_STORAGE_KEY);
}

export function setStoredToken(token: string | null): void {
  if (typeof window === "undefined") return;
  if (token) window.localStorage.setItem(TOKEN_STORAGE_KEY, token);
  else window.localStorage.removeItem(TOKEN_STORAGE_KEY);
}

export async function apiFetch<T>(
  path: string,
  options: RequestInit & { token?: string | null } = {},
): Promise<T> {
  const { token, headers, ...rest } = options;
  const resolvedToken = token !== undefined ? token : getStoredToken();
  const res = await fetch(path, {
    ...rest,
    headers: {
      "Content-Type": "application/json",
      ...(resolvedToken ? { Authorization: `Bearer ${resolvedToken}` } : {}),
      ...(headers ?? {}),
    },
  });

  if (res.status === 204) return undefined as T;

  const isJson = (res.headers.get("content-type") ?? "").includes("application/json");
  const body = isJson ? await res.json() : null;

  if (!res.ok) {
    const detail =
      body && typeof body === "object" && "detail" in body
        ? String((body as { detail: unknown }).detail)
        : `Request failed (${res.status})`;
    throw new ApiError(res.status, detail);
  }
  return body as T;
}

export function getOrderWebSocketUrl(orderId: string, token: string): string {
  const configured = process.env.NEXT_PUBLIC_BACKEND_WS_URL;
  if (configured) {
    return `${configured.replace(/\/$/, "")}/api/customer/orders/${orderId}/ws?token=${encodeURIComponent(token)}`;
  }
  if (typeof window === "undefined") {
    return `ws://127.0.0.1:8000/api/customer/orders/${orderId}/ws?token=${encodeURIComponent(token)}`;
  }
  const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
  const host = window.location.hostname || "127.0.0.1";
  return `${proto}//${host}:8000/api/customer/orders/${orderId}/ws?token=${encodeURIComponent(token)}`;
}

export function getDeliveryLocationWebSocketUrl(token: string): string {
  const configured = process.env.NEXT_PUBLIC_BACKEND_WS_URL;
  if (configured) {
    return `${configured.replace(/\/$/, "")}/api/delivery/location/ws?token=${encodeURIComponent(token)}`;
  }
  if (typeof window === "undefined") {
    return `ws://127.0.0.1:8000/api/delivery/location/ws?token=${encodeURIComponent(token)}`;
  }
  const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
  const host = window.location.hostname || "127.0.0.1";
  return `${proto}//${host}:8000/api/delivery/location/ws?token=${encodeURIComponent(token)}`;
}
