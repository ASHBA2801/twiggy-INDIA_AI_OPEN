"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/hooks/use-auth";
import { useCart } from "@/providers/cart-provider";
import type {
  GenieActionCard,
  GenieChatMessage,
  GenieDishRecommendation,
  GenieFilterOverrides,
  GeniePendingAction,
  GenieProfileSummary,
  GenieProviderStatus,
  GenieQuickFilter,
  GenieRecommendationsOverview,
} from "@/types/customer";

interface GenieResponseDto {
  reply: string;
  tool_used: string;
  action_cards: GenieActionCard[];
  cart_updated: boolean;
  recommendations?: GenieDishRecommendation[];
  applied_filters?: string[];
  follow_up_suggestions?: string[];
  restaurants_filter_href?: string;
  provider_used?: string;
  model_used?: string;
  fallback_triggered?: boolean;
  remembered_preferences?: string[];
  requires_confirmation?: boolean;
  pending_action?: GeniePendingAction | null;
  resolved_action_id?: string | null;
  resolved_action_status?: "APPROVED" | "REJECTED" | null;
  order_placed?: boolean;
  review_submitted?: boolean;
}

const DEFAULT_QUICK_FILTERS: GenieQuickFilter[] = [
  { key: "veg_only", label: "Pure Veg" },
  { key: "high_protein", label: "High Protein" },
  { key: "under_250", label: "Under ₹250" },
  { key: "low_cal", label: "Under 500 kcal" },
  { key: "mild", label: "Mild Spice" },
  { key: "fast", label: "Under 25m" },
];

export interface GenieContextValue {
  messages: GenieChatMessage[];
  isSending: boolean;
  confirmingActionId: string | null;
  isPanelOpen: boolean;
  activeFilterKeys: string[];
  activeFilters: GenieFilterOverrides;
  quickFilters: GenieQuickFilter[];
  initialRecommendations: GenieDishRecommendation[];
  profileSummary: GenieProfileSummary | null;
  providerStatus: GenieProviderStatus | null;
  rememberedPreferences: string[];
  setPanelOpen: (open: boolean) => void;
  togglePanel: () => void;
  toggleFilterChip: (key: string) => void;
  clearFilters: () => void;
  clearMemory: () => Promise<void>;
  sendMessage: (text: string, overrideFilters?: GenieFilterOverrides) => Promise<void>;
  confirmPendingAction: (
    actionId: string,
    decision: "APPROVE" | "REJECT",
    edits?: { editedComment?: string; editedRating?: number },
  ) => Promise<void>;
  addRecommendedDishToCart: (dish: GenieDishRecommendation) => Promise<void>;
}

const WELCOME_MESSAGE: GenieChatMessage = {
  id: "genie-welcome",
  role: "assistant",
  content:
    "Hi, I’m Genie. Tell me what you’re craving, your budget, protein or spice goals, or tap a quick filter below — I’ll recommend the best in-stock dishes near you.",
  toolUsed: "ready",
};

function buildFiltersFromKeys(keys: string[]): GenieFilterOverrides {
  const out: GenieFilterOverrides = {};
  for (const key of keys) {
    if (key === "veg_only") out.veg_only = true;
    else if (key === "high_protein") out.min_protein_g = 16;
    else if (key === "under_250") out.max_price = 250;
    else if (key === "low_cal") out.max_calories = 500;
    else if (key === "mild") out.spice_level = "Mild";
    else if (key === "fast") out.max_delivery_time_mins = 25;
  }
  return out;
}

const GenieContext = createContext<GenieContextValue>({
  messages: [WELCOME_MESSAGE],
  isSending: false,
  confirmingActionId: null,
  isPanelOpen: true,
  activeFilterKeys: [],
  activeFilters: {},
  quickFilters: DEFAULT_QUICK_FILTERS,
  initialRecommendations: [],
  profileSummary: null,
  providerStatus: null,
  rememberedPreferences: [],
  setPanelOpen: () => {},
  togglePanel: () => {},
  toggleFilterChip: () => {},
  clearFilters: () => {},
  clearMemory: async () => {},
  sendMessage: async () => {},
  confirmPendingAction: async () => {},
  addRecommendedDishToCart: async () => {},
});

export function GenieProvider({ children }: { children: ReactNode }) {
  const { token } = useAuth();
  const { cart, setItemQuantity, refreshCart, showToast } = useCart();
  const [messages, setMessages] = useState<GenieChatMessage[]>([WELCOME_MESSAGE]);
  const messagesRef = useRef<GenieChatMessage[]>([WELCOME_MESSAGE]);
  const [isSending, setIsSending] = useState(false);
  const [confirmingActionId, setConfirmingActionId] = useState<string | null>(null);
  const [isPanelOpen, setPanelOpen] = useState(false);
  const [activeFilterKeys, setActiveFilterKeys] = useState<string[]>([]);
  const [quickFilters, setQuickFilters] = useState<GenieQuickFilter[]>(DEFAULT_QUICK_FILTERS);
  const [initialRecommendations, setInitialRecommendations] = useState<GenieDishRecommendation[]>([]);
  const [profileSummary, setProfileSummary] = useState<GenieProfileSummary | null>(null);
  const [providerStatus, setProviderStatus] = useState<GenieProviderStatus | null>(null);
  const [rememberedPreferences, setRememberedPreferences] = useState<string[]>([]);

  useEffect(() => {
    messagesRef.current = messages;
  }, [messages]);

  const activeFilters = useMemo(
    () => buildFiltersFromKeys(activeFilterKeys),
    [activeFilterKeys],
  );

  const loadRecommendations = useCallback(async (authToken: string) => {
    const res = await apiFetch<GenieRecommendationsOverview>("/api/customer/genie/recommendations", {
      token: authToken,
    });
    setInitialRecommendations(res.recommendations ?? []);
    setProfileSummary(res.profile_summary ?? null);
    setProviderStatus(res.provider_status ?? null);
    setRememberedPreferences(res.remembered_preferences ?? []);
    if (res.quick_filters && res.quick_filters.length > 0) {
      setQuickFilters(res.quick_filters);
    }
    return res;
  }, []);

  // Load personalized initial recommendations, saved context memory & chat turns when signed in.
  useEffect(() => {
    if (!token) {
      setInitialRecommendations([]);
      setProfileSummary(null);
      setProviderStatus(null);
      setRememberedPreferences([]);
      setMessages([WELCOME_MESSAGE]);
      messagesRef.current = [WELCOME_MESSAGE];
      return;
    }
    let cancelled = false;
    void loadRecommendations(token)
      .then((res) => {
        if (cancelled) return;
        if (
          (res.saved_history && res.saved_history.length > 0 || res.pending_action) &&
          messagesRef.current.length <= 1
        ) {
          const hydrated: GenieChatMessage[] = (res.saved_history ?? []).map((turn, idx) => ({
            id: `saved-${idx}-${turn.role}`,
            role: turn.role,
            content: turn.content,
          }));
          if (res.pending_action && res.pending_action.status === "PENDING") {
            const lastAssistantIdx = [...hydrated].reverse().findIndex((m) => m.role === "assistant");
            if (lastAssistantIdx >= 0) {
              const targetIdx = hydrated.length - 1 - lastAssistantIdx;
              hydrated[targetIdx] = {
                ...hydrated[targetIdx],
                requiresConfirmation: true,
                pendingAction: res.pending_action,
              };
            } else {
              hydrated.push({
                id: `pending-${res.pending_action.action_id}`,
                role: "assistant",
                content: res.pending_action.summary,
                toolUsed: res.pending_action.tool_name,
                requiresConfirmation: true,
                pendingAction: res.pending_action,
              });
            }
          }
          const next = [WELCOME_MESSAGE, ...hydrated];
          messagesRef.current = next;
          setMessages(next);
        }
      })
      .catch(() => {
        // Non-fatal: chat remains fully functional even if overview fails.
      });
    return () => {
      cancelled = true;
    };
  }, [token, loadRecommendations]);

  const togglePanel = useCallback(() => setPanelOpen((prev) => !prev), []);

  const sendMessage = useCallback(
    async (raw: string, overrideFilters?: GenieFilterOverrides) => {
      const text = raw.trim();
      if (!text || !token || isSending) return;

      const historyPayload = messagesRef.current
        .filter((m) => m.id !== "genie-welcome")
        .slice(-20)
        .map((m) => ({
          role: m.role,
          content: m.content.slice(0, 600),
        }));

      const filtersToSend = overrideFilters ?? activeFilters;
      const hasFilters = Object.keys(filtersToSend).length > 0;

      const userMsg: GenieChatMessage = {
        id: `u-${Date.now()}`,
        role: "user",
        content: text,
      };
      setMessages((prev) => {
        const next = [...prev, userMsg];
        messagesRef.current = next;
        return next;
      });
      setIsSending(true);
      try {
        const res = await apiFetch<GenieResponseDto>("/api/customer/genie/chat/stream", {
          onDelta: (delta) => setMessages((prev) => {
            const last = prev[prev.length - 1];
            if (last?.id === "streaming") {
              return [...prev.slice(0, -1), { ...last, content: last.content + delta }];
            }
            return [...prev, { id: "streaming", role: "assistant", content: delta, toolUsed: "none" }];
          }),
          method: "POST",
          token,
          body: JSON.stringify({
            message: text,
            history: historyPayload,
            filters: hasFilters ? filtersToSend : undefined,
          }),
        });
        if (Array.isArray(res.remembered_preferences)) {
          setRememberedPreferences(res.remembered_preferences);
        }
        const assistantMsg: GenieChatMessage = {
          id: `a-${Date.now()}`,
          role: "assistant",
          content: res.reply,
          toolUsed: res.tool_used,
          actionCards: res.action_cards,
          recommendations: res.recommendations ?? [],
          appliedFilters: res.applied_filters ?? [],
          followUpSuggestions: res.follow_up_suggestions ?? [],
          restaurantsFilterHref: res.restaurants_filter_href ?? "",
          providerUsed: res.provider_used,
          modelUsed: res.model_used,
          fallbackTriggered: res.fallback_triggered,
          rememberedPreferences: res.remembered_preferences ?? [],
          requiresConfirmation: res.requires_confirmation ?? false,
          pendingAction: res.pending_action ?? null,
          orderPlaced: res.order_placed ?? false,
          reviewSubmitted: res.review_submitted ?? false,
        };
        setMessages((prev) => {
          prev = prev.filter((message) => message.id !== "streaming");
          const updatedPrev: GenieChatMessage[] =
            res.resolved_action_id && res.resolved_action_status
              ? prev.map((m) =>
                  m.pendingAction && m.pendingAction.action_id === res.resolved_action_id
                    ? {
                        ...m,
                        pendingAction: {
                          ...m.pendingAction,
                          status: res.resolved_action_status!,
                        },
                      }
                    : m,
                )
              : prev;
          const next = [...updatedPrev, assistantMsg];
          messagesRef.current = next;
          return next;
        });
        if (res.cart_updated) {
          await refreshCart();
        }
        if (res.order_placed) {
          showToast("Order placed with your approval");
        } else if (res.review_submitted) {
          showToast("Enhanced food review posted");
        }
      } catch (err) {
        setMessages((prev) => {
          const next: GenieChatMessage[] = [
            ...prev.filter((message) => message.id !== "streaming"),
            {
              id: `e-${Date.now()}`,
              role: "assistant",
              content:
                err instanceof Error
                  ? err.message
                  : "Genie could not complete that request right now. Please try again.",
            },
          ];
          messagesRef.current = next;
          return next;
        });
      } finally {
        setIsSending(false);
      }
    },
    [token, isSending, activeFilters, refreshCart, showToast],
  );

  const confirmPendingAction = useCallback(
    async (
      actionId: string,
      decision: "APPROVE" | "REJECT",
      edits?: { editedComment?: string; editedRating?: number },
    ) => {
      if (!token || confirmingActionId) return;
      setConfirmingActionId(actionId);
      try {
        const res = await apiFetch<GenieResponseDto>(
          `/api/customer/genie/actions/${actionId}/confirm`,
          {
            method: "POST",
            token,
            body: JSON.stringify({
              decision,
              edited_comment: edits?.editedComment,
              edited_rating: edits?.editedRating,
            }),
          },
        );
        const resolvedStatus = res.resolved_action_status ?? (decision === "APPROVE" ? "APPROVED" : "REJECTED");
        const assistantMsg: GenieChatMessage = {
          id: `ac-${Date.now()}`,
          role: "assistant",
          content: res.reply,
          toolUsed: res.tool_used,
          actionCards: res.action_cards,
          followUpSuggestions: res.follow_up_suggestions ?? [],
          orderPlaced: res.order_placed ?? false,
          reviewSubmitted: res.review_submitted ?? false,
        };
        setMessages((prev) => {
          const updatedPrev: GenieChatMessage[] = prev.map((m) =>
            m.pendingAction && m.pendingAction.action_id === actionId
              ? {
                  ...m,
                  pendingAction: {
                    ...m.pendingAction,
                    status: resolvedStatus,
                  },
                }
              : m,
          );
          const next = [...updatedPrev, assistantMsg];
          messagesRef.current = next;
          return next;
        });
        if (res.cart_updated) {
          await refreshCart();
        }
        if (res.order_placed) {
          showToast("Order placed with your approval");
        } else if (res.review_submitted) {
          showToast("Enhanced food review posted");
        } else if (decision === "REJECT") {
          showToast("Pending action declined");
        }
      } catch (err) {
        showToast(
          err instanceof Error
            ? err.message
            : "Could not complete that confirmation right now.",
        );
      } finally {
        setConfirmingActionId(null);
      }
    },
    [token, confirmingActionId, refreshCart, showToast],
  );

  const clearMemory = useCallback(async () => {
    if (!token) return;
    try {
      await apiFetch<{ cleared: boolean; remembered_preferences: string[] }>(
        "/api/customer/genie/memory",
        { method: "DELETE", token },
      );
      setRememberedPreferences([]);
      setActiveFilterKeys([]);
      messagesRef.current = [WELCOME_MESSAGE];
      setMessages([WELCOME_MESSAGE]);
      await loadRecommendations(token);
      showToast("Genie memory cleared");
    } catch {
      showToast("Could not clear Genie memory right now");
    }
  }, [token, loadRecommendations, showToast]);

  const toggleFilterChip = useCallback(
    (key: string) => {
      setActiveFilterKeys((prev) => {
        const exists = prev.includes(key);
        const next = exists ? prev.filter((k) => k !== key) : [...prev, key];
        const nextFilters = buildFiltersFromKeys(next);
        if (next.length > 0) {
          const labels = next
            .map((k) => quickFilters.find((q) => q.key === k)?.label ?? k)
            .join(", ");
          void sendMessage(`Recommend food with filters: ${labels}`, nextFilters);
        }
        return next;
      });
    },
    [quickFilters, sendMessage],
  );

  const clearFilters = useCallback(() => {
    setActiveFilterKeys([]);
  }, []);

  const addRecommendedDishToCart = useCallback(
    async (dish: GenieDishRecommendation) => {
      const existing = cart?.items.find((i) => i.menu_item_id === dish.dish_id);
      const nextQty = (existing?.quantity ?? 0) + 1;
      await setItemQuantity(dish.dish_id, nextQty);
      if (dish.has_allergen_warning && dish.matched_allergens.length > 0) {
        showToast(
          `Added ${dish.dish_name} — allergen warning: ${dish.matched_allergens.join(", ")}`,
        );
      } else {
        showToast(`Added ${dish.dish_name} to cart`);
      }
    },
    [cart, setItemQuantity, showToast],
  );

  const value = useMemo(
    () => ({
      messages,
      isSending,
      confirmingActionId,
      isPanelOpen,
      activeFilterKeys,
      activeFilters,
      quickFilters,
      initialRecommendations,
      profileSummary,
      providerStatus,
      rememberedPreferences,
      setPanelOpen,
      togglePanel,
      toggleFilterChip,
      clearFilters,
      clearMemory,
      sendMessage,
      confirmPendingAction,
      addRecommendedDishToCart,
    }),
    [
      messages,
      isSending,
      confirmingActionId,
      isPanelOpen,
      activeFilterKeys,
      activeFilters,
      quickFilters,
      initialRecommendations,
      profileSummary,
      providerStatus,
      rememberedPreferences,
      togglePanel,
      toggleFilterChip,
      clearFilters,
      clearMemory,
      sendMessage,
      confirmPendingAction,
      addRecommendedDishToCart,
    ],
  );

  return <GenieContext.Provider value={value}>{children}</GenieContext.Provider>;
}

export function useGenie() {
  return useContext(GenieContext);
}
