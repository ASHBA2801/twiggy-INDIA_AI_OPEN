"use client";

import { useEffect, useMemo, useState, type FormEvent } from "react";
import { apiFetch } from "@/lib/api";
import { CloseIcon, SparkleIcon } from "@/components/customer/icons";
import type {
  NutritionAnalysisDto,
  OwnerMenuItem,
  PortalIngredientInput,
} from "@/types/restaurant-portal";

function createBlankIngredient(): PortalIngredientInput {
  return { name: "", quantity: "", note: "" };
}

export function OwnerDishComposerModal({
  open,
  restaurantId,
  token,
  existingCategories,
  editingItem,
  onClose,
  onSaved,
}: {
  open: boolean;
  restaurantId: string;
  token: string;
  existingCategories: string[];
  editingItem: OwnerMenuItem | null;
  onClose: () => void;
  onSaved: (message: string) => Promise<void> | void;
}) {
  const [name, setName] = useState("");
  const [category, setCategory] = useState("Signature Tiffins");
  const [price, setPrice] = useState(149);
  const [costPct, setCostPct] = useState(35);
  const [spiceLevel, setSpiceLevel] = useState<"MILD" | "MEDIUM" | "SPICY">("MEDIUM");
  const [initialStock, setInitialStock] = useState(25);
  const [isBestseller, setIsBestseller] = useState(false);
  const [description, setDescription] = useState("");
  const [ingredients, setIngredients] = useState<PortalIngredientInput[]>([
    createBlankIngredient(),
    createBlankIngredient(),
  ]);
  const [analysis, setAnalysis] = useState<NutritionAnalysisDto | null>(null);
  const [analyzing, setAnalyzing] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    setError(null);
    setAnalysis(null);
    if (editingItem) {
      setName(editingItem.name);
      setCategory(editingItem.category);
      setPrice(editingItem.price);
      setCostPct(editingItem.food_cost_pct);
      const sp = editingItem.spice_level.toUpperCase();
      setSpiceLevel(sp === "MILD" || sp === "SPICY" ? sp : "MEDIUM");
      setInitialStock(editingItem.stock_quantity ?? 25);
      setIsBestseller(editingItem.is_bestseller);
      setDescription(editingItem.description ?? "");
      const existing = editingItem.ingredients ?? [];
      setIngredients(
        existing.length > 0
          ? existing.map((ing) => ({
              name: ing.name ?? "",
              quantity: ing.quantity ?? "",
              note: ing.note ?? "",
            }))
          : [createBlankIngredient(), createBlankIngredient()],
      );
    } else {
      setName("");
      setCategory(existingCategories[0] ?? "Signature Tiffins");
      setPrice(149);
      setCostPct(35);
      setSpiceLevel("MEDIUM");
      setInitialStock(25);
      setIsBestseller(false);
      setDescription("");
      setIngredients([createBlankIngredient(), createBlankIngredient()]);
    }
  }, [open, editingItem]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!open) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, onClose]);

  const validIngredients = useMemo(
    () =>
      ingredients
        .map((i) => ({
          name: i.name.trim(),
          quantity: i.quantity.trim(),
          note: i.note.trim(),
        }))
        .filter((i) => i.name.length > 0 && i.quantity.length > 0),
    [ingredients],
  );

  const estimatedProfit = useMemo(() => {
    const p = Number(price) || 0;
    const foodCost = Math.round((p * (Number(costPct) || 0)) / 100);
    const comm = Math.round(p * 0.12);
    return p - foodCost - comm;
  }, [price, costPct]);

  const estimatedMarginPct = useMemo(() => {
    const p = Number(price) || 0;
    return p > 0 ? Math.round((estimatedProfit / p) * 1000) / 10 : 0;
  }, [price, estimatedProfit]);

  if (!open) return null;

  const updateIngredient = (idx: number, field: keyof PortalIngredientInput, value: string) => {
    setIngredients((prev) =>
      prev.map((row, i) => (i === idx ? { ...row, [field]: value } : row)),
    );
    setAnalysis(null);
  };

  const removeIngredient = (idx: number) => {
    setIngredients((prev) => (prev.length <= 1 ? [createBlankIngredient()] : prev.filter((_, i) => i !== idx)));
    setAnalysis(null);
  };

  const handleAnalyze = async () => {
    setError(null);
    if (validIngredients.length === 0) {
      setError("Enter at least one ingredient name and quantity (for example: Paneer, 140 g) to calculate dietary info.");
      return;
    }
    setAnalyzing(true);
    try {
      const result = await apiFetch<NutritionAnalysisDto>(
        `/api/restaurant/${restaurantId}/owner/menu/analyze-nutrition`,
        {
          method: "POST",
          token,
          body: JSON.stringify({
            name: name.trim() || "New Dish",
            ingredients: validIngredients,
            prefer_online: true,
          }),
        },
      );
      setAnalysis(result);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not calculate dietary information.");
    } finally {
      setAnalyzing(false);
    }
  };

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    if (validIngredients.length === 0) {
      setError("Add at least one ingredient with its serving quantity so the AI agent can calculate dietary info.");
      return;
    }
    setSaving(true);
    try {
      if (editingItem) {
        await apiFetch(`/api/restaurant/${restaurantId}/owner/menu/${editingItem.id}`, {
          method: "PATCH",
          token,
          body: JSON.stringify({
            name: name.trim(),
            category: category.trim(),
            description: description.trim(),
            price: Number(price),
            food_cost_pct: Number(costPct),
            spice_level: spiceLevel,
            is_bestseller: isBestseller,
            stock_quantity: Number(initialStock),
            ingredients: validIngredients,
          }),
        });
        await onSaved(`Updated "${name.trim()}" with recalculated AI dietary & nutrition info.`);
      } else {
        await apiFetch(`/api/restaurant/${restaurantId}/owner/menu`, {
          method: "POST",
          token,
          body: JSON.stringify({
            name: name.trim(),
            category: category.trim(),
            description: description.trim(),
            price: Number(price),
            food_cost_pct: Number(costPct),
            spice_level: spiceLevel,
            is_bestseller: isBestseller,
            initial_stock_quantity: Number(initialStock),
            ingredients: validIngredients,
          }),
        });
        await onSaved(`Added "${name.trim()}" with AI-calculated dietary info and ${initialStock} servings in stock.`);
      }
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save dish.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div
      className="modal-backdrop"
      role="dialog"
      aria-modal="true"
      aria-labelledby="dish-composer-title"
      data-testid="owner-dish-composer-modal"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div className="modal-sheet owner-dish-modal">
        <div style={{ display: "flex", alignItems: "flex-start", justifyContent: "space-between", gap: 12 }}>
          <div>
            <h2 id="dish-composer-title" style={{ margin: "0 0 4px", fontSize: 21, letterSpacing: "-0.02em" }}>
              {editingItem ? "Edit Dish & Ingredients" : "Add New Dish"}
            </h2>
            <p className="muted-copy" style={{ fontSize: 13.5, margin: 0 }}>
              Add ingredients and quantities directly. Our AI nutrition agent calculates dietary tags, veg/non-veg classification, allergens, and macros automatically.
            </p>
          </div>
          <button
            type="button"
            className="btn-ghost"
            onClick={onClose}
            aria-label="Close dish composer"
            style={{ minHeight: 38, width: 38, padding: 0 }}
          >
            <CloseIcon size={20} />
          </button>
        </div>

        {error && <div className="error-banner" role="alert">{error}</div>}

        <form onSubmit={(e) => void handleSubmit(e)} style={{ display: "flex", flexDirection: "column", gap: 18 }}>
          <div className="composer-fields-grid">
            <div className="field-group">
              <label htmlFor="composer-dish-name">Dish Name</label>
              <input
                id="composer-dish-name"
                className="field-input"
                required
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="e.g. Palak Paneer Bowl"
              />
            </div>

            <div className="field-group">
              <label htmlFor="composer-dish-cat">Category</label>
              <input
                id="composer-dish-cat"
                className="field-input"
                list="twiggy-menu-categories"
                required
                value={category}
                onChange={(e) => setCategory(e.target.value)}
                placeholder="e.g. Signature Bowls"
              />
              <datalist id="twiggy-menu-categories">
                {existingCategories.map((cat) => (
                  <option key={cat} value={cat} />
                ))}
              </datalist>
            </div>

            <div className="field-group">
              <label htmlFor="composer-dish-price">Selling Price (₹)</label>
              <input
                id="composer-dish-price"
                type="number"
                className="field-input num"
                min={10}
                max={10000}
                required
                value={price}
                onChange={(e) => setPrice(Number(e.target.value))}
              />
            </div>

            <div className="field-group">
              <label htmlFor="composer-dish-cost">Food Cost %</label>
              <input
                id="composer-dish-cost"
                type="number"
                className="field-input num"
                min={5}
                max={90}
                required
                value={costPct}
                onChange={(e) => setCostPct(Number(e.target.value))}
              />
            </div>

            <div className="field-group">
              <label htmlFor="composer-dish-spice">Spice Level</label>
              <select
                id="composer-dish-spice"
                className="field-input"
                value={spiceLevel}
                onChange={(e) => setSpiceLevel(e.target.value as "MILD" | "MEDIUM" | "SPICY")}
              >
                <option value="MILD">Mild</option>
                <option value="MEDIUM">Medium</option>
                <option value="SPICY">Spicy</option>
              </select>
            </div>

            <div className="field-group">
              <label htmlFor="composer-dish-stock">
                {editingItem ? "Current Stock (Servings)" : "Initial Stock (Servings)"}
              </label>
              <input
                id="composer-dish-stock"
                type="number"
                className="field-input num"
                min={0}
                max={5000}
                required
                value={initialStock}
                onChange={(e) => setInitialStock(Number(e.target.value))}
              />
            </div>
          </div>

          <div className="composer-economics-strip num">
            <span>Est. profit (after 12% fee): <strong style={{ color: "var(--brand-strong)" }}>₹{estimatedProfit}</strong></span>
            <span>Margin: <strong>{estimatedMarginPct}%</strong></span>
            <label style={{ display: "inline-flex", alignItems: "center", gap: 6, fontWeight: 600, cursor: "pointer" }}>
              <input
                type="checkbox"
                checked={isBestseller}
                onChange={(e) => setIsBestseller(e.target.checked)}
              />
              Mark as Bestseller
            </label>
          </div>

          <div className="field-group">
            <label htmlFor="composer-dish-desc">Description (optional)</label>
            <input
              id="composer-dish-desc"
              className="field-input"
              maxLength={400}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="Leave blank to let the AI agent draft from your ingredients"
            />
          </div>

          <section className="portal-subpanel" aria-label="Ingredients and quantities">
            <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 10, flexWrap: "wrap", marginBottom: 10 }}>
              <div>
                <h3 style={{ margin: 0, fontSize: 15 }}>Ingredients &amp; Per-Serving Quantities</h3>
                <p className="muted-copy" style={{ margin: "2px 0 0", fontSize: 12.5 }}>
                  Use units like <code>140 g</code>, <code>30 ml</code>, <code>2 tbsp</code>, or <code>2 pcs</code>. Dietary info is derived directly from these ingredients.
                </p>
              </div>
              <button
                type="button"
                className="btn-secondary"
                data-testid="add-ingredient-row-btn"
                style={{ minHeight: 34, padding: "0 12px", fontSize: 12.5 }}
                onClick={() => setIngredients((prev) => [...prev, createBlankIngredient()])}
              >
                + Add Ingredient
              </button>
            </div>

            <div className="ingredient-builder-list">
              {ingredients.map((row, idx) => (
                <div key={idx} className="ingredient-builder-row">
                  <input
                    type="text"
                    className="field-input"
                    data-testid={`ing-name-${idx}`}
                    aria-label={`Ingredient ${idx + 1} name`}
                    placeholder="Ingredient (e.g. Paneer)"
                    value={row.name}
                    onChange={(e) => updateIngredient(idx, "name", e.target.value)}
                  />
                  <input
                    type="text"
                    className="field-input num"
                    data-testid={`ing-qty-${idx}`}
                    aria-label={`Ingredient ${idx + 1} quantity`}
                    placeholder="Qty (e.g. 140 g)"
                    value={row.quantity}
                    onChange={(e) => updateIngredient(idx, "quantity", e.target.value)}
                  />
                  <input
                    type="text"
                    className="field-input"
                    data-testid={`ing-note-${idx}`}
                    aria-label={`Ingredient ${idx + 1} prep note`}
                    placeholder="Note (optional)"
                    value={row.note}
                    onChange={(e) => updateIngredient(idx, "note", e.target.value)}
                  />
                  <button
                    type="button"
                    className="btn-ghost"
                    aria-label={`Remove ingredient ${idx + 1}`}
                    onClick={() => removeIngredient(idx)}
                    style={{ minHeight: 38, width: 38, padding: 0 }}
                  >
                    <CloseIcon size={16} />
                  </button>
                </div>
              ))}
            </div>

            <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 10, flexWrap: "wrap", marginTop: 12 }}>
              <span className="muted-copy" style={{ fontSize: 12 }}>
                {validIngredients.length} valid ingredient{validIngredients.length === 1 ? "" : "s"} ready
              </span>
              <button
                type="button"
                className="btn-secondary"
                data-testid="analyze-nutrition-btn"
                disabled={analyzing || validIngredients.length === 0}
                onClick={() => void handleAnalyze()}
                style={{ minHeight: 38, gap: 6, borderColor: "var(--brand)", color: "var(--brand-strong)" }}
              >
                <SparkleIcon size={15} />
                {analyzing ? "Calculating from databases…" : "Calculate Dietary Info"}
              </button>
            </div>
          </section>

          {analysis && (
            <section className="ai-nutrition-panel" data-testid="ai-nutrition-preview" aria-label="AI dietary analysis">
              <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 10, flexWrap: "wrap" }}>
                <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                  <span
                    className={`diet-mark ${analysis.is_veg ? "veg" : "non-veg"}`}
                    aria-label={analysis.is_veg ? "Vegetarian" : "Non-vegetarian"}
                  />
                  <strong style={{ fontSize: 14.5 }}>{analysis.dietary_classification}</strong>
                  <span className="num muted-copy" style={{ fontSize: 12 }}>
                    Est. serving: {analysis.serving_weight_g} g
                  </span>
                </div>
                <span className="portal-pill emerald small">{analysis.nutrition_source}</span>
              </div>

              <div className="dietary-tags-row">
                {analysis.dietary_tags.map((tag) => (
                  <span key={tag} className="dietary-tag-pill">
                    {tag}
                  </span>
                ))}
              </div>

              <div className="macro-row macro-row-5">
                <div className="macro-cell">
                  <strong className="num">{analysis.calories}</strong>
                  <span>kcal</span>
                </div>
                <div className="macro-cell">
                  <strong className="num">{analysis.protein_g}g</strong>
                  <span>Protein</span>
                </div>
                <div className="macro-cell">
                  <strong className="num">{analysis.carbs_g}g</strong>
                  <span>Carbs</span>
                </div>
                <div className="macro-cell">
                  <strong className="num">{analysis.fat_g}g</strong>
                  <span>Fat</span>
                </div>
                <div className="macro-cell">
                  <strong className="num">{analysis.fiber_g}g</strong>
                  <span>Fiber</span>
                </div>
              </div>

              <div style={{ fontSize: 12.5 }}>
                <strong>Detected Allergens: </strong>
                {analysis.allergens.length > 0 ? (
                  <span style={{ color: "var(--danger)", fontWeight: 700 }}>
                    {analysis.allergens.join(", ")}
                  </span>
                ) : (
                  <span className="muted-copy">None detected</span>
                )}
              </div>

              <div className="ai-ingredient-breakdown">
                {analysis.ingredients.map((ing, i) => (
                  <div key={`${ing.name}-${i}`} className="ai-ing-row">
                    <span>
                      <strong>{ing.name}</strong> ({ing.quantity} · ~<span className="num">{Math.round(ing.grams_estimated)}g</span>)
                      {ing.is_allergen && (
                        <span className="allergen-tag">{ing.allergen_groups.join(", ")}</span>
                      )}
                    </span>
                    <span className="num muted-copy" style={{ fontSize: 12, whiteSpace: "nowrap" }}>
                      {ing.calories} kcal · {ing.protein_g}g P
                    </span>
                  </div>
                ))}
              </div>
            </section>
          )}

          <div
            style={{
              display: "flex",
              alignItems: "center",
              justifyContent: "flex-end",
              gap: 10,
              paddingTop: 12,
              borderTop: "1px solid var(--border)",
            }}
          >
            <button type="button" className="btn-secondary" onClick={onClose}>
              Cancel
            </button>
            <button
              type="submit"
              className="btn-primary"
              data-testid="save-dish-btn"
              disabled={saving}
            >
              {saving ? "Saving…" : editingItem ? "Save Changes" : "Add Dish to Menu"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
