"use client";

import Link from "next/link";
import { GenieSidePanel } from "@/components/customer/genie-side-panel";
import { useGenie } from "@/providers/genie-provider";
import {
  BoltIcon,
  FlameIcon,
  SettingsIcon,
  ShieldCheckIcon,
  SupportIcon,
  WalletIcon,
} from "@/components/customer/icons";

const PLAYBOOKS = [
  {
    id: "smart",
    title: "Autonomous smart order",
    description: "Pick the fastest match by budget, spice, and history — approved by you first.",
    prompt: "Order spicy food ~₹300 fast",
    icon: FlameIcon,
  },
  {
    id: "protein",
    title: "High-protein picks",
    description: "Filter dishes by protein target while respecting your dietary rules.",
    prompt: "High protein mild dishes",
    icon: BoltIcon,
  },
  {
    id: "coupon",
    title: "Best coupon & cart check",
    description: "Preview your current bill and apply the highest eligible savings.",
    prompt: "Apply best coupon",
    icon: WalletIcon,
  },
  {
    id: "support",
    title: "Check support requests",
    description: "Ask Genie for the status of open complaints or service requests.",
    prompt: "Track my support tickets",
    icon: SupportIcon,
  },
] as const;

export default function GeniePage() {
  const {
    profileSummary,
    providerStatus,
    rememberedPreferences,
    isSending,
    clearMemory,
    sendMessage,
  } = useGenie();

  return (
    <div className="page-container genie-studio-container">
      <div className="page-head">
        <div>
          <h1>Genie Studio</h1>
          <p className="muted-copy" style={{ marginTop: 4, fontSize: 14 }}>
            Your full-screen food concierge with permission-gated ordering, review enhancement, and
            live tracking.
          </p>
        </div>
        {providerStatus && (
          <span className="genie-model-pill">
            {providerStatus.active_mode === "gemini_with_openrouter_failsafe"
              ? `${providerStatus.primary_model} · Backup ready`
              : providerStatus.active_mode === "gemini_only"
                ? providerStatus.primary_model
                : providerStatus.active_mode === "openrouter_only"
                  ? `Backup: ${providerStatus.failsafe_model}`
                  : "Smart Engine active"}
          </span>
        )}
      </div>

      <div className="genie-studio-grid">
        <div className="genie-studio-main">
          <GenieSidePanel variant="page" />
        </div>

        <aside className="genie-studio-sidebar" aria-label="Genie context and playbooks">
          {/* Taste & Safety Profile */}
          <section className="surface-card genie-side-card">
            <div className="genie-side-card-head">
              <h2>Taste &amp; Safety Profile</h2>
              <Link href="/profile?tab=preferences" className="btn-link-subtle">
                Edit
              </Link>
            </div>
            {profileSummary ? (
              <div className="genie-profile-grid">
                <div className="genie-stat-cell">
                  <span>Diet</span>
                  <strong>{profileSummary.diet_preference}</strong>
                </div>
                <div className="genie-stat-cell">
                  <span>Spice</span>
                  <strong>{profileSummary.spice_level}</strong>
                </div>
                <div className="genie-stat-cell">
                  <span>Budget</span>
                  <strong className="num">₹{profileSummary.default_budget}</strong>
                </div>
                <div className="genie-stat-cell">
                  <span>Allergens</span>
                  <strong className="num">{profileSummary.allergens_count}</strong>
                </div>
              </div>
            ) : (
              <p className="muted-copy" style={{ margin: 0, fontSize: 13 }}>
                Loading your profile preferences…
              </p>
            )}

            {rememberedPreferences.length > 0 && (
              <div className="genie-side-memory">
                <div className="genie-side-card-head">
                  <span style={{ fontSize: 12, fontWeight: 700, color: "var(--muted)" }}>
                    Active session memory
                  </span>
                  <button
                    type="button"
                    className="genie-inline-link-btn"
                    onClick={() => void clearMemory()}
                    disabled={isSending}
                  >
                    Reset
                  </button>
                </div>
                <div className="genie-memory-wrap">
                  {rememberedPreferences.map((pref) => (
                    <span key={pref} className="genie-memory-chip">
                      {pref}
                    </span>
                  ))}
                </div>
              </div>
            )}
          </section>

          {/* 1-Tap Concierge Playbooks */}
          <section className="surface-card genie-side-card">
            <div className="genie-side-card-head">
              <h2>Concierge Playbooks</h2>
            </div>
            <div className="genie-playbook-list">
              {PLAYBOOKS.map((pb) => {
                const Icon = pb.icon;
                return (
                  <button
                    key={pb.id}
                    type="button"
                    className="genie-playbook-btn"
                    onClick={() => void sendMessage(pb.prompt)}
                    disabled={isSending}
                  >
                    <span className="genie-intent-icon" aria-hidden="true">
                      <Icon size={15} />
                    </span>
                    <span className="genie-playbook-copy">
                      <strong>{pb.title}</strong>
                      <span>{pb.description}</span>
                    </span>
                  </button>
                );
              })}
            </div>
          </section>

          {/* Safety & Quick Links */}
          <section className="surface-card genie-side-card">
            <div className="genie-safety-note">
              <ShieldCheckIcon size={17} />
              <p>
                Every order, cancellation, review, or profile change waits for your explicit
                approval before executing.
              </p>
            </div>
            <div className="genie-side-links">
              <Link href="/support" className="btn-secondary" style={{ width: "100%", justifyContent: "flex-start" }}>
                <SupportIcon size={15} />
                Open Support Desk
              </Link>
              <Link
                href="/profile?tab=settings#mcp-settings"
                className="btn-ghost"
                style={{ width: "100%", justifyContent: "flex-start" }}
              >
                <SettingsIcon size={15} />
                Connect ChatGPT, Gemini &amp; Claude →
              </Link>
            </div>
          </section>
        </aside>
      </div>
    </div>
  );
}
