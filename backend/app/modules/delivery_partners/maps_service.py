"""Google Maps Platform SDK backend integration & urban routing fallback.

Supports:
- Directions API (`/maps/api/directions/json`) with encoded polyline decoding
- Distance Matrix API (`/maps/api/distancematrix/json`) for multi-partner proximity ranking
- Deterministic urban Haversine road-model fallback when `GOOGLE_MAPS_API_KEY` is unset,
  offline, or `TWIGGY_DISABLE_ONLINE_MAPS=1`
- Multi-order batch proximity (2-3 km) & delivery-time SLA evaluation
"""

from __future__ import annotations

import itertools
import math
import os
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

import httpx

from app.core.config import settings

GOOGLE_ROUTES_COMPUTE_URL = "https://routes.googleapis.com/directions/v2:computeRoutes"
GOOGLE_ROUTES_MATRIX_URL = "https://routes.googleapis.com/distanceMatrix/v2:computeRouteMatrix"
GOOGLE_DIRECTIONS_URL = "https://maps.googleapis.com/maps/api/directions/json"
GOOGLE_DISTANCE_MATRIX_URL = "https://maps.googleapis.com/maps/api/distancematrix/json"

_ROUTE_CACHE: dict[tuple[Any, ...], "RouteEstimate"] = {}
_NAV_ROUTE_CACHE: dict[tuple[Any, ...], "NavigationRoute"] = {}
_HTML_TAG_RE = re.compile(r"<[^>]+>")


def _strip_html_tags(raw: str) -> str:
    """Strip inline HTML markup from legacy Google Directions instructions."""
    cleaned = _HTML_TAG_RE.sub(" ", raw or "")
    return re.sub(r"\s+", " ", cleaned).strip()


def _compass_heading(lat1: float, lng1: float, lat2: float, lng2: float) -> tuple[float, str]:
    """Return (bearing_deg, cardinal_name) from point 1 to point 2."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lng2 - lng1)
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    bearing = (math.degrees(math.atan2(y, x)) + 360.0) % 360.0
    directions = [
        "north",
        "northeast",
        "east",
        "southeast",
        "south",
        "southwest",
        "west",
        "northwest",
    ]
    idx = int(((bearing + 22.5) % 360.0) // 45.0)
    return round(bearing, 1), directions[idx]


@dataclass(frozen=True)
class NavigationStep:
    instruction: str
    maneuver: str
    distance_meters: int
    duration_seconds: int
    start_lat: float
    start_lng: float
    end_lat: float
    end_lng: float


@dataclass(frozen=True)
class NavigationRoute:
    distance_km: float
    duration_mins: int
    polyline: list[dict[str, float]]
    steps: list[NavigationStep]
    source: str  # "google_maps_sdk" | "haversine_road_estimator"


def _parse_google_duration_seconds(raw: Any) -> int:
    """Parse Routes API duration strings like '1234s' or '123.4s' into integer seconds."""
    if raw is None:
        return 0
    if isinstance(raw, (int, float)):
        return max(0, int(round(raw)))
    text = str(raw).strip().rstrip("s")
    try:
        return max(0, int(round(float(text))))
    except ValueError:
        return 0


@dataclass(frozen=True)
class RouteEstimate:
    distance_km: float
    duration_mins: int
    polyline: list[dict[str, float]]
    source: str  # "google_maps_sdk" | "haversine_road_estimator"


@dataclass(frozen=True)
class OrderRoutePoint:
    order_id: str
    restaurant_lat: float
    restaurant_lng: float
    customer_lat: float
    customer_lng: float
    status: str  # CONFIRMED..ON_THE_WAY
    placed_at: str
    estimated_delivery_mins: int = 28


@dataclass(frozen=True)
class BatchRouteEvaluation:
    eligible: bool
    reason: str
    pickup_distance_km: float
    drop_distance_km: float
    added_delay_mins: float
    projected_eta_mins: int
    promised_sla_mins: int
    route_polyline: list[dict[str, float]]
    map_source: str


def _get_api_key() -> str:
    return (
        os.getenv("GOOGLE_MAPS_API_KEY")
        or os.getenv("NEXT_PUBLIC_GOOGLE_MAPS_API_KEY")
        or settings.google_maps_api_key
        or ""
    ).strip()


def maps_sdk_configured() -> bool:
    """True when a Google Maps API key is present and online calls are not disabled."""
    if os.getenv("TWIGGY_DISABLE_ONLINE_MAPS") == "1":
        return False
    return bool(_get_api_key())


def haversine_distance_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1 - a)))


def decode_google_polyline(encoded: str) -> list[dict[str, float]]:
    """Decode a Google Maps encoded polyline string into lat/lng dicts."""
    points: list[dict[str, float]] = []
    index = 0
    lat = 0
    lng = 0
    length = len(encoded)

    while index < length:
        shift = 0
        result = 0
        while index < length:
            b = ord(encoded[index]) - 63
            index += 1
            result |= (b & 0x1F) << shift
            shift += 5
            if b < 0x20:
                break
        dlat = ~(result >> 1) if (result & 1) else (result >> 1)
        lat += dlat

        shift = 0
        result = 0
        while index < length:
            b = ord(encoded[index]) - 63
            index += 1
            result |= (b & 0x1F) << shift
            shift += 5
            if b < 0x20:
                break
        dlng = ~(result >> 1) if (result & 1) else (result >> 1)
        lng += dlng

        points.append({"lat": round(lat / 1e5, 6), "lng": round(lng / 1e5, 6)})

    return points


def _build_curved_polyline(
    origin_lat: float,
    origin_lng: float,
    dest_lat: float,
    dest_lng: float,
    steps: int = 8,
) -> list[dict[str, float]]:
    pts: list[dict[str, float]] = []
    for i in range(steps + 1):
        t = i / steps
        bend = 0.0014 * (4 * t * (1 - t))
        pts.append(
            {
                "lat": round(origin_lat + (dest_lat - origin_lat) * t + bend, 6),
                "lng": round(origin_lng + (dest_lng - origin_lng) * t - bend * 0.7, 6),
            }
        )
    return pts


def _urban_road_leg(lat1: float, lng1: float, lat2: float, lng2: float) -> tuple[float, int]:
    straight_km = haversine_distance_km(lat1, lng1, lat2, lng2)
    road_km = round(straight_km * 1.26, 2)
    mins = max(2, round((road_km / 24.0) * 60)) if road_km > 0.05 else 1
    return road_km, mins


def _fetch_google_routes_v2(
    origin_lat: float,
    origin_lng: float,
    dest_lat: float,
    dest_lng: float,
    api_key: str,
    waypoints: list[tuple[float, float]] | None = None,
) -> RouteEstimate | None:
    """Query Google Routes API v2 (`computeRoutes`) for real road directions."""
    body: dict[str, Any] = {
        "origin": {"location": {"latLng": {"latitude": origin_lat, "longitude": origin_lng}}},
        "destination": {"location": {"latLng": {"latitude": dest_lat, "longitude": dest_lng}}},
        "travelMode": "DRIVE",
        "routingPreference": "TRAFFIC_AWARE",
        "polylineQuality": "OVERVIEW",
    }
    if waypoints:
        body["intermediates"] = [
            {"location": {"latLng": {"latitude": w[0], "longitude": w[1]}}}
            for w in waypoints
        ]
    headers = {
        "X-Goog-Api-Key": api_key,
        "X-Goog-FieldMask": "routes.duration,routes.distanceMeters,routes.polyline.encodedPolyline",
        "Content-Type": "application/json",
    }
    try:
        with httpx.Client(timeout=4.0) as client:
            resp = client.post(GOOGLE_ROUTES_COMPUTE_URL, json=body, headers=headers)
            if resp.status_code != 200:
                return None
            data = resp.json()
    except Exception:
        return None

    routes = data.get("routes")
    if not isinstance(routes, list) or not routes:
        return None
    route = routes[0]
    total_m = int(route.get("distanceMeters", 0) or 0)
    total_s = _parse_google_duration_seconds(route.get("duration"))
    dist_km = round(total_m / 1000.0, 2)
    dur_mins = max(1, round(total_s / 60.0))
    encoded = str(route.get("polyline", {}).get("encodedPolyline", "") or "")
    polyline = decode_google_polyline(encoded) if encoded else _build_curved_polyline(
        origin_lat, origin_lng, dest_lat, dest_lng
    )
    return RouteEstimate(
        distance_km=dist_km,
        duration_mins=dur_mins,
        polyline=polyline,
        source="google_maps_sdk",
    )


def fetch_google_directions_route(
    origin_lat: float,
    origin_lng: float,
    dest_lat: float,
    dest_lng: float,
    waypoints: list[tuple[float, float]] | None = None,
) -> RouteEstimate | None:
    """Query Google Routes API v2 first, then legacy Directions API if available."""
    if not maps_sdk_configured():
        return None
    api_key = _get_api_key()
    wp_key = tuple((round(w[0], 4), round(w[1], 4)) for w in (waypoints or []))
    cache_key = (round(origin_lat, 4), round(origin_lng, 4), round(dest_lat, 4), round(dest_lng, 4), wp_key)
    if cache_key in _ROUTE_CACHE:
        return _ROUTE_CACHE[cache_key]

    v2_estimate = _fetch_google_routes_v2(
        origin_lat, origin_lng, dest_lat, dest_lng, api_key, waypoints=waypoints
    )
    if v2_estimate is not None:
        _ROUTE_CACHE[cache_key] = v2_estimate
        return v2_estimate

    params: dict[str, str] = {
        "origin": f"{origin_lat},{origin_lng}",
        "destination": f"{dest_lat},{dest_lng}",
        "mode": "driving",
        "key": api_key,
    }
    if waypoints:
        params["waypoints"] = "|".join(f"{w[0]},{w[1]}" for w in waypoints)

    try:
        with httpx.Client(timeout=3.5) as client:
            resp = client.get(GOOGLE_DIRECTIONS_URL, params=params)
            resp.raise_for_status()
            data = resp.json()
    except Exception:
        return None

    if data.get("status") != "OK" or not data.get("routes"):
        return None

    route = data["routes"][0]
    legs = route.get("legs", [])
    total_m = sum(int(leg.get("distance", {}).get("value", 0)) for leg in legs)
    total_s = sum(int(leg.get("duration", {}).get("value", 0)) for leg in legs)
    dist_km = round(total_m / 1000.0, 2)
    dur_mins = max(1, round(total_s / 60.0))

    encoded = route.get("overview_polyline", {}).get("points", "")
    polyline = decode_google_polyline(encoded) if encoded else _build_curved_polyline(
        origin_lat, origin_lng, dest_lat, dest_lng
    )
    estimate = RouteEstimate(
        distance_km=dist_km,
        duration_mins=dur_mins,
        polyline=polyline,
        source="google_maps_sdk",
    )
    _ROUTE_CACHE[cache_key] = estimate
    return estimate


def _fetch_google_route_matrix_v2(
    origins: list[tuple[float, float]],
    destinations: list[tuple[float, float]],
    api_key: str,
) -> list[list[tuple[float, int]]] | None:
    """Query Google Routes API v2 (`computeRouteMatrix`) for driving distances/ETAs."""
    body = {
        "origins": [
            {"waypoint": {"location": {"latLng": {"latitude": lat, "longitude": lng}}}}
            for lat, lng in origins
        ],
        "destinations": [
            {"waypoint": {"location": {"latLng": {"latitude": lat, "longitude": lng}}}}
            for lat, lng in destinations
        ],
        "travelMode": "DRIVE",
        "routingPreference": "TRAFFIC_AWARE",
    }
    headers = {
        "X-Goog-Api-Key": api_key,
        "X-Goog-FieldMask": "originIndex,destinationIndex,duration,distanceMeters,condition",
        "Content-Type": "application/json",
    }
    try:
        with httpx.Client(timeout=4.0) as client:
            resp = client.post(GOOGLE_ROUTES_MATRIX_URL, json=body, headers=headers)
            if resp.status_code != 200:
                return None
            data = resp.json()
    except Exception:
        return None

    if not isinstance(data, list) or not data:
        return None

    matrix: list[list[tuple[float, int]]] = [
        [(999.0, 999) for _ in destinations] for _ in origins
    ]
    for elem in data:
        oi = int(elem.get("originIndex", 0))
        di = int(elem.get("destinationIndex", 0))
        if not (0 <= oi < len(origins) and 0 <= di < len(destinations)):
            continue
        if elem.get("condition") and elem.get("condition") != "ROUTE_EXISTS":
            continue
        d_km = round(int(elem.get("distanceMeters", 0) or 0) / 1000.0, 2)
        d_min = max(1, round(_parse_google_duration_seconds(elem.get("duration")) / 60.0))
        matrix[oi][di] = (d_km, d_min)
    return matrix


def fetch_google_distance_matrix(
    origins: list[tuple[float, float]],
    destinations: list[tuple[float, float]],
) -> list[list[tuple[float, int]]] | None:
    """Query Google Routes API v2 matrix first, then legacy Distance Matrix API."""
    if not maps_sdk_configured() or not origins or not destinations:
        return None
    api_key = _get_api_key()
    v2_matrix = _fetch_google_route_matrix_v2(origins, destinations, api_key)
    if v2_matrix is not None:
        return v2_matrix

    params = {
        "origins": "|".join(f"{lat},{lng}" for lat, lng in origins),
        "destinations": "|".join(f"{lat},{lng}" for lat, lng in destinations),
        "mode": "driving",
        "key": api_key,
    }
    try:
        with httpx.Client(timeout=3.5) as client:
            resp = client.get(GOOGLE_DISTANCE_MATRIX_URL, params=params)
            resp.raise_for_status()
            data = resp.json()
    except Exception:
        return None

    if data.get("status") != "OK":
        return None

    rows_out: list[list[tuple[float, int]]] = []
    for row in data.get("rows", []):
        elems_out: list[tuple[float, int]] = []
        for el in row.get("elements", []):
            if el.get("status") != "OK":
                elems_out.append((999.0, 999))
            else:
                d_km = round(int(el.get("distance", {}).get("value", 0)) / 1000.0, 2)
                d_min = max(1, round(int(el.get("duration", {}).get("value", 0)) / 60.0))
                elems_out.append((d_km, d_min))
        rows_out.append(elems_out)
    return rows_out


def estimate_route(
    origin_lat: float,
    origin_lng: float,
    dest_lat: float,
    dest_lng: float,
    waypoints: list[tuple[float, float]] | None = None,
) -> RouteEstimate:
    """Estimate driving route using Google Maps SDK when available, else urban road model."""
    online = fetch_google_directions_route(
        origin_lat, origin_lng, dest_lat, dest_lng, waypoints=waypoints
    )
    if online is not None:
        return online

    stops = [(origin_lat, origin_lng), *(waypoints or []), (dest_lat, dest_lng)]
    total_km = 0.0
    total_mins = 0
    polyline: list[dict[str, float]] = []
    for i in range(len(stops) - 1):
        a, b = stops[i], stops[i + 1]
        leg_km, leg_mins = _urban_road_leg(a[0], a[1], b[0], b[1])
        total_km += leg_km
        total_mins += leg_mins
        seg = _build_curved_polyline(a[0], a[1], b[0], b[1], steps=6)
        if polyline:
            seg = seg[1:]
        polyline.extend(seg)

    return RouteEstimate(
        distance_km=round(total_km, 2),
        duration_mins=max(1, total_mins),
        polyline=polyline,
        source="haversine_road_estimator",
    )


def _build_fallback_navigation_steps(
    origin_lat: float,
    origin_lng: float,
    dest_lat: float,
    dest_lng: float,
    polyline: list[dict[str, float]],
    destination_label: str,
) -> list[NavigationStep]:
    """Break a fallback polyline into 3-5 realistic turn-by-turn steps."""
    pts = polyline if len(polyline) >= 2 else [
        {"lat": origin_lat, "lng": origin_lng},
        {"lat": dest_lat, "lng": dest_lng},
    ]
    max_legs = min(4, len(pts) - 1)
    if max_legs <= 0:
        return [
            NavigationStep(
                instruction=f"Arrive at {destination_label}",
                maneuver="ARRIVE",
                distance_meters=0,
                duration_seconds=0,
                start_lat=origin_lat,
                start_lng=origin_lng,
                end_lat=dest_lat,
                end_lng=dest_lng,
            )
        ]

    # Pick evenly spaced indices from pts
    indices = [round(i * (len(pts) - 1) / max_legs) for i in range(max_legs + 1)]
    dedup_indices: list[int] = []
    for idx in indices:
        if not dedup_indices or idx > dedup_indices[-1]:
            dedup_indices.append(idx)

    steps: list[NavigationStep] = []
    prev_bearing: float | None = None
    for i in range(len(dedup_indices) - 1):
        a = pts[dedup_indices[i]]
        b = pts[dedup_indices[i + 1]]
        leg_km, leg_mins = _urban_road_leg(a["lat"], a["lng"], b["lat"], b["lng"])
        dist_m = max(10, int(round(leg_km * 1000)))
        dur_s = max(15, int(round(leg_mins * 60)))
        bearing, cardinal = _compass_heading(a["lat"], a["lng"], b["lat"], b["lng"])

        if i == 0:
            maneuver = "DEPART"
            instruction = f"Head {cardinal} for {dist_m} m toward {destination_label}"
        else:
            delta = ((bearing - (prev_bearing or bearing)) + 540.0) % 360.0 - 180.0
            if delta > 28:
                maneuver = "TURN_RIGHT"
                instruction = f"Turn right and continue {cardinal} for {dist_m} m"
            elif delta < -28:
                maneuver = "TURN_LEFT"
                instruction = f"Turn left and continue {cardinal} for {dist_m} m"
            else:
                maneuver = "STRAIGHT"
                instruction = f"Continue {cardinal} for {dist_m} m"
        prev_bearing = bearing

        steps.append(
            NavigationStep(
                instruction=instruction,
                maneuver=maneuver,
                distance_meters=dist_m,
                duration_seconds=dur_s,
                start_lat=float(a["lat"]),
                start_lng=float(a["lng"]),
                end_lat=float(b["lat"]),
                end_lng=float(b["lng"]),
            )
        )

    steps.append(
        NavigationStep(
            instruction=f"Arrive at {destination_label}",
            maneuver="ARRIVE",
            distance_meters=0,
            duration_seconds=0,
            start_lat=float(pts[-1]["lat"]),
            start_lng=float(pts[-1]["lng"]),
            end_lat=float(dest_lat),
            end_lng=float(dest_lng),
        )
    )
    return steps


def _fetch_google_routes_v2_navigation(
    origin_lat: float,
    origin_lng: float,
    dest_lat: float,
    dest_lng: float,
    api_key: str,
) -> NavigationRoute | None:
    """Query Google Routes API v2 (`computeRoutes`) with turn-by-turn navigation steps."""
    body: dict[str, Any] = {
        "origin": {"location": {"latLng": {"latitude": origin_lat, "longitude": origin_lng}}},
        "destination": {"location": {"latLng": {"latitude": dest_lat, "longitude": dest_lng}}},
        "travelMode": "DRIVE",
        "routingPreference": "TRAFFIC_AWARE",
        "polylineQuality": "HIGH_QUALITY",
    }
    headers = {
        "X-Goog-Api-Key": api_key,
        "X-Goog-FieldMask": (
            "routes.duration,routes.distanceMeters,routes.polyline.encodedPolyline,"
            "routes.legs.steps.navigationInstruction,routes.legs.steps.distanceMeters,"
            "routes.legs.steps.staticDuration,routes.legs.steps.startLocation,"
            "routes.legs.steps.endLocation"
        ),
        "Content-Type": "application/json",
    }
    try:
        with httpx.Client(timeout=4.5) as client:
            resp = client.post(GOOGLE_ROUTES_COMPUTE_URL, json=body, headers=headers)
            if resp.status_code != 200:
                return None
            data = resp.json()
    except Exception:
        return None

    routes = data.get("routes")
    if not isinstance(routes, list) or not routes:
        return None
    route = routes[0]
    total_m = int(route.get("distanceMeters", 0) or 0)
    total_s = _parse_google_duration_seconds(route.get("duration"))
    dist_km = round(total_m / 1000.0, 2)
    dur_mins = max(1, round(total_s / 60.0))
    encoded = str(route.get("polyline", {}).get("encodedPolyline", "") or "")
    polyline = decode_google_polyline(encoded) if encoded else _build_curved_polyline(
        origin_lat, origin_lng, dest_lat, dest_lng
    )

    steps: list[NavigationStep] = []
    for leg in route.get("legs", []) or []:
        for st in leg.get("steps", []) or []:
            nav_inst = st.get("navigationInstruction") or {}
            text = str(nav_inst.get("instructions") or "").strip()
            maneuver = str(nav_inst.get("maneuver") or "STRAIGHT").strip().upper()
            if not text:
                text = maneuver.replace("_", " ").capitalize()
            s_loc = (st.get("startLocation") or {}).get("latLng") or {}
            e_loc = (st.get("endLocation") or {}).get("latLng") or {}
            steps.append(
                NavigationStep(
                    instruction=text,
                    maneuver=maneuver,
                    distance_meters=max(0, int(st.get("distanceMeters", 0) or 0)),
                    duration_seconds=_parse_google_duration_seconds(st.get("staticDuration")),
                    start_lat=float(s_loc.get("latitude", origin_lat)),
                    start_lng=float(s_loc.get("longitude", origin_lng)),
                    end_lat=float(e_loc.get("latitude", dest_lat)),
                    end_lng=float(e_loc.get("longitude", dest_lng)),
                )
            )
    if not steps:
        steps = _build_fallback_navigation_steps(
            origin_lat, origin_lng, dest_lat, dest_lng, polyline, "Destination"
        )
    return NavigationRoute(
        distance_km=dist_km,
        duration_mins=dur_mins,
        polyline=polyline,
        steps=steps,
        source="google_maps_sdk",
    )


def _fetch_legacy_directions_navigation(
    origin_lat: float,
    origin_lng: float,
    dest_lat: float,
    dest_lng: float,
    api_key: str,
) -> NavigationRoute | None:
    """Query legacy Google Directions API with HTML-stripped turn-by-turn steps."""
    params = {
        "origin": f"{origin_lat},{origin_lng}",
        "destination": f"{dest_lat},{dest_lng}",
        "mode": "driving",
        "key": api_key,
    }
    try:
        with httpx.Client(timeout=4.0) as client:
            resp = client.get(GOOGLE_DIRECTIONS_URL, params=params)
            resp.raise_for_status()
            data = resp.json()
    except Exception:
        return None

    if data.get("status") != "OK" or not data.get("routes"):
        return None

    route = data["routes"][0]
    legs = route.get("legs", []) or []
    total_m = sum(int(leg.get("distance", {}).get("value", 0)) for leg in legs)
    total_s = sum(int(leg.get("duration", {}).get("value", 0)) for leg in legs)
    encoded = route.get("overview_polyline", {}).get("points", "")
    polyline = decode_google_polyline(encoded) if encoded else _build_curved_polyline(
        origin_lat, origin_lng, dest_lat, dest_lng
    )
    steps: list[NavigationStep] = []
    for leg in legs:
        for st in leg.get("steps", []) or []:
            text = _strip_html_tags(str(st.get("html_instructions") or ""))
            maneuver = str(st.get("maneuver") or "STRAIGHT").strip().upper().replace("-", "_")
            if not text:
                text = maneuver.replace("_", " ").capitalize()
            s_loc = st.get("start_location") or {}
            e_loc = st.get("end_location") or {}
            steps.append(
                NavigationStep(
                    instruction=text,
                    maneuver=maneuver,
                    distance_meters=max(0, int((st.get("distance") or {}).get("value", 0))),
                    duration_seconds=max(0, int((st.get("duration") or {}).get("value", 0))),
                    start_lat=float(s_loc.get("lat", origin_lat)),
                    start_lng=float(s_loc.get("lng", origin_lng)),
                    end_lat=float(e_loc.get("lat", dest_lat)),
                    end_lng=float(e_loc.get("lng", dest_lng)),
                )
            )
    if not steps:
        steps = _build_fallback_navigation_steps(
            origin_lat, origin_lng, dest_lat, dest_lng, polyline, "Destination"
        )
    return NavigationRoute(
        distance_km=round(total_m / 1000.0, 2),
        duration_mins=max(1, round(total_s / 60.0)),
        polyline=polyline,
        steps=steps,
        source="google_maps_sdk",
    )


def estimate_navigation_route(
    origin_lat: float,
    origin_lng: float,
    dest_lat: float,
    dest_lng: float,
    *,
    destination_label: str = "Destination",
) -> NavigationRoute:
    """Compute a turn-by-turn navigation route with Google Routes v2 -> legacy -> fallback."""
    cache_key = (
        round(origin_lat, 4),
        round(origin_lng, 4),
        round(dest_lat, 4),
        round(dest_lng, 4),
        destination_label.strip(),
    )
    if cache_key in _NAV_ROUTE_CACHE:
        return _NAV_ROUTE_CACHE[cache_key]

    if maps_sdk_configured():
        api_key = _get_api_key()
        v2_nav = _fetch_google_routes_v2_navigation(
            origin_lat, origin_lng, dest_lat, dest_lng, api_key
        )
        if v2_nav is not None:
            _NAV_ROUTE_CACHE[cache_key] = v2_nav
            return v2_nav
        legacy_nav = _fetch_legacy_directions_navigation(
            origin_lat, origin_lng, dest_lat, dest_lng, api_key
        )
        if legacy_nav is not None:
            _NAV_ROUTE_CACHE[cache_key] = legacy_nav
            return legacy_nav

    leg_km, leg_mins = _urban_road_leg(origin_lat, origin_lng, dest_lat, dest_lng)
    polyline = _build_curved_polyline(origin_lat, origin_lng, dest_lat, dest_lng, steps=8)
    steps = _build_fallback_navigation_steps(
        origin_lat, origin_lng, dest_lat, dest_lng, polyline, destination_label
    )
    fallback = NavigationRoute(
        distance_km=round(leg_km, 2),
        duration_mins=max(1, leg_mins),
        polyline=polyline,
        steps=steps,
        source="haversine_road_estimator",
    )
    _NAV_ROUTE_CACHE[cache_key] = fallback
    return fallback


def rank_partner_distances_to_restaurant(
    partners: list[dict[str, Any]],
    rest_lat: float,
    rest_lng: float,
) -> dict[str, tuple[float, int, str]]:
    """Return {partner_id: (distance_km, eta_mins, source)} using Distance Matrix or fallback."""
    if not partners:
        return {}
    origins = [(float(p["current_lat"]), float(p["current_lng"])) for p in partners]
    matrix = fetch_google_distance_matrix(origins, [(rest_lat, rest_lng)])
    results: dict[str, tuple[float, int, str]] = {}
    if matrix and len(matrix) == len(partners):
        for p, row in zip(partners, matrix):
            if row:
                d_km, d_min = row[0]
                results[str(p["id"])] = (d_km, d_min, "google_maps_sdk")
        if len(results) == len(partners):
            return results

    for p in partners:
        d_km, d_min = _urban_road_leg(
            float(p["current_lat"]), float(p["current_lng"]), rest_lat, rest_lng
        )
        results[str(p["id"])] = (d_km, d_min, "haversine_road_estimator")
    return results


def _remaining_sla_mins(order: OrderRoutePoint, direct_eta_mins: int, now_dt: datetime) -> int:
    try:
        placed = datetime.fromisoformat(order.placed_at.replace("Z", "+00:00"))
        if placed.tzinfo is None:
            placed = placed.replace(tzinfo=timezone.utc)
        elapsed_mins = max(0, (now_dt - placed).total_seconds() / 60.0)
    except Exception:
        elapsed_mins = 0.0
    remaining = int(round(order.estimated_delivery_mins - elapsed_mins))
    return max(direct_eta_mins + 3, remaining)


def evaluate_multi_order_batch(
    partner_lat: float,
    partner_lng: float,
    active_orders: list[OrderRoutePoint],
    candidate_order: OrderRoutePoint,
    *,
    max_range_km: float = 3.0,
    max_batch_orders: int = 3,
    now_dt: datetime | None = None,
) -> BatchRouteEvaluation:
    """Check whether `candidate_order` can be batched with `active_orders`.

    Rules:
    - Total active orders after batching must not exceed `max_batch_orders`.
    - Pickup & dropoff points must be within `max_range_km` (2-3 km range).
    - Adding the order must NOT meaningfully affect existing delivery times
      (`added_delay_mins <= 4.0` and `batched_eta_mins <= remaining_promised_sla_mins`).
    """
    ref_now = now_dt or datetime.now(timezone.utc)

    # First check direct route for candidate
    cand_direct = estimate_route(
        partner_lat,
        partner_lng,
        candidate_order.customer_lat,
        candidate_order.customer_lng,
        waypoints=[(candidate_order.restaurant_lat, candidate_order.restaurant_lng)],
    )
    cand_sla = _remaining_sla_mins(candidate_order, cand_direct.duration_mins, ref_now)

    if len(active_orders) >= max_batch_orders:
        return BatchRouteEvaluation(
            eligible=False,
            reason=f"Maximum batch capacity ({max_batch_orders} orders) reached.",
            pickup_distance_km=999.0,
            drop_distance_km=999.0,
            added_delay_mins=999.0,
            projected_eta_mins=cand_direct.duration_mins,
            promised_sla_mins=cand_sla,
            route_polyline=cand_direct.polyline,
            map_source=cand_direct.source,
        )

    if not active_orders:
        p_dist, _ = _urban_road_leg(
            partner_lat, partner_lng, candidate_order.restaurant_lat, candidate_order.restaurant_lng
        )
        return BatchRouteEvaluation(
            eligible=True,
            reason="Eligible as first order.",
            pickup_distance_km=p_dist,
            drop_distance_km=0.0,
            added_delay_mins=0.0,
            projected_eta_mins=cand_direct.duration_mins,
            promised_sla_mins=cand_sla,
            route_polyline=cand_direct.polyline,
            map_source=cand_direct.source,
        )

    # 1. Check 2-3 km proximity envelope for pickups and dropoffs
    pickup_distances = [
        haversine_distance_km(
            partner_lat, partner_lng, candidate_order.restaurant_lat, candidate_order.restaurant_lng
        )
    ]
    for ao in active_orders:
        if ao.status not in ("PICKED_UP", "ON_THE_WAY"):
            pickup_distances.append(
                haversine_distance_km(
                    ao.restaurant_lat,
                    ao.restaurant_lng,
                    candidate_order.restaurant_lat,
                    candidate_order.restaurant_lng,
                )
            )
    max_pickup_km = round(max(pickup_distances), 2)

    drop_distances = [
        haversine_distance_km(
            ao.customer_lat,
            ao.customer_lng,
            candidate_order.customer_lat,
            candidate_order.customer_lng,
        )
        for ao in active_orders
    ]
    max_drop_km = round(max(drop_distances), 2)

    if max_pickup_km > max_range_km:
        return BatchRouteEvaluation(
            eligible=False,
            reason=f"Pickup restaurant is {max_pickup_km:.2f} km away (exceeds {max_range_km:.1f} km batch range).",
            pickup_distance_km=max_pickup_km,
            drop_distance_km=max_drop_km,
            added_delay_mins=0.0,
            projected_eta_mins=cand_direct.duration_mins,
            promised_sla_mins=cand_sla,
            route_polyline=cand_direct.polyline,
            map_source=cand_direct.source,
        )

    if max_drop_km > max_range_km:
        return BatchRouteEvaluation(
            eligible=False,
            reason=f"Dropoff location is {max_drop_km:.2f} km away from active order drop (exceeds {max_range_km:.1f} km batch range).",
            pickup_distance_km=max_pickup_km,
            drop_distance_km=max_drop_km,
            added_delay_mins=0.0,
            projected_eta_mins=cand_direct.duration_mins,
            promised_sla_mins=cand_sla,
            route_polyline=cand_direct.polyline,
            map_source=cand_direct.source,
        )

    # 2. Evaluate best valid stop sequence respecting pickup -> drop precedence
    all_orders = [*active_orders, candidate_order]
    direct_etas: dict[str, int] = {}
    sla_limits: dict[str, int] = {}
    stops: list[tuple[str, str, float, float]] = []  # (kind, order_id, lat, lng)

    for ord_pt in all_orders:
        already_picked = ord_pt.status in ("PICKED_UP", "ON_THE_WAY")
        if already_picked:
            _, d_min = _urban_road_leg(
                partner_lat, partner_lng, ord_pt.customer_lat, ord_pt.customer_lng
            )
            stops.append(("D", ord_pt.order_id, ord_pt.customer_lat, ord_pt.customer_lng))
        else:
            _, leg1 = _urban_road_leg(
                partner_lat, partner_lng, ord_pt.restaurant_lat, ord_pt.restaurant_lng
            )
            _, leg2 = _urban_road_leg(
                ord_pt.restaurant_lat,
                ord_pt.restaurant_lng,
                ord_pt.customer_lat,
                ord_pt.customer_lng,
            )
            d_min = leg1 + leg2
            stops.append(("P", ord_pt.order_id, ord_pt.restaurant_lat, ord_pt.restaurant_lng))
            stops.append(("D", ord_pt.order_id, ord_pt.customer_lat, ord_pt.customer_lng))
        direct_etas[ord_pt.order_id] = d_min
        sla_limits[ord_pt.order_id] = _remaining_sla_mins(ord_pt, d_min, ref_now)

    best_seq: tuple[tuple[str, str, float, float], ...] | None = None
    best_max_delay = 10**9
    best_cand_eta = cand_direct.duration_mins
    best_total_mins = 10**9
    active_ids = {o.order_id for o in active_orders}

    # With <= 3 orders there are at most 6 stops (6! = 720 perms)
    for perm in itertools.permutations(stops):
        seen_pickups: set[str] = set()
        valid = True
        for kind, oid, _, _ in perm:
            if kind == "P":
                seen_pickups.add(oid)
            else:
                ord_obj = next(o for o in all_orders if o.order_id == oid)
                if ord_obj.status not in ("PICKED_UP", "ON_THE_WAY") and oid not in seen_pickups:
                    valid = False
                    break
        if not valid:
            continue

        cur_lat, cur_lng = partner_lat, partner_lng
        elapsed = 0
        max_active_delay = 0
        sla_breached = False
        cand_eta_here = 0

        for kind, oid, lat, lng in perm:
            _, leg_mins = _urban_road_leg(cur_lat, cur_lng, lat, lng)
            elapsed += leg_mins
            cur_lat, cur_lng = lat, lng
            if kind == "D":
                if oid in active_ids:
                    delay = max(0, elapsed - direct_etas[oid])
                    if delay > max_active_delay:
                        max_active_delay = delay
                    if elapsed > sla_limits[oid]:
                        sla_breached = True
                if oid == candidate_order.order_id:
                    cand_eta_here = elapsed

        score = (sla_breached, max_active_delay, elapsed)
        best_score = (best_seq is None or best_max_delay > 4.0, best_max_delay, best_total_mins)
        if best_seq is None or (not sla_breached and (max_active_delay, elapsed) < (best_max_delay, best_total_mins)) or (
            best_seq is not None and best_max_delay > 4.0 and score < best_score
        ):
            best_seq = perm
            best_max_delay = max_active_delay
            best_cand_eta = cand_eta_here
            best_total_mins = elapsed

    waypoints = [(lat, lng) for _, _, lat, lng in (best_seq[:-1] if best_seq else [])]
    dest = (best_seq[-1][2], best_seq[-1][3]) if best_seq else (
        candidate_order.customer_lat,
        candidate_order.customer_lng,
    )
    route_est = estimate_route(partner_lat, partner_lng, dest[0], dest[1], waypoints=waypoints)

    # Check SLA compliance for every active order in best sequence
    eligible = best_max_delay <= 4.0
    if best_seq:
        cur_lat, cur_lng = partner_lat, partner_lng
        elapsed = 0
        for kind, oid, lat, lng in best_seq:
            _, leg_mins = _urban_road_leg(cur_lat, cur_lng, lat, lng)
            elapsed += leg_mins
            cur_lat, cur_lng = lat, lng
            if kind == "D" and oid in active_ids and elapsed > sla_limits[oid]:
                eligible = False
                break

    reason = (
        f"Within {max_range_km:.1f} km range (+{best_max_delay:.0f} min delay, SLA safe)."
        if eligible
        else f"Batch detour adds +{best_max_delay:.0f} min and would affect existing delivery time."
    )

    return BatchRouteEvaluation(
        eligible=eligible,
        reason=reason,
        pickup_distance_km=max_pickup_km,
        drop_distance_km=max_drop_km,
        added_delay_mins=float(best_max_delay if best_max_delay < 10**8 else 0.0),
        projected_eta_mins=best_cand_eta,
        promised_sla_mins=cand_sla,
        route_polyline=route_est.polyline,
        map_source=route_est.source,
    )
