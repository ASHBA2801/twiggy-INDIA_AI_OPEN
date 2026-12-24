export interface GoogleMapsLatLng {
  lat: number;
  lng: number;
}

export interface GoogleMapsGlobal {
  maps: {
    Map: new (el: HTMLElement, opts: Record<string, unknown>) => {
      fitBounds: (bounds: unknown, padding?: number | Record<string, number>) => void;
      panTo: (pos: GoogleMapsLatLng) => void;
      setCenter: (pos: GoogleMapsLatLng) => void;
      setZoom: (zoom: number) => void;
      addListener: (event: string, handler: () => void) => unknown;
    };
    Marker: new (opts: Record<string, unknown>) => {
      setPosition: (pos: GoogleMapsLatLng) => void;
      setMap: (map: unknown) => void;
      setIcon: (icon: unknown) => void;
    };
    Polyline: new (opts: Record<string, unknown>) => {
      setMap: (map: unknown) => void;
    };
    LatLngBounds: new () => { extend: (pos: GoogleMapsLatLng) => void };
    SymbolPath: { CIRCLE: unknown; FORWARD_CLOSED_ARROW: unknown };
    event?: {
      removeListener: (handle: unknown) => void;
    };
  };
}

declare global {
  interface Window {
    google?: GoogleMapsGlobal;
    gm_authFailure?: () => void;
  }
}

export type GoogleMapsLoadState = "unconfigured" | "loading" | "ready" | "error";

let authFailed = false;
const listeners = new Set<() => void>();

function notifyListeners() {
  listeners.forEach((cb) => cb());
}

export function loadGoogleMapsSdk(
  apiKey: string | undefined,
  onStateChange: (state: GoogleMapsLoadState) => void,
): () => void {
  const key = apiKey?.trim() ?? "";
  if (!key) {
    onStateChange("unconfigured");
    return () => {};
  }
  if (authFailed) {
    onStateChange("error");
    return () => {};
  }
  if (typeof window === "undefined") {
    return () => {};
  }

  const sync = () => {
    if (authFailed) {
      onStateChange("error");
    } else if (window.google?.maps) {
      onStateChange("ready");
    } else {
      onStateChange("loading");
    }
  };

  listeners.add(sync);

  const prevAuthFailure = window.gm_authFailure;
  window.gm_authFailure = () => {
    authFailed = true;
    prevAuthFailure?.();
    notifyListeners();
  };

  if (window.google?.maps) {
    onStateChange("ready");
    return () => {
      listeners.delete(sync);
    };
  }

  onStateChange("loading");
  const existing = document.getElementById("google-maps-sdk") as HTMLScriptElement | null;
  if (existing) {
    const onLoad = () => notifyListeners();
    const onError = () => {
      authFailed = true;
      notifyListeners();
    };
    existing.addEventListener("load", onLoad);
    existing.addEventListener("error", onError);
    return () => {
      listeners.delete(sync);
      existing.removeEventListener("load", onLoad);
      existing.removeEventListener("error", onError);
    };
  }

  const script = document.createElement("script");
  script.id = "google-maps-sdk";
  script.src = `https://maps.googleapis.com/maps/api/js?key=${encodeURIComponent(key)}`;
  script.async = true;
  script.onload = () => notifyListeners();
  script.onerror = () => {
    authFailed = true;
    notifyListeners();
  };
  document.head.appendChild(script);

  return () => {
    listeners.delete(sync);
  };
}
