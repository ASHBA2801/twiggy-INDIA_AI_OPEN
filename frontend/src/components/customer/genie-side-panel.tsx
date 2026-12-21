"use client";

import { useState, type FormEvent } from "react";
import Link from "next/link";
import { useGenie } from "@/providers/genie-provider";
import { CloseIcon, SendIcon, SparkleIcon } from "@/components/customer/icons";

const QUICK_PROMPTS = [
  "Find veg dosa near me",
  "Show ingredients for crispy ghee podi dosa",
  "Add crispy ghee podi dosa",
  "View my cart",
  "Track my order",
];

export function GenieSidePanel({ variant = "docked" }: { variant?: "docked" | "page" }) {
  const { messages, isSending, isPanelOpen, setPanelOpen, sendMessage } = useGenie();
  const [draft, setDraft] = useState("");

  if (variant === "docked" && !isPanelOpen) {
    return null;
  }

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
            </h2>
            <p>Personal customer MCP assistant</p>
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

        <div className="genie-prompts" aria-label="Quick prompts">
          {QUICK_PROMPTS.map((prompt) => (
            <button
              key={prompt}
              type="button"
              className="chip"
              onClick={() => void sendMessage(prompt)}
              disabled={isSending}
              style={{ fontSize: 12, minHeight: 32, padding: "0 11px" }}
            >
              {prompt}
            </button>
          ))}
        </div>

        <div className="genie-messages" role="log" aria-live="polite">
          {messages.map((msg) => (
            <div key={msg.id} className={`genie-bubble ${msg.role}`}>
              <div>{msg.content}</div>
              {msg.toolUsed && msg.toolUsed !== "ready" && (
                <span className="genie-tool-tag">tool: {msg.toolUsed}</span>
              )}
              {msg.actionCards && msg.actionCards.length > 0 && (
                <div className="genie-action-cards">
                  {msg.actionCards.map((card) => (
                    <Link key={`${card.type}-${card.id}`} href={card.href} className="genie-action-card">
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
              )}
            </div>
          ))}
          {isSending && (
            <div className="genie-bubble assistant" aria-busy="true">
              Checking your personal context…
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
            placeholder="Ask for dishes, ingredients, cart…"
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
