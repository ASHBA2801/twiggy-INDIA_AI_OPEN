"use client";

import { useState, type FormEvent } from "react";
import Link from "next/link";
import { useGenie } from "@/providers/genie-provider";
import type { GenieDishRecommendation, GeniePendingAction } from "@/types/customer";
import { CloseIcon, SendIcon, SparkleIcon } from "@/components/customer/icons";

const QUICK_PROMPTS = [
  "Order spicy food ~₹300 fast",
  "Recommend food for me",
  "Veg food under ₹200",
  "High protein mild dishes",
  "Track my order",
];

function providerBadgeLabel(
  providerUsed?: string,
  fallbackTriggered?: boolean,
  activeMode?: string,
): string {
  if (providerUsed === "gemini") return "Gemini Flash-Lite";
  if (providerUsed === "openrouter") {
    return fallbackTriggered ? "OpenRouter Failsafe" : "OpenRouter";
  }
  if (providerUsed === "local_fallback") return "Smart Recommender";
  if (activeMode === "gemini_with_openrouter_failsafe") return "Gemini + Failsafe";
  if (activeMode === "gemini_only") return "Gemini Flash-Lite";
  if (activeMode === "openrouter_only") return "OpenRouter Failsafe";
  return "Smart Recommender";
}

function DishRecommendationCard({
  dish,
  onAdd,
}: {
  dish: GenieDishRecommendation;
  onAdd: (d: GenieDishRecommendation) => void;
}) {
  return (
    <div className="genie-rec-card" data-testid={`genie-rec-card-${dish.dish_id}`}>
      <div className="genie-rec-top">
        <div className="genie-rec-title-wrap">
          <span
            className={`fssai-dot ${dish.is_veg ? "veg" : "non-veg"}`}
            aria-label={dish.is_veg ? "Vegetarian" : "Non-vegetarian"}
          />
          <Link href={dish.href} className="genie-rec-title">
            {dish.dish_name}
          </Link>
        </div>
        <span className="num genie-rec-price">₹{dish.price}</span>
      </div>

      <div className="genie-rec-meta">
        <span>{dish.restaurant_name}</span>
        <span className="num">
          ★ {dish.rating.toFixed(1)} · {dish.delivery_time_mins}m
        </span>
      </div>

      <div className="genie-rec-macros num">
        <span>{dish.calories} kcal</span>
        <span>{dish.protein_g}g protein</span>
        <span>{dish.spice_level}</span>
      </div>

      {dish.has_allergen_warning && dish.matched_allergens.length > 0 && (
        <div className="genie-rec-allergen">
          Allergen: {dish.matched_allergens.join(", ")}
        </div>
      )}

      <div className="genie-rec-footer">
        <div className="genie-rec-reasons">
          {dish.match_reasons.slice(0, 2).map((reason) => (
            <span key={reason} className="genie-reason-pill">
              {reason}
            </span>
          ))}
        </div>
        <button
          type="button"
          className="genie-add-btn"
          data-testid={`genie-add-dish-${dish.dish_id}`}
          onClick={() => onAdd(dish)}
        >
          + Add
        </button>
      </div>
    </div>
  );
}

function GeniePermissionCard({
  action,
  isBusy,
  onConfirm,
}: {
  action: GeniePendingAction;
  isBusy: boolean;
  onConfirm: (
    actionId: string,
    decision: "APPROVE" | "REJECT",
    edits?: { editedComment?: string; editedRating?: number },
  ) => void;
}) {
  const [isEditingReview, setIsEditingReview] = useState(false);
  const [editedComment, setEditedComment] = useState(
    action.editable_review?.enhanced_comment ?? "",
  );
  const [editedRating, setEditedRating] = useState(
    action.editable_review?.rating ?? 3,
  );

  const isPending = action.status === "PENDING";
  const statusLabel =
    action.status === "PENDING"
      ? "Permission required"
      : action.status === "APPROVED"
        ? "Approved"
        : action.status === "REJECTED"
          ? "Declined"
          : action.status;

  return (
    <div
      className={`genie-permission-card status-${action.status.toLowerCase()}`}
      data-testid={`genie-permission-card-${action.action_id}`}
    >
      <div className="genie-permission-head">
        <strong>{action.title}</strong>
        <span className={`genie-perm-badge ${action.status.toLowerCase()}`}>
          {statusLabel}
        </span>
      </div>

      <div className="genie-permission-details">
        {action.details.map((detail) => (
          <div
            key={`${detail.label}-${detail.value}`}
            className={`genie-perm-row${detail.highlight ? " highlight" : ""}`}
          >
            <span>{detail.label}</span>
            <strong>{detail.value}</strong>
          </div>
        ))}
      </div>

      {action.selection_reasons && action.selection_reasons.length > 0 && (
        <div className="genie-applied-filters">
          {action.selection_reasons.map((reason) => (
            <span key={reason} className="genie-reason-pill">
              {reason}
            </span>
          ))}
        </div>
      )}

      {action.editable_review && (
        <div className="genie-review-preview" data-testid="genie-review-preview">
          <div className="genie-review-orig">
            <strong>Your note:</strong> &ldquo;{action.editable_review.original_comment}&rdquo;
          </div>
          {isPending && isEditingReview ? (
            <div className="genie-review-editor">
              <div className="genie-star-row" role="group" aria-label="Edit rating">
                {[1, 2, 3, 4, 5].map((star) => (
                  <button
                    key={star}
                    type="button"
                    className={`genie-star-btn${editedRating >= star ? " active" : ""}`}
                    onClick={() => setEditedRating(star)}
                  >
                    {star}★
                  </button>
                ))}
              </div>
              <textarea
                className="genie-review-textarea"
                rows={3}
                maxLength={600}
                value={editedComment}
                onChange={(e) => setEditedComment(e.target.value)}
                aria-label="Edit enhanced review"
              />
            </div>
          ) : (
            <div className="genie-review-enhanced">
              <strong>Enhanced review ({editedRating}★):</strong>{" "}
              <span>{editedComment || action.editable_review.enhanced_comment}</span>
            </div>
          )}
          {isPending && (
            <button
              type="button"
              className="genie-memory-reset-btn"
              onClick={() => setIsEditingReview((prev) => !prev)}
            >
              {isEditingReview ? "Done editing" : "Edit review"}
            </button>
          )}
        </div>
      )}

      {isPending && (
        <div className="genie-permission-actions">
          <button
            type="button"
            className="btn-primary genie-perm-approve"
            data-testid="genie-approve-action-btn"
            disabled={isBusy}
            onClick={() =>
              onConfirm(
                action.action_id,
                "APPROVE",
                action.editable_review
                  ? { editedComment, editedRating }
                  : undefined,
              )
            }
          >
            {isBusy ? "Processing…" : action.approve_label}
          </button>
          <button
            type="button"
            className="btn-secondary genie-perm-reject"
            data-testid="genie-reject-action-btn"
            disabled={isBusy}
            onClick={() => onConfirm(action.action_id, "REJECT")}
          >
            {action.reject_label}
          </button>
        </div>
      )}
    </div>
  );
}

export function GenieSidePanel({ variant = "docked" }: { variant?: "docked" | "page" }) {
  const {
    messages,
    isSending,
    confirmingActionId,
    isPanelOpen,
    activeFilterKeys,
    quickFilters,
    initialRecommendations,
    providerStatus,
    rememberedPreferences,
    setPanelOpen,
    toggleFilterChip,
    clearFilters,
    clearMemory,
    sendMessage,
    confirmPendingAction,
    addRecommendedDishToCart,
  } = useGenie();
  const [draft, setDraft] = useState("");

  if (variant === "docked" && !isPanelOpen) {
    return null;
  }

  const lastAssistant = [...messages].reverse().find((m) => m.role === "assistant" && m.providerUsed);
  const badgeText = providerBadgeLabel(
    lastAssistant?.providerUsed,
    lastAssistant?.fallbackTriggered,
    providerStatus?.active_mode,
  );
  const showInitialShelf = messages.length <= 1 && initialRecommendations.length > 0;

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!draft.trim()) return;
    const text = draft;
    setDraft("");
    await sendMessage(text);
  };

  return (
    <>
      {variant === "docked" && (
        <div
          className="genie-backdrop"
          onClick={() => setPanelOpen(false)}
          aria-hidden="true"
        />
      )}
      <aside
        className="genie-panel"
        aria-label="Genie AI Assistant"
        data-testid="genie-side-panel"
        style={
          variant === "page"
            ? {
                width: "100%",
                height: "min(74vh, 680px)",
                position: "relative",
                top: 0,
                right: 0,
                bottom: 0,
                border: "1px solid var(--border)",
                borderRadius: "var(--radius-lg)",
                overflow: "hidden",
              }
            : undefined
        }
      >
        <div className="genie-header">
          <div>
            <h2>
              <SparkleIcon size={17} />
              Genie
              <span className="genie-provider-pill" data-testid="genie-provider-badge">
                {badgeText}
              </span>
            </h2>
            <p>Smart ordering, reviews &amp; recommendations (approval required)</p>
          </div>
          {variant === "docked" && (
            <button
              type="button"
              className="btn-ghost"
              onClick={() => setPanelOpen(false)}
              aria-label="Close Genie panel"
              style={{ minHeight: 36, width: 36, padding: 0 }}
            >
              <CloseIcon size={18} />
            </button>
          )}
        </div>

        <div className="genie-filter-rail" aria-label="Filter recommendations">
          {quickFilters.map((qf) => {
            const active = activeFilterKeys.includes(qf.key);
            return (
              <button
                key={qf.key}
                type="button"
                className={`chip genie-filter-chip${active ? " active" : ""}`}
                onClick={() => toggleFilterChip(qf.key)}
                disabled={isSending}
              >
                {qf.label}
              </button>
            );
          })}
          {activeFilterKeys.length > 0 && (
            <button
              type="button"
              className="chip genie-filter-chip"
              onClick={clearFilters}
              disabled={isSending}
            >
              Clear
            </button>
          )}
        </div>

        {rememberedPreferences.length > 0 && (
          <div className="genie-memory-bar" data-testid="genie-memory-bar">
            <span className="genie-memory-label">Memory:</span>
            <div className="genie-memory-pills">
              {rememberedPreferences.map((pref) => (
                <span key={pref} className="genie-memory-pill">
                  {pref}
                </span>
              ))}
            </div>
            <button
              type="button"
              className="genie-memory-reset-btn"
              data-testid="genie-clear-memory-btn"
              onClick={() => void clearMemory()}
              disabled={isSending}
            >
              Reset
            </button>
          </div>
        )}

        <div className="genie-prompts" aria-label="Quick prompts">
          {QUICK_PROMPTS.map((prompt) => (
            <button
              key={prompt}
              type="button"
              className="chip"
              onClick={() => void sendMessage(prompt)}
              disabled={isSending}
              style={{ fontSize: 11.5, minHeight: 28, padding: "0 10px" }}
            >
              {prompt}
            </button>
          ))}
        </div>

        <div className="genie-messages" role="log" aria-live="polite">
          {messages.map((msg) => (
            <div key={msg.id} className={`genie-bubble ${msg.role}`}>
              <div>{msg.content}</div>

              {msg.appliedFilters && msg.appliedFilters.length > 0 && (
                <div className="genie-applied-filters">
                  {msg.appliedFilters.map((f) => (
                    <span key={f} className="genie-reason-pill">
                      {f}
                    </span>
                  ))}
                </div>
              )}

              {msg.recommendations && msg.recommendations.length > 0 && (
                <div className="genie-rec-cards">
                  {msg.recommendations.slice(0, variant === "page" ? 5 : 3).map((dish) => (
                    <DishRecommendationCard
                      key={dish.dish_id}
                      dish={dish}
                      onAdd={(d) => void addRecommendedDishToCart(d)}
                    />
                  ))}
                </div>
              )}

              {msg.restaurantsFilterHref && msg.recommendations && msg.recommendations.length > 0 && (
                <Link href={msg.restaurantsFilterHref} className="genie-view-all-link">
                  View matching kitchens →
                </Link>
              )}

              {msg.pendingAction && (
                <GeniePermissionCard
                  action={msg.pendingAction}
                  isBusy={confirmingActionId === msg.pendingAction.action_id}
                  onConfirm={(actionId, decision, edits) =>
                    void confirmPendingAction(actionId, decision, edits)
                  }
                />
              )}

              {msg.toolUsed && msg.toolUsed !== "ready" && msg.toolUsed !== "none" && (
                <span className="genie-tool-tag">tool: {msg.toolUsed}</span>
              )}

              {(() => {
                const visibleActionCards = (msg.actionCards ?? []).filter(
                  (card) =>
                    !(
                      card.type === "dish" &&
                      msg.recommendations &&
                      msg.recommendations.length > 0
                    ),
                );
                if (visibleActionCards.length === 0) return null;
                return (
                  <div className="genie-action-cards">
                    {visibleActionCards.map((card) => (
                      <Link
                        key={`${card.type}-${card.id}`}
                        href={card.href}
                        className="genie-action-card"
                      >
                        <strong>{card.title}</strong>
                        <span>{card.subtitle}</span>
                        {card.meta && (
                          <span className="num" style={{ color: "var(--brand)", fontWeight: 700 }}>
                            {card.meta}
                          </span>
                        )}
                      </Link>
                    ))}
                  </div>
                );
              })()}

              {msg.followUpSuggestions && msg.followUpSuggestions.length > 0 && (
                <div className="genie-followup-chips">
                  {msg.followUpSuggestions.map((s) => (
                    <button
                      key={s}
                      type="button"
                      className="genie-followup-btn"
                      onClick={() => void sendMessage(s)}
                      disabled={isSending}
                    >
                      + {s}
                    </button>
                  ))}
                </div>
              )}
            </div>
          ))}

          {showInitialShelf && (
            <div className="genie-initial-shelf" data-testid="genie-initial-recommendations">
              <div className="genie-shelf-label">Picked for your profile</div>
              <div className="genie-rec-cards">
                {initialRecommendations.slice(0, variant === "page" ? 4 : 2).map((dish) => (
                  <DishRecommendationCard
                    key={dish.dish_id}
                    dish={dish}
                    onAdd={(d) => void addRecommendedDishToCart(d)}
                  />
                ))}
              </div>
            </div>
          )}

          {isSending && (
            <div className="genie-bubble assistant" aria-busy="true">
              Finding the best matches for you…
            </div>
          )}
        </div>

        <form className="genie-composer" onSubmit={(e) => void handleSubmit(e)}>
          <label htmlFor={`genie-input-${variant}`} className="sr-only">
            Ask Genie
          </label>
          <input
            id={`genie-input-${variant}`}
            className="field-input"
            placeholder="Find veg under ₹200, high protein, mild…"
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            disabled={isSending}
          />
          <button
            type="submit"
            className="btn-primary"
            aria-label="Send message to Genie"
            disabled={isSending || !draft.trim()}
            style={{ padding: "0 14px" }}
          >
            <SendIcon size={17} />
          </button>
        </form>
      </aside>
    </>
  );
}
