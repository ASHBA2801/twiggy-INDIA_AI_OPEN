import type { NavigationLeg, NavigationStep } from "@/types/delivery";

export type NavigationVoiceEventType =
  | "journey_started"
  | "step_changed"
  | "approaching_destination"
  | "pickup_confirmed"
  | "delivery_completed"
  | "rerouted";

export interface NavigationVoiceEvent {
  type: NavigationVoiceEventType;
  orderId: string;
  leg: NavigationLeg;
  text: string;
  timestamp: string;
}

export function isBrowserTtsSupported(): boolean {
  return typeof window !== "undefined" && "speechSynthesis" in window && typeof SpeechSynthesisUtterance !== "undefined";
}

export function stopNavigationSpeech(): void {
  if (!isBrowserTtsSupported()) return;
  try {
    window.speechSynthesis.cancel();
  } catch {
    // ignore speech engine cancellation errors on restricted browsers
  }
}

export function speakNavigationCue(text: string, enabled: boolean): void {
  if (!enabled || !text.trim() || !isBrowserTtsSupported()) return;
  try {
    window.speechSynthesis.cancel();
    const utterance = new SpeechSynthesisUtterance(text.trim());
    utterance.rate = 1.02;
    utterance.pitch = 1.0;
    utterance.lang = "en-IN";
    window.speechSynthesis.speak(utterance);
  } catch {
    // safe no-op if browser blocks autoplay speech synthesis
  }
}

export function formatDistanceMeters(meters: number): string {
  const safe = Math.max(0, Math.round(meters));
  if (safe >= 1000) {
    return `${(safe / 1000).toFixed(safe >= 10000 ? 0 : 1)} km`;
  }
  return `${safe} m`;
}

export function buildStepVoiceAnnouncement(step: NavigationStep, leg: NavigationLeg): string {
  if (step.maneuver === "ARRIVE") {
    return leg === "PICKUP"
      ? `${step.instruction}. Scan the pickup QR code when ready.`
      : `${step.instruction}. Hand over the order and complete delivery.`;
  }
  const dist = step.distance_meters > 0 ? `In ${formatDistanceMeters(step.distance_meters)}, ` : "";
  return `${dist}${step.instruction}`;
}

export function buildGoogleMapsExternalUrl(
  originLat: number,
  originLng: number,
  destLat: number,
  destLng: number,
): string {
  const origin = `${originLat.toFixed(6)},${originLng.toFixed(6)}`;
  const destination = `${destLat.toFixed(6)},${destLng.toFixed(6)}`;
  return `https://www.google.com/maps/dir/?api=1&origin=${encodeURIComponent(origin)}&destination=${encodeURIComponent(destination)}&travelmode=driving`;
}

export function haversineMeters(lat1: number, lng1: number, lat2: number, lng2: number): number {
  const r = 6371000;
  const toRad = (deg: number) => (deg * Math.PI) / 180;
  const dLat = toRad(lat2 - lat1);
  const dLng = toRad(lng2 - lng1);
  const a =
    Math.sin(dLat / 2) ** 2 +
    Math.cos(toRad(lat1)) * Math.cos(toRad(lat2)) * Math.sin(dLng / 2) ** 2;
  return 2 * r * Math.atan2(Math.sqrt(a), Math.sqrt(Math.max(0, 1 - a)));
}

export function computeBearingDegrees(lat1: number, lng1: number, lat2: number, lng2: number): number {
  const toRad = (deg: number) => (deg * Math.PI) / 180;
  const p1 = toRad(lat1);
  const p2 = toRad(lat2);
  const dLng = toRad(lng2 - lng1);
  const y = Math.sin(dLng) * Math.cos(p2);
  const x = Math.cos(p1) * Math.sin(p2) - Math.sin(p1) * Math.cos(p2) * Math.cos(dLng);
  return ((Math.atan2(y, x) * 180) / Math.PI + 360) % 360;
}
