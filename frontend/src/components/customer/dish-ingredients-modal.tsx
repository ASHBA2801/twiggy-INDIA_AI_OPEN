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
            <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
              <span className="num" style={{ fontSize: 18, fontWeight: 800 }}>
                ₹{item.price}
              </span>
              <span
                className="num"
                style={{
                  display: "inline-flex",
                  alignItems: "center",
                  gap: 4,
                  color: "var(--accent)",
                  fontWeight: 700,
                  fontSize: 13.5,
                }}
              >
                <StarIcon size={14} /> {item.rating.toFixed(1)} ({item.rating_count})
              </span>
            </div>
          </div>

          <button
            type="button"
            className="btn-ghost"
            onClick={onClose}
            aria-label="Close ingredient details"
            style={{ minHeight: 38, width: 38, padding: 0 }}
          >
            <CloseIcon size={20} />
          </button>
        </div>

        <p className="muted-copy" style={{ fontSize: 14 }}>
          {item.description}
        </p>

        <div className="macro-row" aria-label="Nutrition summary">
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
        </div>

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

        <div
          style={{
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            gap: 12,
            paddingTop: 12,
            borderTop: "1px solid var(--border)",
          }}
        >
          <button type="button" className="btn-secondary" onClick={onClose}>
            Done
          </button>

          {quantity === 0 ? (
            <button type="button" className="btn-primary" onClick={() => onAdd(item)}>
              Add to cart · ₹{item.price}
            </button>
          ) : (
            <div className="stepper">
              <button type="button" onClick={() => onDecrement(item)} aria-label="Decrease quantity">
                −
              </button>
              <span className="num">{quantity}</span>
              <button type="button" onClick={() => onAdd(item)} aria-label="Increase quantity">
                +
              </button>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
