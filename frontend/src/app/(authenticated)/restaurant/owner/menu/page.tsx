"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/hooks/use-auth";
import { OwnerDishComposerModal } from "@/components/restaurant/owner-dish-composer-modal";
import { MorningStockModal } from "@/components/restaurant/morning-stock-modal";
import type { MenuStockSummaryDto, OwnerMenuItem } from "@/types/restaurant-portal";

export default function OwnerMenuPage() {
  const { user, token } = useAuth();
  const ownerMem = (user?.restaurantMemberships ?? []).find((m) => m.role === "OWNER");
  const restaurantId = ownerMem?.restaurantId ?? "";

  const [items, setItems] = useState<OwnerMenuItem[]>([]);
  const [stockSummary, setStockSummary] = useState<MenuStockSummaryDto | null>(null);
  const [composerOpen, setComposerOpen] = useState(false);
  const [editingItem, setEditingItem] = useState<OwnerMenuItem | null>(null);
  const [morningOpen, setMorningOpen] = useState(false);
  const [addQtyDrafts, setAddQtyDrafts] = useState<Record<string, number>>({});
  const [busyId, setBusyId] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadMenu = useCallback(async () => {
    if (!token || !restaurantId) return;
    const [list, summary] = await Promise.all([
      apiFetch<OwnerMenuItem[]>(`/api/restaurant/${restaurantId}/owner/menu`, { token }),
      apiFetch<MenuStockSummaryDto>(`/api/restaurant/${restaurantId}/menu/stock-summary`, { token }),
    ]);
    setItems(list);
    setStockSummary(summary);
  }, [token, restaurantId]);

  useEffect(() => {
    void loadMenu();
  }, [loadMenu]);

  useEffect(() => {
    const onStockUpdated = () => {
      void loadMenu();
    };
    window.addEventListener("twiggy:stock-updated", onStockUpdated);
    return () => window.removeEventListener("twiggy:stock-updated", onStockUpdated);
  }, [loadMenu]);

  const existingCategories = useMemo(
    () => Array.from(new Set(items.map((i) => i.category))).filter(Boolean),
    [items],
  );

  const handleAddStock = async (item: OwnerMenuItem) => {
    if (!token) return;
    const qty = Math.max(1, Number(addQtyDrafts[item.id] ?? 5));
    setBusyId(item.id);
    setError(null);
    setMessage(null);
    try {
      await apiFetch(`/api/restaurant/${restaurantId}/menu/${item.id}/stock`, {
        method: "POST",
        token,
        body: JSON.stringify({ mode: "ADD", quantity: qty, clear_manual_out_of_stock: true }),
      });
      setMessage(`Added ${qty} servings to ${item.name}.`);
      await loadMenu();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not add stock.");
    } finally {
      setBusyId(null);
    }
  };

  const handleToggleOos = async (item: OwnerMenuItem) => {
    if (!token) return;
    setBusyId(item.id);
    setError(null);
    setMessage(null);
    try {
      const targetAvailable = !item.is_available;
      const body: Record<string, unknown> = { is_available: targetAvailable };
      if (targetAvailable && (item.stock_quantity ?? 0) <= 0) {
        const restock = Math.max(1, Number(addQtyDrafts[item.id] ?? 10));
        body.restock_quantity = restock;
      }
      await apiFetch(`/api/restaurant/${restaurantId}/menu/${item.id}/availability`, {
        method: "PATCH",
        token,
        body: JSON.stringify(body),
      });
      setMessage(
        targetAvailable
          ? `${item.name} is now back In Stock.`
          : `${item.name} manually marked Out of Stock.`,
      );
      await loadMenu();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not update dish availability.");
    } finally {
      setBusyId(null);
    }
  };

  return (
    <div className="portal-page" data-testid="owner-menu-page">
      <div className="page-head">
        <div>
          <h1>Menu, Dietary Info &amp; Stock</h1>
          <p className="muted-copy" style={{ marginTop: 4, fontSize: 14 }}>
            Add dishes with measured ingredients for AI-calculated nutrition &amp; dietary tags, and manage live stock quantities.
          </p>
        </div>
        <div className="restaurant-page-actions">
          <button
            type="button"
            className="btn-secondary"
            data-testid="open-morning-stock-btn"
            onClick={() => setMorningOpen(true)}
          >
            Morning Opening Stock
          </button>
          <button
            type="button"
            className="btn-primary"
            data-testid="open-add-dish-modal-btn"
            onClick={() => {
              setEditingItem(null);
              setComposerOpen(true);
            }}
          >
            + Add New Dish
          </button>
        </div>
      </div>

      {message && <div className="portal-success-banner" role="status">{message}</div>}
      {error && <div className="error-banner" role="alert">{error}</div>}

      {stockSummary && !stockSummary.morning_stock_recorded && (
        <div className="allergen-notice-banner" data-testid="morning-stock-banner">
          <span>
            <strong>Morning stock pending:</strong> Confirm today&apos;s opening stock quantities for {stockSummary.business_date} so customers only order what is actually ready.
          </span>
          <button
            type="button"
            className="btn-secondary"
            style={{ minHeight: 34, padding: "0 12px", fontSize: 12.5, whiteSpace: "nowrap" }}
            onClick={() => setMorningOpen(true)}
          >
            Record Opening Stock
          </button>
        </div>
      )}

      {stockSummary && (
        <section className="portal-kpi-strip" aria-label="Menu inventory summary">
          <div className="portal-kpi-card">
            <span className="kpi-label">Active Dishes</span>
            <strong className="kpi-value num">{stockSummary.in_stock_dishes}</strong>
            <span className="kpi-sub num">of {stockSummary.total_dishes} total</span>
          </div>
          <div className="portal-kpi-card">
            <span className="kpi-label">Available Servings</span>
            <strong className="kpi-value num">{stockSummary.total_available_servings}</strong>
            <span className="kpi-sub">Ready for new orders</span>
          </div>
          <div className="portal-kpi-card">
            <span className="kpi-label">Awaiting Pickup</span>
            <strong className="kpi-value num">{stockSummary.total_reserved_servings}</strong>
            <span className="kpi-sub">Reserved by placed orders</span>
          </div>
          <div className="portal-kpi-card">
            <span className="kpi-label">Out / Low Stock</span>
            <strong className="kpi-value num">
              {stockSummary.out_of_stock_dishes} / {stockSummary.low_stock_dishes}
            </strong>
            <span className="kpi-sub">Out-of-stock / ≤ 5 left</span>
          </div>
        </section>
      )}

      <section className="surface-card">
        <div className="portal-table-wrap">
          <table className="portal-table restaurant-responsive-table">
            <thead>
              <tr>
                <th>Dish &amp; AI Dietary Info</th>
                <th>Category</th>
                <th style={{ textAlign: "right" }}>Price</th>
                <th style={{ textAlign: "right" }}>Cost %</th>
                <th style={{ textAlign: "right" }}>Est. Profit</th>
                <th>Stock &amp; Restock</th>
                <th style={{ textAlign: "right" }}>Actions</th>
              </tr>
            </thead>
            <tbody>
              {items.map((item) => {
                const qty = item.stock_quantity ?? 0;
                const reserved = item.reserved_quantity ?? 0;
                const pickedUp = item.picked_up_count ?? 0;
                const isManualOos = Boolean(item.manual_out_of_stock);
                const isLow = item.is_available && !isManualOos && qty > 0 && qty <= 5;
                const badgeClass =
                  !item.is_available || qty <= 0 || isManualOos
                    ? "danger"
                    : isLow
                      ? "amber"
                      : "emerald";
                const badgeLabel = isManualOos
                  ? `Manual OOS (${qty} on shelf)`
                  : qty <= 0
                    ? "0 left · Out of Stock"
                    : isLow
                      ? `Low: ${qty} left`
                      : `${qty} in stock`;

                return (
                  <tr key={item.id} data-testid={`owner-menu-row-${item.id}`}>
                    <td data-label="Dish" data-primary="true" className="restaurant-dish-cell">
                      <div>
                        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                          <span className={item.is_veg ? "fssai-mark veg" : "fssai-mark non-veg"} />
                          <strong>{item.name}</strong>
                        </div>
                        <div className="num muted-copy" style={{ fontSize: 12, marginTop: 3 }}>
                          {item.calories ?? 0} kcal · {item.protein_g ?? 0}g P · {item.carbs_g ?? 0}g C · {item.fat_g ?? 0}g F · {(item.ingredients ?? []).length} ing.
                        </div>
                        {(item.dietary_tags ?? []).length > 0 && (
                          <div className="dietary-tags-row" style={{ marginTop: 5 }}>
                            {(item.dietary_tags ?? []).slice(0, 4).map((tag) => (
                              <span key={tag} className="dietary-tag-pill">
                                {tag}
                              </span>
                            ))}
                          </div>
                        )}
                        {(item.allergens ?? []).length > 0 && (
                          <div style={{ fontSize: 11.5, color: "var(--danger)", fontWeight: 600, marginTop: 4 }}>
                            Allergens: {(item.allergens ?? []).join(", ")}
                          </div>
                        )}
                      </div>
                    </td>
                    <td data-label="Category" className="muted-copy">{item.category}</td>
                    <td data-label="Price" className="num" style={{ textAlign: "right", fontWeight: 700 }}>
                      ₹{item.price}
                    </td>
                    <td data-label="Cost %" className="num" style={{ textAlign: "right" }}>
                      {item.food_cost_pct}%
                    </td>
                    <td data-label="Est. Profit" className="num" style={{ textAlign: "right", color: "var(--brand-strong)", fontWeight: 700 }}>
                      <span>
                        ₹{item.estimated_profit}
                        <span style={{ display: "block", fontSize: 11, color: "var(--muted)", fontWeight: 500 }}>
                          {item.margin_pct}%
                        </span>
                      </span>
                    </td>
                    <td data-label="Stock & Restock" data-stack="true" className="restaurant-stock-cell">
                      <div>
                        <span className={`portal-pill small num ${badgeClass}`} data-testid={`owner-stock-badge-${item.id}`}>
                          {badgeLabel}
                        </span>
                        <div className="num muted-copy" style={{ fontSize: 11.5, marginTop: 4 }}>
                          {reserved} awaiting pickup · {pickedUp} picked up
                        </div>
                        <div className="stock-inline-control">
                          <input
                            type="number"
                            className="field-input num"
                            data-testid={`add-stock-input-${item.id}`}
                            aria-label={`Add stock servings for ${item.name}`}
                            min={1}
                            max={500}
                            value={addQtyDrafts[item.id] ?? 5}
                            onChange={(e) =>
                              setAddQtyDrafts((prev) => ({
                                ...prev,
                                [item.id]: Math.max(1, Number(e.target.value)),
                              }))
                            }
                          />
                          <button
                            type="button"
                            className="btn-secondary"
                            data-testid={`add-stock-btn-${item.id}`}
                            disabled={busyId === item.id}
                            onClick={() => void handleAddStock(item)}
                          >
                            + Add
                          </button>
                        </div>
                      </div>
                    </td>
                    <td data-label="Actions" data-actions="true" className="restaurant-actions-cell" style={{ textAlign: "right" }}>
                      <div className="restaurant-menu-actions">
                        <button
                          type="button"
                          className={`portal-pill small restaurant-row-action-btn ${item.is_available ? "danger" : "emerald"}`}
                          data-testid={`toggle-oos-btn-${item.id}`}
                          style={{ cursor: "pointer", border: "none" }}
                          disabled={busyId === item.id}
                          onClick={() => void handleToggleOos(item)}
                        >
                          {item.is_available ? "Mark Out of Stock" : "Resume In Stock"}
                        </button>
                        <button
                          type="button"
                          className="btn-link-subtle restaurant-row-action-btn"
                          data-testid={`edit-dish-btn-${item.id}`}
                          onClick={() => {
                            setEditingItem(item);
                            setComposerOpen(true);
                          }}
                        >
                          Edit / Ingredients
                        </button>
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </section>

      {token && (
        <>
          <OwnerDishComposerModal
            open={composerOpen}
            restaurantId={restaurantId}
            token={token}
            existingCategories={existingCategories}
            editingItem={editingItem}
            onClose={() => setComposerOpen(false)}
            onSaved={async (msg) => {
              setMessage(msg);
              await loadMenu();
            }}
          />
          <MorningStockModal
            open={morningOpen}
            restaurantId={restaurantId}
            token={token}
            onClose={() => setMorningOpen(false)}
            onSaved={async (msg) => {
              setMessage(msg);
              await loadMenu();
            }}
          />
        </>
      )}
    </div>
  );
}
