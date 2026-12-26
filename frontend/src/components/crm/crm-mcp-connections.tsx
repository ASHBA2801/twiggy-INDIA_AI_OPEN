"use client";

import { useCallback, useEffect, useState, type FormEvent } from "react";
import { apiFetch } from "@/lib/api";
import { CheckIcon, CopyIcon, LinkIcon } from "@/components/customer/icons";
import type { CrmMcpToken } from "@/types/crm";
import styles from "./crm.module.css";

const AGENT_TOOLS = [
  "list_agent_support_queue",
  "get_support_conversation",
  "claim_support_conversation",
  "reply_to_support_conversation",
  "track_missing_or_cancelled_order",
  "register_formal_behaviour_complaint (confirm=true)",
  "escalate_to_crm_manager (confirm=true)",
  "resolve_support_conversation (confirm=true)",
];

const MANAGER_TOOLS = [
  "get_crm_manager_overview",
  "list_all_agent_queries",
  "get_crm_conversation_detail",
  "list_crm_agents",
  "create_crm_agent (confirm=true)",
  "toggle_crm_agent_status (confirm=true)",
  "reassign_agent_query (confirm=true)",
  "find_legal_assistance_options",
  "create_legal_assistance_referral (confirm=true)",
  "list_legal_referrals",
];

export function CrmMcpConnections({
  role,
  token,
}: {
  role: "AGENT" | "MANAGER";
  token: string;
}) {
  const apiBase = role === "MANAGER" ? "/api/crm/manager/mcp/tokens" : "/api/crm/agent/mcp/tokens";
  const mcpPath = role === "MANAGER" ? "/api/mcp/crm/manager" : "/api/mcp/crm/agent";
  const tools = role === "MANAGER" ? MANAGER_TOOLS : AGENT_TOOLS;

  const [tokens, setTokens] = useState<CrmMcpToken[]>([]);
  const [name, setName] = useState("");
  const [createdToken, setCreatedToken] = useState<string | null>(null);
  const [copied, setCopied] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const loadTokens = useCallback(async () => {
    try {
      const list = await apiFetch<CrmMcpToken[]>(apiBase, { token, cache: "no-store" });
      setTokens(list);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load MCP connections.");
    }
  }, [apiBase, token]);

  useEffect(() => {
    void loadTokens();
  }, [loadTokens]);

  const handleCreate = async (e: FormEvent) => {
    e.preventDefault();
    if (!name.trim() || busy) return;
    setBusy(true);
    setError(null);
    try {
      const res = await apiFetch<CrmMcpToken>(apiBase, {
        method: "POST",
        token,
        body: JSON.stringify({ name: name.trim(), expires_in_days: 90 }),
      });
      setCreatedToken(res.token ?? null);
      setName("");
      await loadTokens();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not create token.");
    } finally {
      setBusy(false);
    }
  };

  const handleRevoke = async (id: string) => {
    setError(null);
    try {
      await apiFetch(`${apiBase}/${encodeURIComponent(id)}`, { method: "DELETE", token });
      await loadTokens();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not revoke token.");
    }
  };

  const copyText = async (key: string, value: string) => {
    try {
      await navigator.clipboard.writeText(value);
      setCopied(key);
      window.setTimeout(() => setCopied(null), 1800);
    } catch {
      setCopied(null);
    }
  };

  const origin = typeof window !== "undefined" ? window.location.origin : "";
  const urlLink = createdToken ? `${origin}${mcpPath}/connect/${createdToken}` : null;

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      <div className={styles.card}>
        <div className={styles.row}>
          <div>
            <h2 style={{ margin: 0, fontSize: 18 }}>
              <LinkIcon size={16} /> Connect AI (MCP) — {role === "MANAGER" ? "Relationship Manager" : "Relationship Agent"}
            </h2>
            <p className={styles.muted} style={{ margin: "4px 0 0" }}>
              Create revocable {role === "MANAGER" ? "twg_crm_*" : "twg_cra_*"} credentials isolated from portal logins and other roles.
            </p>
          </div>
          <code className={styles.mono}>{mcpPath}</code>
        </div>

        {error && <div className={styles.error}>{error}</div>}

        <form onSubmit={(e) => void handleCreate(e)} style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          <input
            type="text"
            className={styles.input}
            style={{ flex: "1 1 240px" }}
            placeholder="Connection label (e.g. Claude Desktop)"
            value={name}
            onChange={(e) => setName(e.target.value)}
            required
          />
          <button type="submit" className={styles.primaryBtn} disabled={busy || !name.trim()}>
            Generate MCP Token
          </button>
        </form>

        {createdToken && (
          <div className={styles.notice} style={{ display: "flex", flexDirection: "column", gap: 8 }}>
            <strong>Save this token now — it is shown only once:</strong>
            <div className={styles.row}>
              <code className={styles.mono} style={{ wordBreak: "break-all" }}>{createdToken}</code>
              <button
                type="button"
                className={styles.secondaryBtn}
                onClick={() => void copyText("tok", createdToken)}
              >
                {copied === "tok" ? <CheckIcon size={14} /> : <CopyIcon size={14} />}
                {copied === "tok" ? "Copied" : "Copy token"}
              </button>
            </div>
            {urlLink && (
              <div className={styles.row}>
                <code className={styles.mono} style={{ wordBreak: "break-all" }}>{urlLink}</code>
                <button
                  type="button"
                  className={styles.secondaryBtn}
                  onClick={() => void copyText("url", urlLink)}
                >
                  {copied === "url" ? <CheckIcon size={14} /> : <CopyIcon size={14} />}
                  {copied === "url" ? "Copied" : "Copy zero-header URL"}
                </button>
              </div>
            )}
          </div>
        )}
      </div>

      <div className={styles.card}>
        <h3 style={{ margin: 0, fontSize: 15 }}>Active MCP Credentials</h3>
        {tokens.length === 0 ? (
          <p className={styles.muted}>No MCP credentials created yet.</p>
        ) : (
          <div className={styles.tableWrap}>
            <table className={styles.table}>
              <thead>
                <tr>
                  <th>Name</th>
                  <th>Prefix</th>
                  <th>Status</th>
                  <th>Created</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {tokens.map((t) => (
                  <tr key={t.id}>
                    <td data-label="Name">{t.name}</td>
                    <td data-label="Prefix" className={styles.mono}>{t.token_prefix}…</td>
                    <td data-label="Status">
                      <span className={`${styles.badge} ${t.is_active ? styles.badgeBrand : ""}`}>
                        {t.is_active ? "Active" : "Revoked"}
                      </span>
                    </td>
                    <td data-label="Created">{new Date(t.created_at).toLocaleDateString()}</td>
                    <td data-label="Action" data-actions="true">
                      {t.is_active && (
                        <button
                          type="button"
                          className={styles.secondaryBtn}
                          onClick={() => void handleRevoke(t.id)}
                        >
                          Revoke
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <div className={styles.card}>
        <h3 style={{ margin: 0, fontSize: 15 }}>Available MCP Tools ({tools.length})</h3>
        <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
          {tools.map((tool) => (
            <code key={tool} className={styles.badge}>
              {tool}
            </code>
          ))}
        </div>
      </div>
    </div>
  );
}
