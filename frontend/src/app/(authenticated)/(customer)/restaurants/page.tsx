"use client";

import { Suspense, useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/hooks/use-auth";
import { useCart } from "@/providers/cart-provider";
import type { RestaurantSummary } from "@/types/customer";
import {
  ClockIcon,
  HeartIcon,
  MapPinIcon,
  SearchIcon,
  StarIcon,
} from "@/components/customer/icons";

function RestaurantsContent() {
  const { token } = useAuth();
  const { selectedAddress, showToast } = useCart();
  const searchParams = useSearchParams();
  const [restaurants, setRestaurants] = useState<RestaurantSummary[]>([]);
  const [availableCuisines, setAvailableCuisines] = useState<string[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [search, setSearch] = useState(() => searchParams.get("search") ?? "");
  const [sortBy, setSortBy] = useState(() => searchParams.get("sort_by") ?? "relevance");
  const [cuisine, setCuisine] = useState(() => searchParams.get("cuisine") ?? "All");
  const [vegOnly, setVegOnly] = useState(() => searchParams.get("veg_only") === "true");
  const [rating45, setRating45] = useState(() => Number(searchParams.get("min_rating") ?? "0") >= 4.5);
  const [fastOnly, setFastOnly] = useState(() => {
    const val = searchParams.get("max_delivery_time");
    return val !== null && Number(val) <= 25;
  });
  const [maxCostForTwo, setMaxCostForTwo] = useState<number | null>(() => {
    const val = searchParams.get("max_cost_for_two");
    const parsed = val ? Number(val) : NaN;
    return Number.isFinite(parsed) && parsed > 0 ? parsed : null;
  });

  // Sync URL query params when navigating from Genie deep links.
  useEffect(() => {
    const qSearch = searchParams.get("search");
    const qSort = searchParams.get("sort_by");
    const qCuisine = searchParams.get("cuisine");
    const qVeg = searchParams.get("veg_only");
    const qRating = searchParams.get("min_rating");
    const qFast = searchParams.get("max_delivery_time");
    const qCost = searchParams.get("max_cost_for_two");

    if (qSearch !== null) setSearch(qSearch);
    if (qSort !== null) setSortBy(qSort);
    if (qCuisine !== null) setCuisine(qCuisine);
    if (qVeg !== null) setVegOnly(qVeg === "true");
    if (qRating !== null) setRating45(Number(qRating) >= 4.5);
    if (qFast !== null) setFastOnly(Number(qFast) <= 25);
    if (qCost !== null) {
      const parsed = Number(qCost);
      setMaxCostForTwo(Number.isFinite(parsed) && parsed > 0 ? parsed : null);
    }
  }, [searchParams]);

  const load = useCallback(async () => {
    if (!token) return;
    setLoading(true);
    setError(null);
    const params = new URLSearchParams({ sort_by: sortBy });
    if (vegOnly) params.set("veg_only", "true");
    if (cuisine !== "All") params.set("cuisine", cuisine);
    if (rating45) params.set("min_rating", "4.5");
    if (fastOnly) params.set("max_delivery_time", "25");
    if (maxCostForTwo !== null) params.set("max_cost_for_two", String(maxCostForTwo));
    if (search.trim()) params.set("search", search.trim());
    if (selectedAddress) {
      params.set("lat", String(selectedAddress.lat));
      params.set("lng", String(selectedAddress.lng));
    }

    try {
      const data = await apiFetch<RestaurantSummary[]>(
        `/api/customer/restaurants?${params.toString()}`,
        {
          token,
          cacheTtlMs: 15_000,
          cacheTags: ["catalog"],
        },
      );
      setRestaurants(data);
      if (data.length > 0) {
        setAvailableCuisines((prev) => {
          const seen = new Set(prev);
          for (const rest of data) {
            for (const tag of rest.cuisine_tags) {
              if (tag && tag.trim()) seen.add(tag.trim());
            }
          }
          return Array.from(seen);
        });
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load restaurants.");
    } finally {
      setLoading(false);
    }
  }, [token, sortBy, vegOnly, cuisine, rating45, fastOnly, maxCostForTwo, search, selectedAddress]);

  useEffect(() => {
    const t = window.setTimeout(() => void load(), 120);
    return () => window.clearTimeout(t);
  }, [load]);

  const toggleFav = async (restaurantId: string) => {
    if (!token) return;
    try {
      await apiFetch("/api/customer/profile", {
        method: "PATCH",
        token,
        body: JSON.stringify({ toggle_favourite_restaurant_id: restaurantId }),
      });
      setRestaurants((prev) =>
        prev.map((r) =>
          r.id === restaurantId ? { ...r, is_favourite: !r.is_favourite } : r,
        ),
      );
      showToast("Updated favourites");
    } catch {
      showToast("Could not update favourites");
    }
  };

  const cuisineChips = useMemo(() => {
    const tags = new Set<string>(["All"]);
    for (const c of availableCuisines) {
      if (c && c.trim()) tags.add(c.trim());
    }
    if (cuisine && cuisine !== "All") tags.add(cuisine);
    return Array.from(tags);
  }, [availableCuisines, cuisine]);

  const under350Active = maxCostForTwo === 350;

  return (
    <div className="page-container">
      <div className="page-head">
        <div>
          <h1>Nearby restaurants</h1>
          <p className="muted-copy" style={{ marginTop: 4, fontSize: 14 }}>
            Delivering to{" "}
            <strong>
              {selectedAddress ? `${selectedAddress.label} · ${selectedAddress.area}` : "Indiranagar"}
            </strong>
          </p>
        </div>
        <span className="num muted-copy" style={{ fontSize: 13 }}>
          {restaurants.length} kitchen{restaurants.length === 1 ? "" : "s"}
        </span>
      </div>

      <div className="search-sort-bar">
        <div className="search-input-wrap">
          <SearchIcon size={17} />
          <input
            type="search"
            className="field-input"
            aria-label="Search restaurants, dishes, or ingredients"
            placeholder="Search restaurants, dishes, or ingredients…"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </div>

        <label htmlFor="sort-restaurants" className="sr-only">
          Sort restaurants
        </label>
        <select
          id="sort-restaurants"
          data-testid="restaurant-sort-select"
          className="field-select sort-select"
          value={sortBy}
          onChange={(e) => setSortBy(e.target.value)}
        >
          <option value="relevance">Sort: Relevance</option>
          <option value="distance">Sort: Nearest Distance</option>
          <option value="rating">Sort: Rating High to Low</option>
          <option value="price_low">Sort: Price Low to High</option>
          <option value="price_high">Sort: Price High to Low</option>
          <option value="delivery_time">Sort: Fastest Delivery</option>
        </select>
      </div>

      <div className="filter-rail" aria-label="Quick filters">
        <button
          type="button"
          className={`chip${vegOnly ? " active" : ""}`}
          onClick={() => setVegOnly((v) => !v)}
        >
          Pure Veg
        </button>
        <button
          type="button"
          className={`chip${rating45 ? " active" : ""}`}
          onClick={() => setRating45((v) => !v)}
        >
          Rating 4.5+
        </button>
        <button
          type="button"
          className={`chip${fastOnly ? " active" : ""}`}
          onClick={() => setFastOnly((v) => !v)}
        >
          Under 25 min
        </button>
        <button
          type="button"
          className={`chip${under350Active ? " active" : ""}`}
          onClick={() => setMaxCostForTwo((v) => (v === 350 ? null : 350))}
        >
          Under ₹350
        </button>
        {maxCostForTwo !== null && maxCostForTwo !== 350 && (
          <button
            type="button"
            className="chip active"
            onClick={() => setMaxCostForTwo(null)}
          >
            Under ₹{maxCostForTwo} ×
          </button>
        )}
        {cuisineChips.map((tag) => (
          <button
            key={tag}
            type="button"
            className={`chip${cuisine === tag ? " active" : ""}`}
            onClick={() => setCuisine(tag)}
          >
            {tag}
          </button>
        ))}
      </div>

      {error && <div className="error-banner">{error}</div>}

      {loading ? (
        <div className="surface-card">
          <p className="muted-copy">Loading nearby kitchens…</p>
        </div>
      ) : restaurants.length === 0 ? (
        <div className="surface-card">
          <h2 style={{ margin: "0 0 6px", fontSize: 18 }}>No kitchens match those filters</h2>
          <p className="muted-copy" style={{ marginBottom: 14 }}>
            Try widening your search or clearing the active filter chips.
          </p>
          <button
            type="button"
            className="btn-secondary"
            onClick={() => {
              setSearch("");
              setCuisine("All");
              setVegOnly(false);
              setRating45(false);
              setFastOnly(false);
              setMaxCostForTwo(null);
            }}
          >
            Clear filters
          </button>
        </div>
      ) : (
        <div className="restaurant-grid" data-testid="restaurant-grid">
          {restaurants.map((r) => (
            <article
              key={r.id}
              className="restaurant-card"
              data-testid={`restaurant-card-${r.id}`}
              data-distance={r.distance_km}
              data-rating={r.rating}
              data-cost={r.cost_for_two}
            >
              <Link href={`/restaurants/${r.id}`} className={`restaurant-cover cover-${r.hero_theme}`}>
                {r.image_url && (
                  <img
                    src={r.image_url}
                    alt=""
                    loading="lazy"
                    className="restaurant-cover-img"
                  />
                )}
                <div className="restaurant-cover-scrim" aria-hidden="true" />
                <div className="cover-top">
                  {r.is_pure_veg ? (
                    <span className="cover-pure-veg">
                      <span className="diet-mark veg" aria-hidden="true" />
                      <span>Pure Veg</span>
                    </span>
                  ) : (
                    <span />
                  )}
                  <button
                    type="button"
                    className={`fav-btn${r.is_favourite ? " active" : ""}`}
                    aria-label={r.is_favourite ? `Remove ${r.name} from favourites` : `Save ${r.name} to favourites`}
                    onClick={(e) => {
                      e.preventDefault();
                      e.stopPropagation();
                      void toggleFav(r.id);
                    }}
                  >
                    <HeartIcon size={16} filled={r.is_favourite} />
                  </button>
                </div>

                {r.offer_text && <span className="cover-offer">{r.offer_text}</span>}
              </Link>

              <Link href={`/restaurants/${r.id}`} className="restaurant-body">
                <div className="restaurant-row">
                  <h2 className="restaurant-name">{r.name}</h2>
                  <span className="rating-pill num">
                    <StarIcon size={11} />
                    {r.rating.toFixed(1)}
                  </span>
                </div>

                <p className="restaurant-cuisines">{r.cuisine_tags.join(" · ")}</p>

                <div className="restaurant-meta num">
                  <span style={{ display: "inline-flex", alignItems: "center", gap: 4 }}>
                    <MapPinIcon size={13} /> {r.distance_km.toFixed(1)} km
                  </span>
                  <span style={{ display: "inline-flex", alignItems: "center", gap: 4 }}>
                    <ClockIcon size={13} /> {r.delivery_time_mins} min
                  </span>
                  <span>₹{r.cost_for_two} for two</span>
                </div>
              </Link>
            </article>
          ))}
        </div>
      )}
    </div>
  );
}

export default function RestaurantsPage() {
  return (
    <Suspense
      fallback={
        <div className="page-container">
          <div className="surface-card">
            <p className="muted-copy">Loading nearby kitchens…</p>
          </div>
        </div>
      }
    >
      <RestaurantsContent />
    </Suspense>
  );
}
