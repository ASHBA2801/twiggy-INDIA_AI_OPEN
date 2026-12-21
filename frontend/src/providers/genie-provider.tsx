"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/hooks/use-auth";
import { useCart } from "@/providers/cart-provider";
import type { GenieActionCard, GenieChatMessage } from "@/types/customer";

interface GenieResponseDto {
  reply: string;
  tool_used: string;
  action_cards: GenieActionCard[];
  cart_updated: boolean;
}

export interface GenieContextValue {
  messages: GenieChatMessage[];
  isSending: boolean;
  isPanelOpen: boolean;
  setPanelOpen: (open: boolean) => void;
  togglePanel: () => void;
  sendMessage: (text: string) => Promise<void>;
}

const WELCOME_MESSAGE: GenieChatMessage = {
  id: "genie-welcome",
  role: "assistant",
  content:
    "Hi, I’m Genie. Ask me to find nearby dishes, check exact ingredients or allergens, add items to your cart, or track your active delivery.",
  toolUsed: "ready",
};

const GenieContext = createContext<GenieContextValue>({
  messages: [WELCOME_MESSAGE],
  isSending: false,
  isPanelOpen: true,
  setPanelOpen: () => {},
  togglePanel: () => {},
  sendMessage: async () => {},
});

export function GenieProvider({ children }: { children: ReactNode }) {
  const { token } = useAuth();
  const { refreshCart } = useCart();
  const [messages, setMessages] = useState<GenieChatMessage[]>([WELCOME_MESSAGE]);
  const [isSending, setIsSending] = useState(false);
  const [isPanelOpen, setPanelOpen] = useState(false);

  // Keep Genie docked open on desktop/laptop, closed by default on mobile drawer viewports.
  useEffect(() => {
    if (typeof window !== "undefined" && window.matchMedia("(min-width: 1024px)").matches) {
      setPanelOpen(true);
    }
  }, []);

  const togglePanel = useCallback(() => setPanelOpen((prev) => !prev), []);

  const sendMessage = useCallback(
    async (raw: string) => {
      const text = raw.trim();
      if (!text || !token || isSending) return;
      const userMsg: GenieChatMessage = {
        id: `u-${Date.now()}`,
        role: "user",
        content: text,
      };
      setMessages((prev) => [...prev, userMsg]);
      setIsSending(true);
      try {
        const res = await apiFetch<GenieResponseDto>("/api/customer/genie/chat", {
          method: "POST",
          token,
          body: JSON.stringify({ message: text }),
        });
        const assistantMsg: GenieChatMessage = {
          id: `a-${Date.now()}`,
          role: "assistant",
          content: res.reply,
          toolUsed: res.tool_used,
          actionCards: res.action_cards,
        };
        setMessages((prev) => [...prev, assistantMsg]);
        if (res.cart_updated) {
          await refreshCart();
        }
      } catch (err) {
        setMessages((prev) => [
          ...prev,
          {
            id: `e-${Date.now()}`,
            role: "assistant",
            content:
              err instanceof Error
                ? err.message
                : "Genie could not complete that request right now. Please try again.",
          },
        ]);
      } finally {
        setIsSending(false);
      }
    },
    [token, isSending, refreshCart],
  );

  const value = useMemo(
    () => ({
      messages,
      isSending,
      isPanelOpen,
      setPanelOpen,
      togglePanel,
      sendMessage,
    }),
    [messages, isSending, isPanelOpen, togglePanel, sendMessage],
  );

  return <GenieContext.Provider value={value}>{children}</GenieContext.Provider>;
}

export function useGenie() {
  return useContext(GenieContext);
}
