"use client";

import { useCallback, useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/hooks/use-auth";
import { MorningStockModal } from "@/components/restaurant/morning-stock-modal";
import type { HandlerMenuItem, MenuStockSummaryDto } from "@/types/restaurant-portal";

export default function HandlerMenuPage() {
  const { user, token } = useAuth();
  const restaurantId = (user?.restaurantMemberships ?? [])[0]?.restaurantId ?? "";

  const [items, setItems] = useState<HandlerMenuItem[]>([]);
  const [stockSummary, setStockSummary] = useState<MenuStockSummaryDto | null>(null);
  const [search, setSearch] = useState("");
  const [addQtyDrafts, setAddQtyDrafts] = useState<Record<string, number>>({});
  const [busyId, setBusyId] = useState<string | null>(null);
  const [morningOpen, setMorningOpen] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadMenu = useCallback(async () => {
    if (!token || !restaurantId) return;
    const [list, summary] = await Promise.all([
      apiFetch<HandlerMenuItem[]>(`/api/restaurant/${restaurantId}/handler/menu`, { token }),
      apiFetch<MenuStockSummaryDto>(`/api/restaurant/${restaurantId}/menu/stock-summary`, { token }),
    ]);
    setItems(list);
    setStockSummary(summary);
  }, [token, restaurantId]);

  useEffect(() => {
    void loadMenu();
  }, [loadMenu]);

  const handleAddStock = async (item: HandlerMenuItem) => {
    if (!token) return;
    const qty = Math.max(1, Number(addQtyDrafts[item.id] ?? 5));
    setBusyId(item.id);
    setError(null);
    setMessage(null);
    try {
      const updated = await apiFetch<HandlerMenuItem>(
        `/api/restaurant/${restaurantId}/menu/${item.id}/stock`,
        {
          method: "POST",
          token,
          body: JSON.stringify({ mode: "ADD", quantity: qty, clear_manual_out_of_stock: true }),
        },
      );
      setItems((prev) => prev.map((i) => (i.id === updated.id ? updated : i)));
      setMessage(`Added ${qty} servings to ${item.name}.`);
      await loadMenu();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not add stock.");
    } finally {
      setBusyId(null);
    }
  };

  const toggle = async (item: HandlerMenuItem) => {
    if (!token) return;
    setBusyId(item.id);
    setError(null);
    setMessage(null);
    try {
      const targetAvailable = !item.is_available;
      const body: Record<string, unknown> = { is_available: targetAvailable };
      if (targetAvailable && (item.stock_quantity ?? 0) <= 0) {
        body.restock_quantity = Math.max(1, Number(addQtyDrafts[item.id] ?? 10));
      }
      const updated = await apiFetch<HandlerMenuItem>(
        `/api/restaurant/${restaurantId}/menu/${item.id}/availability`,
        {
          method: "PATCH",
          token,
          body: JSON.stringify(body),
        },
      );
      setItems((prev) => prev.map((i) => (i.id === updated.id ? updated : i)));
      setMessage(
        targetAvailable
          ? `${item.name} is now back In Stock.`
          : `${item.name} marked Out of Stock.`,
      );
      await loadMenu();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not update dish availability.");
    } finally {
      setBusyId(null);
    }
  };

  const filtered = items.filter(
    (i) =>
      i.name.toLowerCase().includes(search.toLowerCase()) ||
      i.category.toLowerCase().includes(search.toLowerCase()),
  );

  return (
    <div className="portal-page" data-testid="handler-menu-page">
      <div className="page-head">
        <div>
          <h1>Kitchen Dish Stock</h1>
          <p className="muted-copy" style={{ marginTop: 4, fontSize: 14 }}>
            Record morning opening counts, add servings anytime, or manually mark dishes Out of Stock.
          </p>
        </div>
        <div className="restaurant-page-actions restaurant-handler-menu-actions">
          <input
            type="search"
            className="field-input"
            placeholder="Search dishes…"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            style={{ flex: "1 1 180px", minWidth: 160, maxWidth: 280 }}
          />
          <button
            type="button"
            className="btn-primary"
            data-testid="open-morning-stock-btn"
            onClick={() => setMorningOpen(true)}
          >
            Morning Opening Stock
          </button>
        </div>
      </div>

      {message && <div className="portal-success-banner" role="status">{message}</div>}
      {error && <div className="error-banner" role="alert">{error}</div>}

      {stockSummary && !stockSummary.morning_stock_recorded && (
        <div className="allergen-notice-banner" data-testid="morning-stock-banner">
          <span>
            <strong>Morning stock pending:</strong> Confirm today&apos;s opening servings for {stockSummary.business_date}.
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

      <div className="surface-card">
        <div className="portal-table-wrap">
          <table className="portal-table restaurant-responsive-table">
            <thead>
              <tr>
                <th>Dish &amp; Dietary Info</th>
                <th>Category</th>
                <th>Allergens</th>
                <th>Stock &amp; Restock</th>
                <th style={{ textAlign: "right" }}>Status</th>
              </tr>
            </thead>
            <tbody>
              {filtered.map((item) => {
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
                  ? `Manual OOS (${qty})`
                  : qty <= 0
                    ? "0 left"
                    : isLow
                      ? `Low: ${qty} left`
                      : `${qty} in stock`;

                return (
                  <tr key={item.id}>
                    <td data-label="Dish" data-primary="true" className="restaurant-dish-cell">
                      <div>
                        <span style={{ display: "inline-flex", alignItems: "center", gap: 8 }}>
                          <span className={item.is_veg ? "fssai-mark veg" : "fssai-mark non-veg"} />
                          <strong>{item.name}</strong>
                        </span>
                        <div className="num muted-copy" style={{ fontSize: 12, marginTop: 3 }}>
                          {item.calories ?? 0} kcal · {item.protein_g ?? 0}g P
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
                      </div>
                    </td>
                    <td data-label="Category" className="muted-copy">{item.category}</td>
                    <td data-label="Allergens" className="muted-copy" style={{ fontSize: 12.5 }}>
                      {item.allergens.length > 0 ? item.allergens.join(", ") : "None"}
                    </td>
                    <td data-label="Stock & Restock" data-stack="true" className="restaurant-stock-cell">
                      <div>
                        <span className={`portal-pill small num ${badgeClass}`}>
                          {badgeLabel}
                        </span>
                        <div className="num muted-copy" style={{ fontSize: 11.5, marginTop: 4 }}>
                          {reserved} awaiting pickup · {pickedUp} picked up
                        </div>
                        <div className="stock-inline-control">
                          <input
                            type="number"
                            className="field-input num"
                            data-testid={`handler-add-stock-input-${item.id}`}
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
                            data-testid={`handler-add-stock-btn-${item.id}`}
                            disabled={busyId === item.id}
                            onClick={() => void handleAddStock(item)}
                          >
                            + Add
                          </button>
                        </div>
                      </div>
                    </td>
                    <td data-label="Status" data-actions="true" style={{ textAlign: "right" }}>
                      <button
                        type="button"
                        className={`portal-pill restaurant-row-action-btn ${item.is_available ? "emerald" : "danger"}`}
                        data-testid={`handler-toggle-oos-btn-${item.id}`}
                        style={{ cursor: "pointer", border: "none" }}
                        disabled={busyId === item.id}
                        onClick={() => void toggle(item)}
                      >
                        {item.is_available ? "Mark Out of Stock" : "Resume In Stock"}
                      </button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>

      {token && (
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
      )}
    </div>
  );
}
