"use client";

import { use, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/hooks/use-auth";
import { useCart } from "@/providers/cart-provider";
import type { MenuItem, RestaurantDetail } from "@/types/customer";
import { FoodCard } from "@/components/customer/food-card";
import { DishIngredientsModal } from "@/components/customer/dish-ingredients-modal";
import {
  ArrowLeftIcon,
  ClockIcon,
  MapPinIcon,
  SearchIcon,
  StarIcon,
} from "@/components/customer/icons";

export default function RestaurantMenuPage({
  params,
}: {
  params: Promise<{ restaurantId: string }>;
}) {
  const { restaurantId } = use(params);
  const { token } = useAuth();
  const { getItemQuantity, setItemQuantity, showToast } = useCart();

  const [restaurant, setRestaurant] = useState<RestaurantDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [vegOnly, setVegOnly] = useState(false);
  const [menuSearch, setMenuSearch] = useState("");
  const [activeCategory, setActiveCategory] = useState("All");
  const [selectedDish, setSelectedDish] = useState<MenuItem | null>(null);
  const [pendingReplace, setPendingReplace] = useState<MenuItem | null>(null);

  useEffect(() => {
    if (!token) return;
    setLoading(true);
    apiFetch<RestaurantDetail>(`/api/customer/restaurants/${restaurantId}`, {
      token,
      cacheTtlMs: 15_000,
      cacheTags: ["catalog", `restaurant:${restaurantId}`],
    })
      .then((data) => {
        setRestaurant(data);
        setError(null);
      })
      .catch((err) => setError(err instanceof Error ? err.message : "Could not load menu."))
      .finally(() => setLoading(false));
  }, [token, restaurantId]);

  const filteredItems = useMemo(() => {
    if (!restaurant) return [];
    const term = menuSearch.trim().toLowerCase();
    return restaurant.menu_items.filter((item) => {
      if (vegOnly && !item.is_veg) return false;
      if (activeCategory !== "All" && item.category !== activeCategory) return false;
      if (!term) return true;
      return (
        item.name.toLowerCase().includes(term) ||
        item.description.toLowerCase().includes(term) ||
        item.ingredients.some((ing) => ing.name.toLowerCase().includes(term))
      );
    });
  }, [restaurant, vegOnly, menuSearch, activeCategory]);

  const handleAdd = async (item: MenuItem, replaceRestaurant = false) => {
    const qty = getItemQuantity(item.id) + 1;
    const res = await setItemQuantity(item.id, qty, replaceRestaurant);
    if (res.conflict) {
      setPendingReplace(item);
      return;
    }
    if (res.error) {
      showToast(res.error);
      return;
    }
    setPendingReplace(null);
    if (item.has_allergen_warning && item.matched_allergens && item.matched_allergens.length > 0) {
      showToast(
        `Allergen warning: Added ${item.name} (contains ${item.matched_allergens.join(", ")})`,
      );
    } else {
      showToast(`Added ${item.name}`);
    }
  };

  const handleDecrement = async (item: MenuItem) => {
    const qty = Math.max(0, getItemQuantity(item.id) - 1);
    const res = await setItemQuantity(item.id, qty);
    if (res.error) showToast(res.error);
  };

  if (loading) {
    return (
      <div className="page-container">
        <div className="surface-card">Loading menu…</div>
      </div>
    );
  }

  if (error || !restaurant) {
    return (
      <div className="page-container">
        <div className="error-banner">{error ?? "Restaurant not found."}</div>
        <Link href="/restaurants" className="btn-secondary" style={{ width: "fit-content" }}>
          Back to restaurants
        </Link>
      </div>
    );
  }

  const categories = ["All", ...restaurant.menu_categories];
  const flaggedCount = restaurant.menu_items.filter((i) => i.has_allergen_warning).length;

  return (
    <div className="page-container">
      <Link
        href="/restaurants"
        className="btn-ghost"
        style={{ width: "fit-content", paddingLeft: 6 }}
      >
        <ArrowLeftIcon size={17} />
        All restaurants
      </Link>

      <section className="menu-hero">
        <div className={`menu-hero-band cover-${restaurant.hero_theme}`}>
          {restaurant.image_url && (
            <img
              src={restaurant.image_url}
              alt=""
              className="menu-hero-img"
            />
          )}
          <div className="menu-hero-scrim" aria-hidden="true" />
          <div>
            <h1>{restaurant.name}</h1>
            <p style={{ margin: 0, opacity: 0.94, fontSize: 14 }}>
              {restaurant.cuisine_tags.join(" · ")} — {restaurant.locality}
            </p>
          </div>
          <span className="rating-pill num" style={{ background: "#fff", color: "var(--brand-strong)", fontSize: 14 }}>
            <StarIcon size={13} />
            {restaurant.rating.toFixed(1)} ({restaurant.rating_count})
          </span>
        </div>

        <div className="menu-hero-stats num">
          <span style={{ display: "inline-flex", alignItems: "center", gap: 5 }}>
            <MapPinIcon size={14} /> {restaurant.distance_km.toFixed(1)} km away
          </span>
          <span style={{ display: "inline-flex", alignItems: "center", gap: 5 }}>
            <ClockIcon size={14} /> {restaurant.delivery_time_mins} mins delivery
          </span>
          <span>₹{restaurant.cost_for_two} for two</span>
          <span>FSSAI: {restaurant.fssai_license}</span>
          {restaurant.offer_text && (
            <span style={{ color: "var(--accent)", fontWeight: 700 }}>{restaurant.offer_text}</span>
          )}
        </div>
      </section>

      <div className="search-sort-bar">
        <div className="search-input-wrap">
          <SearchIcon size={17} />
          <input
            type="search"
            className="field-input"
            aria-label="Search dishes or ingredients"
            placeholder="Search menu or filter by ingredient…"
            value={menuSearch}
            onChange={(e) => setMenuSearch(e.target.value)}
          />
        </div>

        <button
          type="button"
          className={`chip${vegOnly ? " active" : ""}`}
          style={{ minHeight: 44 }}
          onClick={() => setVegOnly((v) => !v)}
        >
          Veg Only
        </button>
      </div>

      <div className="filter-rail" aria-label="Menu categories">
        {categories.map((cat) => (
          <button
            key={cat}
            type="button"
            className={`chip${activeCategory === cat ? " active" : ""}`}
            onClick={() => setActiveCategory(cat)}
          >
            {cat}
          </button>
        ))}
      </div>

      {flaggedCount > 0 && (
        <div className="allergen-notice-banner" data-testid="menu-allergen-notice">
          <span>
            <strong>{flaggedCount}</strong> dish{flaggedCount > 1 ? "es are" : " is"} greyed out
            because {flaggedCount > 1 ? "they contain" : "it contains"} ingredients from your allergen
            profile. You can still order them — an allergen warning will be shown in your cart.
          </span>
          <Link href="/profile" style={{ fontWeight: 700, color: "var(--danger)", whiteSpace: "nowrap" }}>
            Edit allergens →
          </Link>
        </div>
      )}

      <div className="food-grid">
        {filteredItems.map((item) => (
          <FoodCard
            key={item.id}
            item={item}
            quantity={getItemQuantity(item.id)}
            onAdd={(d) => void handleAdd(d)}
            onDecrement={(d) => void handleDecrement(d)}
            onMaximize={(d) => setSelectedDish(d)}
          />
        ))}
      </div>

      {restaurant.reviews && restaurant.reviews.length > 0 && (
        <section
          id="reviews"
          className="surface-card reviews-section"
          data-testid="restaurant-reviews-section"
        >
          <div className="reviews-section-head">
            <h2 style={{ margin: 0, fontSize: 19 }}>Customer Food Reviews</h2>
            <span className="rating-pill num">
              <StarIcon size={12} /> {restaurant.rating.toFixed(1)} ({restaurant.rating_count})
            </span>
          </div>
          <div className="reviews-grid">
            {restaurant.reviews.map((rev) => (
              <article key={rev.id} className="review-card">
                <div className="review-card-top">
                  <strong>{rev.customer_name}</strong>
                  <span className="num review-stars">
                    {rev.rating} / 5 ★
                  </span>
                </div>
                {rev.dish_highlight && (
                  <span className="genie-reason-pill" style={{ width: "fit-content" }}>
                    {rev.dish_highlight}
                  </span>
                )}
                <p className="review-comment">{rev.comment}</p>
                <span className="muted-copy" style={{ fontSize: 11.5 }}>
                  {new Date(rev.created_at).toLocaleDateString("en-IN", {
                    day: "numeric",
                    month: "short",
                    year: "numeric",
                  })}
                </span>
              </article>
            ))}
          </div>
        </section>
      )}

      <DishIngredientsModal
        item={selectedDish}
        quantity={selectedDish ? getItemQuantity(selectedDish.id) : 0}
        onClose={() => setSelectedDish(null)}
        onAdd={(d) => void handleAdd(d)}
        onDecrement={(d) => void handleDecrement(d)}
      />

      {pendingReplace && (
        <div className="modal-backdrop" role="dialog" aria-modal="true">
          <div className="modal-sheet" style={{ maxWidth: 440 }}>
            <h2 style={{ margin: 0, fontSize: 20 }}>Replace items in your cart?</h2>
            <p className="muted-copy">
              Your cart currently has dishes from another kitchen. Start a fresh cart with{" "}
              <strong>{pendingReplace.name}</strong>?
            </p>
            <div style={{ display: "flex", gap: 10, justifyContent: "flex-end" }}>
              <button
                type="button"
                className="btn-secondary"
                onClick={() => setPendingReplace(null)}
              >
                Cancel
              </button>
              <button
                type="button"
                className="btn-primary"
                onClick={() => void handleAdd(pendingReplace, true)}
              >
                Yes, start fresh
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
