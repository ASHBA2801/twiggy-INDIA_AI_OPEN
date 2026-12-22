"use client";

import { GenieSidePanel } from "@/components/customer/genie-side-panel";
import { useGenie } from "@/providers/genie-provider";

export default function GeniePage() {
  const { profileSummary, providerStatus } = useGenie();

  return (
    <div className="page-container">
      <div className="page-head">
        <div>
          <h1>Genie Assistant</h1>
          <p className="muted-copy" style={{ marginTop: 4, fontSize: 14 }}>
            Permission-gated smart ordering, AI-enhanced food reviews, cart actions, and personalized recommendations.
          </p>
        </div>
        {providerStatus && (
          <span className="genie-provider-pill">
            {providerStatus.active_mode === "gemini_with_openrouter_failsafe"
              ? `Primary: ${providerStatus.primary_model} · Backup: OpenRouter`
              : providerStatus.active_mode === "gemini_only"
                ? `Primary: ${providerStatus.primary_model}`
                : providerStatus.active_mode === "openrouter_only"
                  ? `Backup: ${providerStatus.failsafe_model}`
                  : "Local smart recommender active"}
          </span>
        )}
      </div>

      {profileSummary && (
        <div className="surface-card genie-profile-strip">
          <div className="genie-profile-item">
            <span className="muted-copy">Diet</span>
            <strong>{profileSummary.diet_preference}</strong>
          </div>
          <div className="genie-profile-item">
            <span className="muted-copy">Spice</span>
            <strong>{profileSummary.spice_level}</strong>
          </div>
          <div className="genie-profile-item">
            <span className="muted-copy">Budget</span>
            <strong className="num">₹{profileSummary.default_budget}</strong>
          </div>
          <div className="genie-profile-item">
            <span className="muted-copy">Allergens tracked</span>
            <strong className="num">{profileSummary.allergens_count}</strong>
          </div>
        </div>
      )}

      <GenieSidePanel variant="page" />

      <div className="surface-card" style={{ display: "grid", gap: 8 }}>
        <h2 style={{ margin: 0, fontSize: 16 }}>Permission-gated actions on Genie</h2>
        <p className="muted-copy" style={{ margin: 0, fontSize: 13.5, lineHeight: 1.55 }}>
          Ask Genie to order food by spice, budget, history, and speed, enhance &amp; post food
          reviews, apply coupons, reorder past meals, report order issues, cancel eligible orders,
          or update your profile. Every action waits for your explicit approval before executing.
        </p>
      </div>
    </div>
  );
}
