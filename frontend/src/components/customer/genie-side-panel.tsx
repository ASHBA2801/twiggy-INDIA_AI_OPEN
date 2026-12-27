"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import Link from "next/link";
import { useGenie } from "@/providers/genie-provider";
import { useCart } from "@/providers/cart-provider";
import { useGenieVoice } from "@/hooks/use-genie-voice";
import type { GenieDishRecommendation, GeniePendingAction } from "@/types/customer";
import {
  BikeIcon,
  BoltIcon,
  CheckIcon,
  CloseIcon,
  FlameIcon,
  MaximizeIcon,
  RotateCcwIcon,
  SendIcon,
  ShieldCheckIcon,
  SparkleIcon,
  SupportIcon,
  WalletIcon,
} from "@/components/customer/icons";

const INTENT_CARDS = [
  {
    id: "smart-order",
    title: "Smart order",
    subtitle: "Spicy, ~₹300, fastest kitchen",
    prompt: "Order spicy food ~₹300 fast",
    icon: FlameIcon,
  },
  {
    id: "high-protein",
    title: "High protein",
    subtitle: "Lean, macro-balanced picks",
    prompt: "High protein mild dishes",
    icon: BoltIcon,
  },
  {
    id: "budget-veg",
    title: "Veg under ₹200",
    subtitle: "Top-rated everyday meals",
    prompt: "Veg food under ₹200",
    icon: WalletIcon,
  },
  {
    id: "track-order",
    title: "Track delivery",
    subtitle: "Status, ETA & rider info",
    prompt: "Track my order",
    icon: BikeIcon,
  },
  {
    id: "support-status",
    title: "Support requests",
    subtitle: "Track tickets & complaints",
    prompt: "Track my support tickets",
    icon: SupportIcon,
  },
] as const;

const QUICK_PROMPTS = [
  "Order spicy food ~₹300 fast",
  "Recommend food for me",
  "Veg food under ₹200",
  "High protein mild dishes",
  "Track my order",
  "Track my support tickets",
];

function providerBadgeLabel(
  providerUsed?: string,
  fallbackTriggered?: boolean,
  activeMode?: string,
): string {
  if (providerUsed === "gemini") return "Gemini Flash-Lite";
  if (providerUsed === "openrouter") {
    return fallbackTriggered ? "OpenRouter Backup" : "OpenRouter";
  }
  if (providerUsed === "local_fallback") return "Smart Engine";
  if (activeMode === "gemini_with_openrouter_failsafe") return "Gemini + Backup";
  if (activeMode === "gemini_only") return "Gemini Flash-Lite";
  if (activeMode === "openrouter_only") return "OpenRouter Backup";
  return "Smart Engine";
}

function DishRecommendationCard({
  dish,
  cartQty,
  onAdd,
}: {
  dish: GenieDishRecommendation;
  cartQty: number;
  onAdd: (d: GenieDishRecommendation) => void;
}) {
  return (
    <article
      className="genie-dish-card"
      data-testid={`genie-rec-card-${dish.dish_id}`}
    >
      <div className="genie-dish-head">
        {dish.image_url && (
          <img
            src={dish.image_url}
            alt=""
            loading="lazy"
            className="genie-dish-thumb"
          />
        )}
        <div className="genie-dish-head-body">
          <div className="genie-dish-top">
            <div className="genie-dish-title-row">
              <span
                className={`diet-mark ${dish.is_veg ? "veg" : "non-veg"}`}
                aria-label={dish.is_veg ? "Vegetarian" : "Non-vegetarian"}
              />
              <Link href={dish.href} className="genie-dish-title">
                {dish.dish_name}
              </Link>
            </div>
            <span className="num genie-dish-price">₹{dish.price}</span>
          </div>

          <div className="genie-dish-sub">
            <span className="genie-dish-restaurant">{dish.restaurant_name}</span>
            <span className="num genie-dish-rating">
              {dish.rating.toFixed(1)}★ · {dish.delivery_time_mins}m
            </span>
          </div>
        </div>
      </div>

      <div className="genie-dish-macros num">
        <span>{dish.calories} kcal</span>
        <span>{dish.protein_g}g protein</span>
        <span>{dish.spice_level}</span>
      </div>

      {(dish.has_allergen_warning && dish.matched_allergens.length > 0) && (
        <div className="genie-dish-allergen">
          Allergen warning: {dish.matched_allergens.join(", ")}
        </div>
      )}
      {dish.ingredient_data_complete === false && (
        <div className="genie-dish-allergen">
          Incomplete ingredient data — cannot guarantee allergy-safe.
        </div>
      )}

      <div className="genie-dish-footer">
        <div className="genie-dish-reasons">
          {(dish.why_it_fits && dish.why_it_fits.length > 0 ? dish.why_it_fits : dish.match_reasons)
            .slice(0, 2)
            .map((reason) => (
              <span key={reason} className="genie-match-pill">
                {reason}
              </span>
            ))}
        </div>
        <button
          type="button"
          className={`genie-add-cta${cartQty > 0 ? " in-cart" : ""}`}
          data-testid={`genie-add-dish-${dish.dish_id}`}
          onClick={() => onAdd(dish)}
        >
          {cartQty > 0 ? `+ Add (${cartQty})` : "+ Add"}
        </button>
      </div>
    </article>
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
      ? "Approval required"
      : action.status === "APPROVED"
        ? "Approved"
        : action.status === "REJECTED"
          ? "Declined"
          : action.status;

  return (
    <div
      className={`genie-receipt-card status-${action.status.toLowerCase()}`}
      data-testid={`genie-permission-card-${action.action_id}`}
    >
      <div className="genie-receipt-head">
        <div className="genie-receipt-title-wrap">
          <ShieldCheckIcon size={16} />
          <strong>{action.title}</strong>
        </div>
        <span className={`genie-receipt-badge ${action.status.toLowerCase()}`}>
          {action.status === "APPROVED" && <CheckIcon size={11} />}
          {statusLabel}
        </span>
      </div>

      <div className="genie-receipt-rows">
        {action.details.map((detail) => (
          <div
            key={`${detail.label}-${detail.value}`}
            className={`genie-receipt-row${detail.highlight ? " highlight" : ""}`}
          >
            <span>{detail.label}</span>
            <strong className="num">{detail.value}</strong>
          </div>
        ))}
      </div>

      {action.selection_reasons && action.selection_reasons.length > 0 && (
        <div className="genie-applied-strip">
          {action.selection_reasons.map((reason) => (
            <span key={reason} className="genie-match-pill">
              {reason}
            </span>
          ))}
        </div>
      )}

      {action.editable_review && (
        <div className="genie-review-box" data-testid="genie-review-preview">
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
              <strong>Enhanced ({editedRating}★):</strong>{" "}
              <span>{editedComment || action.editable_review.enhanced_comment}</span>
            </div>
          )}
          {isPending && (
            <button
              type="button"
              className="genie-inline-link-btn"
              onClick={() => setIsEditingReview((prev) => !prev)}
            >
              {isEditingReview ? "Done editing" : "Edit review"}
            </button>
          )}
        </div>
      )}

      {isPending && (
        <div className="genie-receipt-actions">
          <button
            type="button"
            className="btn-primary genie-receipt-approve"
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
            className="btn-secondary genie-receipt-reject"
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
  const { cart } = useCart();
  const [draft, setDraft] = useState("");
  const [showPromptTray, setShowPromptTray] = useState(false);
  const voice = useGenieVoice((text) => setDraft((previous) => [previous, text].filter(Boolean).join(" ")), variant === "page" || isPanelOpen);
  const feedEndRef = useRef<HTMLDivElement | null>(null);

  const isConversationActive = messages.length > 1;

  useEffect(() => {
    if (isConversationActive || isSending) {
      feedEndRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
    }
  }, [messages.length, isSending, isConversationActive]);

  useEffect(() => {
    if (variant !== "docked" || !isPanelOpen || typeof window === "undefined") return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") setPanelOpen(false);
    };
    window.addEventListener("keydown", onKeyDown);
    const isMobile = window.matchMedia("(max-width: 680px)").matches;
    const prevOverflow = document.body.style.overflow;
    if (isMobile) {
      document.body.style.overflow = "hidden";
    }
    return () => {
      window.removeEventListener("keydown", onKeyDown);
      if (isMobile) {
        document.body.style.overflow = prevOverflow;
      }
    };
  }, [variant, isPanelOpen, setPanelOpen]);

  if (variant === "docked" && !isPanelOpen) {
    return null;
  }

  const lastAssistant = [...messages]
    .reverse()
    .find((m) => m.role === "assistant" && m.providerUsed);
  const badgeText = providerBadgeLabel(
    lastAssistant?.providerUsed,
    lastAssistant?.fallbackTriggered,
    providerStatus?.active_mode,
  );

  const cartQtyMap = new Map<string, number>();
  for (const item of cart?.items ?? []) {
    cartQtyMap.set(item.menu_item_id, item.quantity);
  }

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!draft.trim()) return;
    const text = draft;
    setDraft("");
    setShowPromptTray(false);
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
        className={`genie-shell${variant === "page" ? " genie-shell-page" : ""}`}
        aria-label="Genie AI Assistant"
        data-testid="genie-side-panel"
      >
        {/* 1. Culinary Concierge Header */}
        <header className="genie-head">
          <div className="genie-head-identity">
            <div className="genie-avatar-badge" aria-hidden="true">
              <SparkleIcon size={17} />
            </div>
            <div className="genie-head-copy">
              <div className="genie-head-title-row">
                <h2>Genie</h2>
                <span className="genie-model-pill" data-testid="genie-provider-badge">
                  {badgeText}
                </span>
              </div>
              <p>Concierge for dishes, orders &amp; support</p>
            </div>
          </div>

          <div className="genie-head-actions">
            {isConversationActive && (
              <button
                type="button"
                className="genie-head-icon-btn"
                onClick={() => void clearMemory()}
                disabled={isSending}
                title="Reset conversation & memory"
                aria-label="Reset Genie conversation"
              >
                <RotateCcwIcon size={15} />
              </button>
            )}
            {variant === "docked" && (
              <Link
                href="/genie"
                className="genie-head-icon-btn"
                title="Open full Genie Studio"
                aria-label="Open full Genie Studio"
              >
                <MaximizeIcon size={15} />
              </Link>
            )}
            {variant === "docked" && (
              <button
                type="button"
                className="genie-head-icon-btn"
                onClick={() => setPanelOpen(false)}
                aria-label="Close Genie panel"
              >
                <CloseIcon size={17} />
              </button>
            )}
          </div>
        </header>

        {/* 2. Unified Slim Filter & Memory Strip */}
        <div className="genie-context-strip">
          <div className="genie-chip-rail" aria-label="Filter recommendations">
            {quickFilters.map((qf) => {
              const active = activeFilterKeys.includes(qf.key);
              return (
                <button
                  key={qf.key}
                  type="button"
                  className={`genie-filter-pill${active ? " active" : ""}`}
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
                className="genie-filter-pill clear"
                onClick={clearFilters}
                disabled={isSending}
              >
                Clear
              </button>
            )}
          </div>

          {rememberedPreferences.length > 0 && (
            <div className="genie-memory-strip" data-testid="genie-memory-bar">
              <span className="genie-memory-tag">Memory</span>
              <div className="genie-memory-scroll">
                {rememberedPreferences.map((pref) => (
                  <span key={pref} className="genie-memory-chip">
                    {pref}
                  </span>
                ))}
              </div>
              <button
                type="button"
                className="genie-memory-clear"
                data-testid="genie-clear-memory-btn"
                onClick={() => void clearMemory()}
                disabled={isSending}
              >
                Reset
              </button>
            </div>
          )}
        </div>

        {/* 3. Scrollable Concierge Feed */}
        <div className="genie-feed" role="log" aria-live="polite">
          {!isConversationActive ? (
            <div className="genie-welcome-stage">
              <div className="genie-welcome-card">
                <p className="genie-welcome-lead">
                  Tell me what you feel like eating, a budget, or a nutrition goal. Every order or
                  account change waits for your explicit approval.
                </p>
              </div>

              <div className="genie-intent-grid" aria-label="Quick concierge actions">
                {INTENT_CARDS.map((intent) => {
                  const Icon = intent.icon;
                  return (
                    <button
                      key={intent.id}
                      type="button"
                      className="genie-intent-btn"
                      onClick={() => void sendMessage(intent.prompt)}
                      disabled={isSending}
                    >
                      <span className="genie-intent-icon" aria-hidden="true">
                        <Icon size={15} />
                      </span>
                      <span className="genie-intent-text">
                        <strong>{intent.title}</strong>
                        <span>{intent.subtitle}</span>
                      </span>
                    </button>
                  );
                })}
              </div>

              {initialRecommendations.length > 0 && (
                <div
                  className="genie-shelf"
                  data-testid="genie-initial-recommendations"
                >
                  <div className="genie-shelf-head">
                    <span>Picked for your taste</span>
                    <Link href="/restaurants" className="genie-inline-link-btn">
                      Browse all
                    </Link>
                  </div>
                  <div className="genie-dish-stack">
                    {initialRecommendations
                      .slice(0, variant === "page" ? 4 : 2)
                      .map((dish) => (
                        <DishRecommendationCard
                          key={dish.dish_id}
                          dish={dish}
                          cartQty={cartQtyMap.get(dish.dish_id) ?? 0}
                          onAdd={(d) => void addRecommendedDishToCart(d)}
                        />
                      ))}
                  </div>
                </div>
              )}
            </div>
          ) : (
            <div className="genie-thread">
              {messages.slice(1).map((msg) => {
                const visibleActionCards = (msg.actionCards ?? []).filter(
                  (card) =>
                    !(
                      card.type === "dish" &&
                      msg.recommendations &&
                      msg.recommendations.length > 0
                    ),
                );
                return (
                  <div key={msg.id} className={`genie-turn ${msg.role}`}>
                    {msg.role === "assistant" && (
                      <div className="genie-turn-avatar" aria-hidden="true">
                        <SparkleIcon size={13} />
                      </div>
                    )}
                    <div className={`genie-msg-bubble ${msg.role}`}>
                      <div className="genie-msg-text">{msg.content}</div>
                      {msg.role === "assistant" && <button type="button" onClick={() => voice.speak(msg.content)} aria-label="Read response aloud" title="Read aloud">🔊</button>}

                      {msg.appliedFilters && msg.appliedFilters.length > 0 && (
                        <div className="genie-applied-strip">
                          {msg.appliedFilters.map((f) => (
                            <span key={f} className="genie-match-pill">
                              {f}
                            </span>
                          ))}
                        </div>
                      )}

                      {msg.recommendations && msg.recommendations.length > 0 && (
                        <div className="genie-dish-stack" style={{ marginTop: 10 }}>
                          {msg.recommendations
                            .slice(0, variant === "page" ? 5 : 3)
                            .map((dish) => (
                              <DishRecommendationCard
                                key={dish.dish_id}
                                dish={dish}
                                cartQty={cartQtyMap.get(dish.dish_id) ?? 0}
                                onAdd={(d) => void addRecommendedDishToCart(d)}
                              />
                            ))}
                        </div>
                      )}

                      {msg.restaurantsFilterHref &&
                        msg.recommendations &&
                        msg.recommendations.length > 0 && (
                          <Link
                            href={msg.restaurantsFilterHref}
                            className="genie-view-link"
                          >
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

                      {visibleActionCards.length > 0 && (
                        <div className="genie-link-cards">
                          {visibleActionCards.map((card) => (
                            <Link
                              key={`${card.type}-${card.id}`}
                              href={card.href}
                              className="genie-link-card"
                            >
                              <div className="genie-link-card-copy">
                                <strong>{card.title}</strong>
                                <span>{card.subtitle}</span>
                              </div>
                              {card.meta && (
                                <span className="num genie-link-card-meta">
                                  {card.meta}
                                </span>
                              )}
                            </Link>
                          ))}
                        </div>
                      )}

                      {msg.toolUsed &&
                        msg.toolUsed !== "ready" &&
                        msg.toolUsed !== "none" && (
                          <span className="genie-tool-tag">tool: {msg.toolUsed}</span>
                        )}

                      {msg.followUpSuggestions && msg.followUpSuggestions.length > 0 && (
                        <div className="genie-followups">
                          {msg.followUpSuggestions.map((s) => (
                            <button
                              key={s}
                              type="button"
                              className="genie-followup-pill"
                              onClick={() => void sendMessage(s)}
                              disabled={isSending}
                            >
                              {s}
                            </button>
                          ))}
                        </div>
                      )}
                    </div>
                  </div>
                );
              })}

              {isSending && (
                <div className="genie-turn assistant" aria-busy="true">
                  <div className="genie-turn-avatar" aria-hidden="true">
                    <SparkleIcon size={13} />
                  </div>
                  <div className="genie-msg-bubble assistant genie-thinking-bubble">
                    <span className="genie-dot-pulse" aria-hidden="true">
                      <span />
                      <span />
                      <span />
                    </span>
                    <span className="muted-copy" style={{ fontSize: 12.5 }}>
                      Thinking…
                    </span>
                  </div>
                </div>
              )}
            </div>
          )}
          <div ref={feedEndRef} />
        </div>

        {/* 4. Toggleable Quick Prompts Tray (Active Thread Only) */}
        {isConversationActive && showPromptTray && (
          <div className="genie-prompt-tray" aria-label="Quick prompts">
            {QUICK_PROMPTS.map((prompt) => (
              <button
                key={prompt}
                type="button"
                className="genie-followup-pill"
                onClick={() => {
                  setShowPromptTray(false);
                  void sendMessage(prompt);
                }}
                disabled={isSending}
              >
                {prompt}
              </button>
            ))}
          </div>
        )}

        {/* 5. Capsule Composer (strictly ONE <input> inside genie-side-panel) */}
        {voice.error && <p role="status">{voice.error}</p>}
        <button type="button" aria-pressed={voice.cloud} onClick={() => voice.setCloud(!voice.cloud)} disabled={voice.listening}>Cloud voice: {voice.cloud ? "on" : "off"}. Cloud voice sends audio and text to Gemini. Browser playback may send text to Gemini if it fails.</button>
        {cart && cart.items.length > 0 && (
          <details style={{ maxHeight: "20vh", overflow: "auto", padding: "8px 16px" }}>
            <summary>Cart · {cart.items.reduce((sum, item) => sum + item.quantity, 0)} items</summary>
            {cart.items.map(item => (
              <div key={item.menu_item_id}>{item.quantity} × {item.name} · ₹{item.line_total}</div>
            ))}
          </details>
        )}
        <form className="genie-composer-bar" onSubmit={(e) => void handleSubmit(e)}>
          {isConversationActive && (
            <button
              type="button"
              className={`genie-tray-toggle${showPromptTray ? " active" : ""}`}
              onClick={() => setShowPromptTray((prev) => !prev)}
              aria-label="Toggle quick prompts"
              title="Quick prompts"
            >
              <SparkleIcon size={15} />
            </button>
          )}
          <button type="button" style={{ minWidth: 44, minHeight: 44, display: 'grid', placeItems: 'center' }} onClick={voice.toggleListening} aria-label={voice.listening ? "Stop recording" : "Speak message"} title={voice.listening ? "Stop recording" : "Speak message"}><svg aria-hidden='true' width='22' height='22' viewBox='0 0 24 24' fill='none' stroke='currentColor' strokeWidth='2' strokeLinecap='round'>
            {voice.listening ? <rect x='5' y='5' width='14' height='14' rx='3' fill='currentColor' /> : <>
              <rect x='9' y='2' width='6' height='13' rx='3' />
              <path d='M5 11a7 7 0 0 0 14 0M12 18v4' />
            </>}
          </svg></button>
          <label htmlFor={`genie-input-${variant}`} className="sr-only">
            Ask Genie
          </label>
          <input
            id={`genie-input-${variant}`}
            className="genie-composer-input"
            placeholder="Ask for veg under ₹200, high protein, or order status…"
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            disabled={isSending}
          />
          <button
            type="submit"
            className="genie-send-btn"
            aria-label="Send message to Genie"
            disabled={isSending || !draft.trim()}
          >
            <SendIcon size={16} />
          </button>
        </form>
      </aside>
    </>
  );
}
