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

  return (
    <article
      className={`food-card${pressing ? " pressing" : ""}${isAllergenFlagged ? " allergen-greyed" : ""}`}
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
      <div>
        {isAllergenFlagged && (
          <div
            className="allergen-warning-pill"
            data-testid={`food-card-allergen-badge-${item.id}`}
          >
            Allergen: {item.matched_allergens!.join(", ")}
          </div>
        )}
        <div className="food-card-top">
          <div>
            <div className="food-card-badges">
              <span
                className={`diet-mark ${item.is_veg ? "veg" : "non-veg"}`}
                aria-label={item.is_veg ? "Vegetarian" : "Non-vegetarian"}
              />
              {item.is_bestseller && <span className="bestseller-tag">Bestseller</span>}
              <span className="num" style={{ fontSize: 12, color: "var(--muted)" }}>
                {item.spice_level}
              </span>
            </div>
            <h3 className="food-title">{item.name}</h3>
            <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
              <span className="num" style={{ fontWeight: 700, fontSize: 15 }}>
                ₹{item.price}
              </span>
              <span
                className="num"
                style={{
                  display: "inline-flex",
                  alignItems: "center",
                  gap: 3,
                  fontSize: 12.5,
                  color: "var(--accent)",
                  fontWeight: 700,
                }}
              >
                <StarIcon size={12} /> {item.rating.toFixed(1)}
              </span>
              <span className="num" style={{ fontSize: 12, color: "var(--muted)" }}>
                {item.calories} kcal
              </span>
            </div>
          </div>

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
        </div>

        <p className="food-desc">{item.description}</p>
      </div>

      <div className="food-card-footer">
        <span className="hold-hint">
          {item.ingredients.length} ingredients · Hold or maximize
        </span>

        {quantity === 0 ? (
          <button
            type="button"
            className="btn-secondary"
            data-testid={`add-dish-${item.id}`}
            style={{
              minHeight: 38,
              padding: "0 18px",
              color: isAllergenFlagged ? "var(--danger)" : "var(--brand)",
              borderColor: isAllergenFlagged ? "#e5a39e" : "var(--brand)",
              background: isAllergenFlagged ? "#fff" : undefined,
            }}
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
              onClick={() => onAdd(item)}
            >
              +
            </button>
          </div>
        )}
      </div>

      <div className="food-card-hold-bar" aria-hidden="true" />
    </article>
  );
}
