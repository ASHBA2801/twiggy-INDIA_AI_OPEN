"use client";

import { useRef, useState, type PointerEvent } from "react";
import type { MenuItem } from "@/types/customer";
import { MaximizeIcon, StarIcon } from "@/components/customer/icons";

const LONG_PRESS_MS = 450;
const MOVE_CANCEL_PX = 10;

export function FoodCard({
  item,
  quantity,
  onAdd,
  onDecrement,
  onMaximize,
}: {
  item: MenuItem;
  quantity: number;
  onAdd: (item: MenuItem) => void;
  onDecrement: (item: MenuItem) => void;
  onMaximize: (item: MenuItem) => void;
}) {
  const [pressing, setPressing] = useState(false);
  const timerRef = useRef<number | null>(null);
  const startRef = useRef<{ x: number; y: number } | null>(null);

  const cancelPress = () => {
    setPressing(false);
    startRef.current = null;
    if (timerRef.current !== null) {
      window.clearTimeout(timerRef.current);
      timerRef.current = null;
    }
  };

  const handlePointerDown = (e: PointerEvent<HTMLElement>) => {
    const target = e.target as HTMLElement;
    // Ignore long-press when interacting directly with buttons inside the card
    if (target.closest("button")) return;

    startRef.current = { x: e.clientX, y: e.clientY };
    setPressing(true);
    timerRef.current = window.setTimeout(() => {
      cancelPress();
      onMaximize(item);
    }, LONG_PRESS_MS);
  };

  const handlePointerMove = (e: PointerEvent<HTMLElement>) => {
    if (!startRef.current) return;
    const dx = Math.abs(e.clientX - startRef.current.x);
    const dy = Math.abs(e.clientY - startRef.current.y);
    if (dx > MOVE_CANCEL_PX || dy > MOVE_CANCEL_PX) {
      cancelPress();
    }
  };

  const isAllergenFlagged = Boolean(
    item.has_allergen_warning && item.matched_allergens && item.matched_allergens.length > 0,
  );
  const availableStock = item.available_stock;
  const hasStockInfo = typeof availableStock === "number";
  const isOutOfStock = !item.is_available || (hasStockInfo && availableStock <= 0);
  const isLowStock = !isOutOfStock && hasStockInfo && availableStock > 0 && availableStock <= 5;
  const atStockCap = hasStockInfo && quantity >= availableStock;

  return (
    <article
      className={`food-card${pressing ? " pressing" : ""}${isAllergenFlagged ? " allergen-greyed" : ""}${isOutOfStock ? " out-of-stock" : ""}`}
      data-testid={`food-card-${item.id}`}
      data-allergen-flagged={isAllergenFlagged ? "true" : "false"}
      onPointerDown={handlePointerDown}
      onPointerMove={handlePointerMove}
      onPointerUp={cancelPress}
      onPointerCancel={cancelPress}
      onPointerLeave={cancelPress}
      onContextMenu={(e) => {
        if (pressing) e.preventDefault();
      }}
    >
      <div className="food-card-inner">
        <div className="food-card-info">
          {isAllergenFlagged && (
            <div
              className="allergen-warning-pill"
              data-testid={`food-card-allergen-badge-${item.id}`}
            >
              Allergen: {item.matched_allergens!.join(", ")}
            </div>
          )}

          <div className="food-card-badges">
            <span
              className={`diet-mark ${item.is_veg ? "veg" : "non-veg"}`}
              aria-label={item.is_veg ? "Vegetarian" : "Non-vegetarian"}
            />
            {item.is_bestseller && <span className="bestseller-tag">Bestseller</span>}
            <span className="num" style={{ fontSize: 11.5, color: "var(--muted)" }}>
              {item.spice_level}
            </span>
          </div>

          <h3 className="food-title">{item.name}</h3>

          <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: "4px 10px" }}>
            <span className="num" style={{ fontWeight: 800, fontSize: 15 }}>
              ₹{item.price}
            </span>
            <span
              className="num"
              style={{
                display: "inline-flex",
                alignItems: "center",
                gap: 3,
                fontSize: 12.5,
                color: "var(--accent-strong)",
                fontWeight: 700,
              }}
            >
              <StarIcon size={12} /> {item.rating.toFixed(1)}
            </span>
            <span className="num" style={{ fontSize: 12, color: "var(--muted)" }}>
              {item.calories} kcal · {item.protein_g}g P
            </span>
          </div>

          {(item.dietary_tags ?? []).length > 0 && (
            <div className="dietary-tags-row" style={{ marginTop: 4 }}>
              {(item.dietary_tags ?? []).slice(0, 3).map((tag) => (
                <span key={tag} className="dietary-tag-pill">
                  {tag}
                </span>
              ))}
            </div>
          )}

          <p className="food-desc">{item.description}</p>
        </div>

        <div className="food-card-media">
          {item.image_url ? (
            <img
              src={item.image_url}
              alt={item.name}
              loading="lazy"
              className="food-card-thumb"
            />
          ) : (
            <div className="food-card-thumb-fallback" aria-hidden="true">
              {item.is_veg ? "Veg Dish" : "Signature"}
            </div>
          )}

          <button
            type="button"
            className="maximize-btn"
            data-testid={`food-card-maximize-${item.id}`}
            aria-label={`Maximize ${item.name} ingredients and details`}
            title="View full ingredients list"
            onClick={() => onMaximize(item)}
          >
            <MaximizeIcon size={16} />
          </button>

          <div className="food-card-cta-dock">
            {isOutOfStock ? (
              <button
                type="button"
                className="btn-secondary food-card-add-btn"
                disabled
                style={{ opacity: 0.72, cursor: "not-allowed", fontSize: 11.5, borderColor: "var(--border-strong)", color: "var(--muted)" }}
              >
                Sold Out
              </button>
            ) : quantity === 0 ? (
              <button
                type="button"
                className={`btn-secondary food-card-add-btn${isAllergenFlagged ? " allergen" : ""}`}
                data-testid={`add-dish-${item.id}`}
                onClick={() => onAdd(item)}
              >
                ADD
              </button>
            ) : (
              <div className="stepper" aria-label={`${item.name} quantity`}>
                <button
                  type="button"
                  aria-label={`Remove one ${item.name}`}
                  onClick={() => onDecrement(item)}
                >
                  −
                </button>
                <span className="num">{quantity}</span>
                <button
                  type="button"
                  aria-label={`Add one more ${item.name}`}
                  disabled={atStockCap}
                  style={{ opacity: atStockCap ? 0.45 : 1, cursor: atStockCap ? "not-allowed" : "pointer" }}
                  onClick={() => onAdd(item)}
                >
                  +
                </button>
              </div>
            )}
          </div>
        </div>
      </div>

      <div className="food-card-footer">
        <span className="hold-hint">
          {item.ingredients.length} ingredients · Hold or maximize
        </span>
        {hasStockInfo && (
          <span
            className={`num stock-hint${isOutOfStock ? " out" : isLowStock ? " low" : ""}`}
            data-testid={`food-card-stock-${item.id}`}
          >
            {isOutOfStock
              ? "Out of stock"
              : isLowStock
                ? `Only ${availableStock} left`
                : `${availableStock} in stock`}
          </span>
        )}
      </div>

      <div className="food-card-hold-bar" aria-hidden="true" />
    </article>
  );
}
