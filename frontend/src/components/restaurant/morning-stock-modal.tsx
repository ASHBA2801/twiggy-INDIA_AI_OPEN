"use client";

import { useEffect, useState, type FormEvent } from "react";
import { apiFetch } from "@/lib/api";
import { CloseIcon } from "@/components/customer/icons";
import type { HandlerMenuItem } from "@/types/restaurant-portal";

export function MorningStockModal({
  open,
  restaurantId,
  token,
  openKitchenOnSubmit = false,
  onClose,
  onSaved,
}: {
  open: boolean;
  restaurantId: string;
  token: string;
  openKitchenOnSubmit?: boolean;
  onClose: () => void;
  onSaved: (message: string) => Promise<void> | void;
}) {
  const [items, setItems] = useState<HandlerMenuItem[]>([]);
  const [quantities, setQuantities] = useState<Record<string, number>>({});
  const [manualOos, setManualOos] = useState<Record<string, boolean>>({});
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!open || !token || !restaurantId) return;
    setLoading(true);
    setError(null);
    apiFetch<HandlerMenuItem[]>(`/api/restaurant/${restaurantId}/handler/menu`, { token })
      .then((list) => {
        setItems(list);
        const qMap: Record<string, number> = {};
        const oosMap: Record<string, boolean> = {};
        for (const item of list) {
          qMap[item.id] = item.stock_quantity ?? 25;
          oosMap[item.id] = Boolean(item.manual_out_of_stock);
        }
        setQuantities(qMap);
        setManualOos(oosMap);
      })
      .catch((err) => {
        setError(err instanceof Error ? err.message : "Could not load menu dishes.");
      })
      .finally(() => setLoading(false));
  }, [open, token, restaurantId]);

  useEffect(() => {
    if (!open) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, onClose]);

  if (!open) return null;

  const filtered = items.filter(
    (item) =>
      item.name.toLowerCase().includes(search.toLowerCase()) ||
      item.category.toLowerCase().includes(search.toLowerCase()),
  );

  const setAll = (val: number) => {
    setQuantities((prev) => {
      const next = { ...prev };
      for (const item of items) {
        next[item.id] = val;
      }
      return next;
    });
  };

  const addAll = (delta: number) => {
    setQuantities((prev) => {
      const next = { ...prev };
      for (const item of items) {
        next[item.id] = Math.max(0, (next[item.id] ?? 0) + delta);
      }
      return next;
    });
  };

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (items.length === 0) return;
    setSaving(true);
    setError(null);
    try {
      const res = await apiFetch<{
        updated_count: number;
        is_open: boolean;
      }>(`/api/restaurant/${restaurantId}/menu/opening-stock`, {
        method: "POST",
        token,
        body: JSON.stringify({
          items: items.map((item) => ({
            menu_item_id: item.id,
            stock_quantity: Math.max(0, Number(quantities[item.id] ?? 0)),
            manual_out_of_stock: Boolean(manualOos[item.id]),
          })),
          open_kitchen: openKitchenOnSubmit,
        }),
      });
      if (typeof window !== "undefined") {
        window.dispatchEvent(new Event("twiggy:stock-updated"));
      }
      await onSaved(
        openKitchenOnSubmit && res.is_open
          ? `Morning stock recorded for ${res.updated_count} dishes and kitchen is now OPEN.`
          : `Morning opening stock recorded for ${res.updated_count} dishes.`,
      );
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save morning opening stock.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div
      className="modal-backdrop"
      role="dialog"
      aria-modal="true"
      aria-labelledby="morning-stock-title"
      data-testid="morning-stock-modal"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div className="modal-sheet owner-dish-modal">
        <div style={{ display: "flex", alignItems: "flex-start", justifyContent: "space-between", gap: 12 }}>
          <div>
            <h2 id="morning-stock-title" style={{ margin: "0 0 4px", fontSize: 20 }}>
              {openKitchenOnSubmit ? "Open Store · Morning Opening Stock" : "Morning Opening Stock"}
            </h2>
            <p className="muted-copy" style={{ fontSize: 13.5, margin: 0 }}>
              Confirm available servings for each dish before taking orders. Stock reduces automatically when orders are placed and picked up by delivery partners.
            </p>
          </div>
          <button
            type="button"
            className="btn-ghost"
            onClick={onClose}
            aria-label="Close morning stock modal"
            style={{ minHeight: 38, width: 38, padding: 0 }}
          >
            <CloseIcon size={20} />
          </button>
        </div>

        {error && <div className="error-banner" role="alert">{error}</div>}

        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 8, flexWrap: "wrap" }}>
          <input
            type="search"
            className="field-input"
            placeholder="Filter dishes…"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            style={{ maxWidth: 240, minHeight: 36 }}
          />
          <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
            <button type="button" className="chip" onClick={() => setAll(25)}>
              Set all 25
            </button>
            <button type="button" className="chip" onClick={() => setAll(40)}>
              Set all 40
            </button>
            <button type="button" className="chip" onClick={() => addAll(10)}>
              +10 to all
            </button>
          </div>
        </div>

        <form onSubmit={(e) => void handleSubmit(e)} style={{ display: "flex", flexDirection: "column", gap: 14 }}>
          {loading ? (
            <p className="muted-copy">Loading dishes…</p>
          ) : (
            <div className="portal-table-wrap" style={{ maxHeight: 380, overflowY: "auto" }}>
              <table className="portal-table">
                <thead>
                  <tr>
                    <th>Dish</th>
                    <th>Category</th>
                    <th style={{ textAlign: "right" }}>Opening Stock</th>
                    <th style={{ textAlign: "right" }}>Hold Out-of-Stock</th>
                  </tr>
                </thead>
                <tbody>
                  {filtered.map((item) => (
                    <tr key={item.id}>
                      <td>
                        <span style={{ display: "inline-flex", alignItems: "center", gap: 8 }}>
                          <span className={item.is_veg ? "fssai-mark veg" : "fssai-mark non-veg"} />
                          <strong>{item.name}</strong>
                        </span>
                      </td>
                      <td className="muted-copy">{item.category}</td>
                      <td style={{ textAlign: "right" }}>
                        <input
                          type="number"
                          className="field-input num"
                          data-testid={`opening-stock-input-${item.id}`}
                          aria-label={`Opening stock for ${item.name}`}
                          min={0}
                          max={5000}
                          value={quantities[item.id] ?? 0}
                          onChange={(e) =>
                            setQuantities((prev) => ({
                              ...prev,
                              [item.id]: Math.max(0, Number(e.target.value)),
                            }))
                          }
                          style={{ width: 92, minHeight: 36, textAlign: "right", display: "inline-block" }}
                        />
                      </td>
                      <td style={{ textAlign: "right" }}>
                        <input
                          type="checkbox"
                          aria-label={`Hold ${item.name} out of stock`}
                          checked={Boolean(manualOos[item.id])}
                          onChange={(e) =>
                            setManualOos((prev) => ({ ...prev, [item.id]: e.target.checked }))
                          }
                        />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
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
              data-testid="submit-morning-stock-btn"
              disabled={saving || loading || items.length === 0}
            >
              {saving
                ? "Saving…"
                : openKitchenOnSubmit
                  ? "Confirm Stock & Open Kitchen"
                  : "Save Opening Stock"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
