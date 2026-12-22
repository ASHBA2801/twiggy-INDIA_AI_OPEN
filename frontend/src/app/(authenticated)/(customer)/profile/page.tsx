"use client";

import { Suspense, useEffect, useState, type FormEvent } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/hooks/use-auth";
import { useCart } from "@/providers/cart-provider";
import { usePwa } from "@/providers/pwa-provider";
import type { CustomerProfile } from "@/types/customer";
import { DownloadIcon, MapPinIcon } from "@/components/customer/icons";
import { McpConnectorsHub } from "@/components/customer/mcp-connectors-hub";
import { SessionCachePanel } from "@/components/auth/session-cache-panel";

type ProfileTab = "overview" | "addresses" | "preferences" | "settings";

function parseProfileTab(value: string | null): ProfileTab {
  if (value === "addresses" || value === "preferences" || value === "settings") {
    return value;
  }
  return "overview";
}

const ALLERGENS = ["Dairy", "Gluten", "Peanuts", "Tree Nuts", "Soy", "Sesame", "Eggs", "Fish", "Shellfish"];
const DIETS = [
  { value: "ANY", label: "Everything" },
  { value: "VEG", label: "Vegetarian" },
  { value: "VEGAN", label: "Vegan" },
  { value: "HIGH_PROTEIN", label: "High Protein" },
  { value: "EGGETARIAN", label: "Eggetarian" },
];

function ProfilePageInner() {
  const { token, logout, refreshUser } = useAuth();
  const router = useRouter();
  const searchParams = useSearchParams();
  const { addresses, refreshAddresses, showToast } = useCart();
  const { canInstall, isInstalled, promptInstall } = usePwa();

  const [tab, setTab] = useState<ProfileTab>(() => parseProfileTab(searchParams.get("tab")));

  useEffect(() => {
    const paramTab = searchParams.get("tab");
    if (paramTab) {
      setTab(parseProfileTab(paramTab));
    }
  }, [searchParams]);

  const selectTab = (next: ProfileTab) => {
    setTab(next);
    router.replace(next === "overview" ? "/profile" : `/profile?tab=${next}`, { scroll: false });
  };
  const [profile, setProfile] = useState<CustomerProfile | null>(null);
  const [fullName, setFullName] = useState("");
  const [phone, setPhone] = useState("");
  const [diet, setDiet] = useState("ANY");
  const [allergens, setAllergens] = useState<string[]>([]);
  const [allergenIngredients, setAllergenIngredients] = useState<string[]>([]);
  const [ingredientDraft, setIngredientDraft] = useState("");
  const [spiceLevel, setSpiceLevel] = useState("MEDIUM");
  const [budget, setBudget] = useState(450);

  const [addrLabel, setAddrLabel] = useState("Home");
  const [addrLine1, setAddrLine1] = useState("");
  const [addrArea, setAddrArea] = useState("");
  const [addrPincode, setAddrPincode] = useState("560038");

  useEffect(() => {
    if (!token) return;
    apiFetch<CustomerProfile>("/api/customer/profile", { token }).then((p) => {
      setProfile(p);
      setFullName(p.full_name);
      setPhone(p.phone);
      setDiet(p.diet_preference);
      setAllergens(p.allergens);
      setAllergenIngredients(p.allergen_ingredients ?? []);
      setSpiceLevel(p.spice_level);
      setBudget(p.default_budget);
    });
  }, [token]);

  const mergeIngredientInput = (base: string[], raw: string): string[] => {
    const seen = new Set(base.map((x) => x.toLowerCase()));
    const next = [...base];
    for (const part of raw.split(",")) {
      const cleaned = part.replace(/\s+/g, " ").trim();
      if (!cleaned) continue;
      const key = cleaned.toLowerCase();
      if (seen.has(key)) continue;
      seen.add(key);
      next.push(cleaned);
    }
    return next;
  };

  const persistAllergenIngredients = async (nextIngredients: string[]) => {
    setAllergenIngredients(nextIngredients);
    if (!token) return;
    const updated = await apiFetch<CustomerProfile>("/api/customer/profile", {
      method: "PATCH",
      token,
      body: JSON.stringify({ allergen_ingredients: nextIngredients }),
    });
    setProfile(updated);
    setAllergenIngredients(updated.allergen_ingredients ?? []);
    showToast("Allergen ingredients updated");
  };

  const handleAddAllergenIngredient = async () => {
    if (!ingredientDraft.trim()) return;
    const next = mergeIngredientInput(allergenIngredients, ingredientDraft);
    setIngredientDraft("");
    await persistAllergenIngredients(next);
  };

  const handleRemoveAllergenIngredient = async (name: string) => {
    const next = allergenIngredients.filter((item) => item !== name);
    await persistAllergenIngredients(next);
  };

  const saveProfile = async (e: FormEvent) => {
    e.preventDefault();
    if (!token) return;
    const mergedIngredients = ingredientDraft.trim()
      ? mergeIngredientInput(allergenIngredients, ingredientDraft)
      : allergenIngredients;
    if (ingredientDraft.trim()) {
      setIngredientDraft("");
      setAllergenIngredients(mergedIngredients);
    }
    const updated = await apiFetch<CustomerProfile>("/api/customer/profile", {
      method: "PATCH",
      token,
      body: JSON.stringify({
        full_name: fullName,
        phone,
        diet_preference: diet,
        allergens,
        allergen_ingredients: mergedIngredients,
        spice_level: spiceLevel,
        default_budget: budget,
      }),
    });
    setProfile(updated);
    setAllergenIngredients(updated.allergen_ingredients ?? []);
    await refreshUser();
    showToast("Profile saved");
  };

  const renderAllergenIngredientsEditor = (inputId: string) => (
    <div className="allergen-editor-block" data-testid="allergen-ingredients-section">
      <div className="allergen-editor-head">
        <div>
          <h2 style={{ margin: 0, fontSize: 17 }}>Allergen Ingredients</h2>
          <p className="muted-copy" style={{ marginTop: 4, fontSize: 13 }}>
            Add specific ingredients you are allergic to (for example Ghee, Coconut, Garlic, or Pineapple).
            Dishes containing them will be greyed out on menus, and adding one shows an allergen warning in your cart.
          </p>
        </div>
      </div>

      <div className="allergen-input-row">
        <label htmlFor={inputId} className="sr-only">
          Add allergen ingredient
        </label>
        <input
          id={inputId}
          type="text"
          className="field-input"
          data-testid="allergen-ingredient-input"
          placeholder="e.g., Ghee, Coconut, Garlic, Pineapple"
          value={ingredientDraft}
          onChange={(e) => setIngredientDraft(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter") {
              e.preventDefault();
              void handleAddAllergenIngredient();
            }
          }}
        />
        <button
          type="button"
          className="btn-secondary"
          data-testid="add-allergen-ingredient-btn"
          onClick={() => void handleAddAllergenIngredient()}
        >
          Add ingredient
        </button>
      </div>

      {allergenIngredients.length > 0 ? (
        <div className="allergen-chip-list" aria-label="Saved allergen ingredients">
          {allergenIngredients.map((ing) => (
            <span
              key={ing}
              className="allergen-chip-removable"
              data-testid={`allergen-ingredient-chip-${ing}`}
            >
              <span>{ing}</span>
              <button
                type="button"
                aria-label={`Remove allergen ingredient ${ing}`}
                onClick={() => void handleRemoveAllergenIngredient(ing)}
              >
                ×
              </button>
            </span>
          ))}
        </div>
      ) : (
        <p className="muted-copy" style={{ fontSize: 12.5 }}>
          No specific allergen ingredients added yet.
        </p>
      )}
    </div>
  );

  const toggleAllergen = (name: string) => {
    setAllergens((prev) =>
      prev.includes(name) ? prev.filter((a) => a !== name) : [...prev, name],
    );
  };

  const handleAddAddress = async (e: FormEvent) => {
    e.preventDefault();
    if (!token) return;
    await apiFetch("/api/customer/addresses", {
      method: "POST",
      token,
      body: JSON.stringify({
        label: addrLabel,
        line1: addrLine1,
        area: addrArea,
        city: "Bengaluru",
        pincode: addrPincode,
        is_default: true,
      }),
    });
    setAddrLine1("");
    setAddrArea("");
    await refreshAddresses();
    showToast("Address saved");
  };

  const handleDeleteAddress = async (id: string) => {
    if (!token) return;
    await apiFetch(`/api/customer/addresses/${id}`, { method: "DELETE", token });
    await refreshAddresses();
    showToast("Address deleted");
  };

  return (
    <div className="page-container">
      <div className="page-head">
        <div>
          <h1>{profile?.full_name || "Your profile"}</h1>
          <p className="muted-copy" style={{ marginTop: 4, fontSize: 14 }}>
            {profile?.email}
          </p>
        </div>
        <button
          type="button"
          className="btn-secondary"
          onClick={() => {
            void logout().finally(() => router.push("/login?reason=signed_out"));
          }}
        >
          Sign out
        </button>
      </div>

      <div className="profile-tabs" role="tablist" aria-label="Profile sections">
        <button
          type="button"
          role="tab"
          aria-selected={tab === "overview"}
          className={`chip${tab === "overview" ? " active" : ""}`}
          onClick={() => selectTab("overview")}
        >
          Profile Details
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={tab === "addresses"}
          className={`chip${tab === "addresses" ? " active" : ""}`}
          onClick={() => selectTab("addresses")}
        >
          Saved Addresses ({addresses.length})
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={tab === "preferences"}
          className={`chip${tab === "preferences" ? " active" : ""}`}
          onClick={() => selectTab("preferences")}
        >
          Dietary &amp; Allergens
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={tab === "settings"}
          className={`chip${tab === "settings" ? " active" : ""}`}
          onClick={() => selectTab("settings")}
          data-testid="tab-app-settings"
        >
          App Settings
        </button>
      </div>

      {tab === "overview" && (
        <div style={{ display: "flex", flexDirection: "column", gap: 16, maxWidth: 640 }}>
          <form onSubmit={(e) => void saveProfile(e)} className="surface-card" style={{ display: "flex", flexDirection: "column", gap: 14 }}>
            <h2 style={{ margin: 0, fontSize: 18 }}>Personal Details</h2>
            <div className="field-group">
              <label htmlFor="prof-name">Full name</label>
              <input
                id="prof-name"
                className="field-input"
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
              />
            </div>
            <div className="field-group">
              <label htmlFor="prof-phone">Phone number</label>
              <input
                id="prof-phone"
                className="field-input"
                value={phone}
                onChange={(e) => setPhone(e.target.value)}
              />
            </div>
            <button type="submit" className="btn-primary" style={{ width: "fit-content" }}>
              Save changes
            </button>
          </form>

          <section className="surface-card" aria-label="Allergen ingredients">
            {renderAllergenIngredientsEditor("allergen-ingredient-input")}
          </section>

          <section
            className="surface-card"
            style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 14, flexWrap: "wrap" }}
            aria-label="Connect external AI assistants"
          >
            <div style={{ minWidth: 220, flex: 1 }}>
              <h2 style={{ margin: 0, fontSize: 17 }}>Connect ChatGPT, Gemini &amp; Claude</h2>
              <p className="muted-copy" style={{ margin: "4px 0 0", fontSize: 13.5, lineHeight: 1.45 }}>
                Get a 1-click private link to browse menus, check your cart, and track Twiggy orders from your favorite AI assistant.
              </p>
            </div>
            <button
              type="button"
              className="btn-secondary"
              onClick={() => selectTab("settings")}
            >
              Set Up in 1 Click →
            </button>
          </section>
        </div>
      )}

      {tab === "addresses" && (
        <div style={{ display: "grid", gap: 16, maxWidth: 680 }}>
          {addresses.map((addr) => (
            <div
              key={addr.id}
              className="surface-card"
              style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 12 }}
            >
              <div>
                <div style={{ display: "flex", alignItems: "center", gap: 6, fontWeight: 700 }}>
                  <MapPinIcon size={15} /> {addr.label}
                  {addr.is_default && (
                    <span className="chip active" style={{ minHeight: 24, fontSize: 11, padding: "0 8px" }}>
                      Default
                    </span>
                  )}
                </div>
                <p className="muted-copy" style={{ marginTop: 4, fontSize: 13.5 }}>
                  {addr.line1}, {addr.area}, {addr.city} – {addr.pincode}
                </p>
              </div>
              <button
                type="button"
                className="btn-danger"
                style={{ minHeight: 36, fontSize: 12.5, padding: "0 12px" }}
                onClick={() => void handleDeleteAddress(addr.id)}
              >
                Delete
              </button>
            </div>
          ))}

          <form onSubmit={(e) => void handleAddAddress(e)} className="surface-card" style={{ display: "flex", flexDirection: "column", gap: 12 }}>
            <h2 style={{ margin: 0, fontSize: 17 }}>Add new address</h2>
            <div className="address-form-two-col">
              <div className="field-group">
                <label htmlFor="addr-label">Label</label>
                <input
                  id="addr-label"
                  className="field-input"
                  value={addrLabel}
                  onChange={(e) => setAddrLabel(e.target.value)}
                  required
                />
              </div>
              <div className="field-group">
                <label htmlFor="addr-pin">Pincode</label>
                <input
                  id="addr-pin"
                  className="field-input"
                  value={addrPincode}
                  onChange={(e) => setAddrPincode(e.target.value)}
                  required
                />
              </div>
            </div>
            <div className="field-group">
              <label htmlFor="addr-line1">Flat / Street</label>
              <input
                id="addr-line1"
                className="field-input"
                placeholder="e.g., 14, 4th Cross, Koramangala"
                value={addrLine1}
                onChange={(e) => setAddrLine1(e.target.value)}
                required
              />
            </div>
            <div className="field-group">
              <label htmlFor="addr-area">Area</label>
              <input
                id="addr-area"
                className="field-input"
                placeholder="Indiranagar"
                value={addrArea}
                onChange={(e) => setAddrArea(e.target.value)}
                required
              />
            </div>
            <button type="submit" className="btn-primary" style={{ width: "fit-content" }}>
              Save address
            </button>
          </form>
        </div>
      )}

      {tab === "preferences" && (
        <form onSubmit={(e) => void saveProfile(e)} className="surface-card" style={{ maxWidth: 640, display: "flex", flexDirection: "column", gap: 18 }}>
          <div>
            <h2 style={{ margin: "0 0 8px", fontSize: 17 }}>Dietary Preference</h2>
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
              {DIETS.map((d) => (
                <button
                  key={d.value}
                  type="button"
                  className={`chip${diet === d.value ? " active" : ""}`}
                  onClick={() => setDiet(d.value)}
                >
                  {d.label}
                </button>
              ))}
            </div>
          </div>

          <div>
            <h2 style={{ margin: "0 0 8px", fontSize: 17 }}>Allergens to Flag</h2>
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
              {ALLERGENS.map((a) => (
                <button
                  key={a}
                  type="button"
                  className={`chip${allergens.includes(a) ? " active" : ""}`}
                  onClick={() => toggleAllergen(a)}
                >
                  {a}
                </button>
              ))}
            </div>
          </div>

          {renderAllergenIngredientsEditor("allergen-ingredient-input-prefs")}

          <div>
            <h2 style={{ margin: "0 0 8px", fontSize: 17 }}>Spice Tolerance</h2>
            <div style={{ display: "flex", gap: 8 }}>
              {["MILD", "MEDIUM", "HOT"].map((s) => (
                <button
                  key={s}
                  type="button"
                  className={`chip${spiceLevel === s ? " active" : ""}`}
                  onClick={() => setSpiceLevel(s)}
                >
                  {s}
                </button>
              ))}
            </div>
          </div>

          <div className="field-group" style={{ maxWidth: 260 }}>
            <label htmlFor="pref-budget">Default Meal Budget (₹)</label>
            <input
              id="pref-budget"
              type="number"
              min={100}
              max={5000}
              step={50}
              className="field-input num"
              value={budget}
              onChange={(e) => setBudget(Number(e.target.value))}
            />
          </div>

          <button type="submit" className="btn-primary" style={{ width: "fit-content" }}>
            Save preferences
          </button>
        </form>
      )}

      {tab === "settings" && (
        <div style={{ display: "flex", flexDirection: "column", gap: 20, maxWidth: 960 }}>
          <div className="settings-quick-grid">
            <div className="surface-card" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
              <h2 style={{ margin: 0, fontSize: 17 }}>Install Twiggy PWA</h2>
              <p className="muted-copy" style={{ margin: 0, fontSize: 13.5, lineHeight: 1.5 }}>
                {isInstalled
                  ? "Twiggy is installed as a standalone app on this device."
                  : "Install Twiggy on your home screen for faster launching and offline shell caching."}
              </p>
              {canInstall && (
                <button
                  type="button"
                  className="btn-primary"
                  style={{ width: "fit-content" }}
                  onClick={() => void promptInstall()}
                >
                  <DownloadIcon size={16} />
                  Install Twiggy App
                </button>
              )}
            </div>

            <div className="surface-card" style={{ display: "flex", flexDirection: "column", justifyContent: "space-between", gap: 12 }}>
              <div>
                <h2 style={{ margin: 0, fontSize: 17 }}>Support &amp; Orders</h2>
                <p className="muted-copy" style={{ margin: "6px 0 0", fontSize: 13.5, lineHeight: 1.5 }}>
                  Raise complaints directly, track service requests, or review past orders.
                </p>
              </div>
              <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                <Link href="/support" className="btn-primary">
                  Open Support Desk
                </Link>
                <Link href="/orders" className="btn-secondary">
                  View Orders
                </Link>
              </div>
            </div>
          </div>

          <SessionCachePanel />

          <McpConnectorsHub />
        </div>
      )}
    </div>
  );
}

export default function ProfilePage() {
  return (
    <Suspense
      fallback={
        <div className="page-container">
          <div className="surface-card">Loading profile settings…</div>
        </div>
      }
    >
      <ProfilePageInner />
    </Suspense>
  );
}
