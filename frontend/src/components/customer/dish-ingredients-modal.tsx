"use client";

import { useEffect } from "react";
import type { MenuItem } from "@/types/customer";
import { CloseIcon, StarIcon } from "@/components/customer/icons";

export function DishIngredientsModal({
  item,
  quantity,
  onClose,
  onAdd,
  onDecrement,
}: {
  item: MenuItem | null;
  quantity: number;
  onClose: () => void;
  onAdd: (item: MenuItem) => void;
  onDecrement: (item: MenuItem) => void;
}) {
  useEffect(() => {
    if (!item) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [item, onClose]);

  if (!item) return null;

  const matchedAllergens = item.matched_allergens ?? [];
  const hasUserAllergenMatch = Boolean(item.has_allergen_warning && matchedAllergens.length > 0);
  const matchedLower = new Set(matchedAllergens.map((m) => m.toLowerCase()));
  const availableStock = item.available_stock;
  const hasStockInfo = typeof availableStock === "number";
  const isOutOfStock = !item.is_available || (hasStockInfo && availableStock <= 0);
  const atStockCap = hasStockInfo && quantity >= availableStock;

  return (
    <div
      className="modal-backdrop"
      role="dialog"
      aria-modal="true"
      aria-labelledby="dish-modal-title"
      data-testid="dish-ingredients-modal"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div className="modal-sheet">
        <div className="modal-grab-handle" aria-hidden="true" />
        {item.image_url && (
          <div className="dish-modal-hero">
            <img src={item.image_url} alt={item.name} />
            <button
              type="button"
              className="dish-modal-hero-close"
              onClick={onClose}
              aria-label="Close ingredient details"
            >
              <CloseIcon size={19} />
            </button>
          </div>
        )}
        <div style={{ display: "flex", alignItems: "flex-start", justifyContent: "space-between", gap: 12 }}>
          <div>
            <div className="food-card-badges">
              <span
                className={`diet-mark ${item.is_veg ? "veg" : "non-veg"}`}
                aria-label={item.is_veg ? "Vegetarian" : "Non-vegetarian"}
              />
              {item.is_bestseller && <span className="bestseller-tag">Bestseller</span>}
              <span className="num" style={{ fontSize: 12, color: "var(--muted)" }}>
                {item.spice_level} SPICE
              </span>
            </div>
            <h2 id="dish-modal-title" style={{ margin: "0 0 6px", fontSize: 22, letterSpacing: "-0.02em" }}>
              {item.name}
            </h2>
            <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 12 }}>
              <span className="num" style={{ fontSize: 18, fontWeight: 800 }}>
                ₹{item.price}
              </span>
              <span
                className="num"
                style={{
                  display: "inline-flex",
                  alignItems: "center",
                  gap: 4,
                  color: "var(--accent-strong)",
                  fontWeight: 700,
                  fontSize: 13.5,
                }}
              >
                <StarIcon size={14} /> {item.rating.toFixed(1)} ({item.rating_count})
              </span>
              {hasStockInfo && (
                <span
                  className={`portal-pill small num ${isOutOfStock ? "danger" : availableStock <= 5 ? "amber" : "brand"}`}
                >
                  {isOutOfStock ? "Out of Stock" : `${availableStock} in stock`}
                </span>
              )}
            </div>
            {(item.dietary_tags ?? []).length > 0 && (
              <div className="dietary-tags-row" style={{ marginTop: 8 }}>
                {(item.dietary_tags ?? []).map((tag) => (
                  <span key={tag} className="dietary-tag-pill">
                    {tag}
                  </span>
                ))}
              </div>
            )}
          </div>

          {!item.image_url && (
            <button
              type="button"
              className="btn-ghost"
              onClick={onClose}
              aria-label="Close ingredient details"
              style={{ minHeight: 38, width: 38, padding: 0 }}
            >
              <CloseIcon size={20} />
            </button>
          )}
        </div>

        <p className="muted-copy" style={{ fontSize: 14 }}>
          {item.description}
        </p>

        <div className="macro-row macro-row-5" aria-label="Nutrition summary">
          <div className="macro-cell">
            <strong className="num">{item.calories}</strong>
            <span>Calories (kcal)</span>
          </div>
          <div className="macro-cell">
            <strong className="num">{item.protein_g}g</strong>
            <span>Protein</span>
          </div>
          <div className="macro-cell">
            <strong className="num">{item.carbs_g}g</strong>
            <span>Carbs</span>
          </div>
          <div className="macro-cell">
            <strong className="num">{item.fat_g}g</strong>
            <span>Fat</span>
          </div>
          <div className="macro-cell">
            <strong className="num">{item.fiber_g ?? 0}g</strong>
            <span>Fiber</span>
          </div>
        </div>
        {item.nutrition_source && (
          <p className="muted-copy" style={{ fontSize: 11.5, margin: "-8px 0 0" }}>
            Nutrition &amp; dietary tags calculated by {item.nutrition_source}
          </p>
        )}

        <section aria-labelledby="ingredients-heading">
          {hasUserAllergenMatch && (
            <div
              className="allergen-notice-banner"
              data-testid="modal-allergen-warning"
              style={{ marginBottom: 12 }}
            >
              <strong>Matches your allergen profile:</strong> {matchedAllergens.join(", ")}. You can still
              order this dish; an allergen warning will appear in your cart.
            </div>
          )}

          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 10 }}>
            <h3 id="ingredients-heading" style={{ margin: 0, fontSize: 16 }}>
              Complete Ingredients List ({item.ingredients.length})
            </h3>
            {item.allergens.length > 0 && (
              <span style={{ fontSize: 12, fontWeight: 700, color: "var(--danger)" }}>
                Allergens: {item.allergens.join(", ")}
              </span>
            )}
          </div>

          <ul className="ingredients-list" data-testid="ingredients-list">
            {item.ingredients.map((ing) => {
              const isMatched = matchedLower.has(ing.name.toLowerCase());
              return (
                <li
                  key={ing.name}
                  className={`ingredient-row${ing.is_allergen || isMatched ? " allergen" : ""}`}
                >
                  <div>
                    <span className="ingredient-name">
                      {ing.name}
                      {isMatched ? (
                        <span className="allergen-tag">Your allergen</span>
                      ) : ing.is_allergen ? (
                        <span className="allergen-tag">Allergen</span>
                      ) : null}
                    </span>
                    <span className="ingredient-note">{ing.note}</span>
                  </div>
                  <span className="num" style={{ fontWeight: 700, fontSize: 13, whiteSpace: "nowrap" }}>
                    {ing.quantity}
                  </span>
                </li>
              );
            })}
          </ul>
        </section>

        <div className="modal-sheet-footer">
          <button type="button" className="btn-secondary" onClick={onClose}>
            Done
          </button>

          {isOutOfStock ? (
            <button type="button" className="btn-secondary" disabled style={{ opacity: 0.65, cursor: "not-allowed" }}>
              Out of Stock
            </button>
          ) : quantity === 0 ? (
            <button type="button" className="btn-primary" onClick={() => onAdd(item)}>
              Add to cart · ₹{item.price}
            </button>
          ) : (
            <div className="stepper">
              <button type="button" onClick={() => onDecrement(item)} aria-label="Decrease quantity">
                −
              </button>
              <span className="num">{quantity}</span>
              <button
                type="button"
                disabled={atStockCap}
                style={{ opacity: atStockCap ? 0.45 : 1, cursor: atStockCap ? "not-allowed" : "pointer" }}
                onClick={() => onAdd(item)}
                aria-label="Increase quantity"
              >
                +
              </button>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
