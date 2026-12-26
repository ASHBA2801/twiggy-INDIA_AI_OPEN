"use client";

import { useEffect, useState, type FormEvent } from "react";
import { CopyIcon, LinkIcon, ShieldCheckIcon } from "@/components/customer/icons";
import type { AdminMcpToken, AdminMcpTokenCreated } from "@/types/admin";
import { Badge, RequestError, adminMutation, adminRequest, formatDate } from "./admin-ui";
import styles from "./admin.module.css";

const ADMIN_MCP_TOOLS: Array<{ name: string; kind: "Read" | "Confirm"; summary: string }> = [
  { name: "get_platform_health", kind: "Read", summary: "Service health, DB connectivity, uptime, and platform counts." },
  { name: "get_platform_statistics", kind: "Read", summary: "Daily, weekly, or monthly GMV, revenue, and payouts (IST)." },
  { name: "list_admin_orders", kind: "Read", summary: "Search and filter all orders by status, invoice, txn, or payment." },
  { name: "get_admin_order_tracking", kind: "Read", summary: "Live order tracking board or single-order SLA/ETA/GPS status." },
  { name: "get_admin_order_detail", kind: "Read", summary: "Full stakeholder, timing, bill, invoice, and settlement view." },
  { name: "cancel_admin_order", kind: "Confirm", summary: "Cancel an active order with stock/QR/rider cleanup (confirm=true)." },
  { name: "list_admin_restaurants", kind: "Read", summary: "List kitchens with owner/handler counts and open status." },
  { name: "list_admin_delivery_partners", kind: "Read", summary: "List riders, availability, active stops, and EOD/month dues." },
  { name: "list_admin_users", kind: "Read", summary: "List accounts across CUSTOMER, RESTAURANT, and DELIVERY_PARTNER." },
  { name: "toggle_user_active_status", kind: "Confirm", summary: "Activate or deactivate a non-admin account (confirm=true)." },
  { name: "list_admin_complaints", kind: "Read", summary: "List support tickets filtered by OPEN, IN_REVIEW, or RESOLVED." },
  { name: "update_admin_complaint", kind: "Confirm", summary: "Update complaint status & resolution note (confirm=true)." },
  { name: "get_ai_controls_status", kind: "Read", summary: "Inspect AI agent/provider enablement (never exposes keys)." },
  { name: "set_ai_agent_status", kind: "Confirm", summary: "Enable or disable server-run 'genie' or 'mcp' (confirm=true)." },
];

export function AdminMcpConnections({ token }: { token: string }) {
  const [connections, setConnections] = useState<AdminMcpToken[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadFailed, setLoadFailed] = useState(false);
  const [name, setName] = useState("Admin Assistant");
  const [expiresInDays, setExpiresInDays] = useState(90);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [createdToken, setCreatedToken] = useState<string>("");
  const [copied, setCopied] = useState<"" | "url" | "bearer">("");

  async function loadTokens() {
    setLoading(true);
    setLoadFailed(false);
    try {
      const items = await adminRequest<AdminMcpToken[]>(token, "/mcp/tokens");
      setConnections(items);
    } catch {
      setLoadFailed(true);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void loadTokens();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token]);

  async function handleCreate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy || !name.trim()) return;
    setBusy(true);
    setError("");
    setCreatedToken("");
    try {
      const result = await adminMutation<AdminMcpTokenCreated>(
        token,
        "/mcp/tokens",
        "POST",
        { name: name.trim(), expires_in_days: expiresInDays },
      );
      const { token: raw, ...meta } = result;
      setConnections((prev) => [meta, ...prev]);
      setCreatedToken(raw);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not create MCP connection.");
    } finally {
      setBusy(false);
    }
  }

  async function handleRevoke(id: string) {
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      const updated = await adminMutation<AdminMcpToken>(
        token,
        `/mcp/tokens/${encodeURIComponent(id)}`,
        "DELETE",
      );
      setConnections((prev) => prev.map((item) => (item.id === id ? updated : item)));
      setCreatedToken("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not revoke connection.");
    } finally {
      setBusy(false);
    }
  }

  const origin = typeof window !== "undefined" ? window.location.origin : "";
  const streamableUrl = createdToken ? `${origin}/api/mcp/admin/connect/${createdToken}` : "";
  const bearerUrl = `${origin}/api/mcp/admin`;

  async function copyValue(value: string, kind: "url" | "bearer") {
    try {
      await navigator.clipboard.writeText(value);
      setCopied(kind);
      window.setTimeout(() => setCopied(""), 2000);
    } catch {
      setError("Copy failed. Select and copy the value manually.");
    }
  }

  return (
    <section className={styles.section} aria-labelledby="admin-mcp-heading">
      <div className={styles.sectionHeading}>
        <div>
          <h2 id="admin-mcp-heading">Connect AI (Admin MCP)</h2>
          <p>
            Generate revocable <code>twg_amcp_*</code> credentials so external MCP clients
            (Claude, ChatGPT, Gemini CLI) can inspect and operate the Admin console with
            confirm-gated mutating tools.
          </p>
        </div>
      </div>

      <article className={styles.card}>
        <h3>Create admin MCP connection</h3>
        <form className={styles.form} onSubmit={(e) => void handleCreate(e)}>
          <div className={styles.adminMcpFormGrid}>
            <label>
              Connection name
              <input
                type="text"
                value={name}
                maxLength={80}
                required
                placeholder="e.g., Ops Claude Desktop"
                onChange={(e) => setName(e.target.value)}
                disabled={busy}
              />
            </label>
            <label>
              Expiry (days)
              <input
                type="number"
                min={1}
                max={365}
                value={expiresInDays}
                onChange={(e) => setExpiresInDays(Number(e.target.value) || 90)}
                disabled={busy}
              />
            </label>
          </div>
          <div>
            <button type="submit" className={styles.primary} disabled={busy || !name.trim()}>
              <LinkIcon size={15} /> {busy ? "Creating…" : "Create connection"}
            </button>
          </div>
        </form>

        {error && <p className={styles.error} role="alert">{error}</p>}

        {createdToken && (
          <div className={styles.adminMcpSecretBox} role="status">
            <div className={styles.actionRow}>
              <ShieldCheckIcon size={16} />
              <strong>Copy this credential now — it will not be shown again.</strong>
            </div>
            <label className={styles.adminMcpSecretLabel}>
              Zero-header Streamable HTTP URL
              <div className={styles.adminMcpCopyRow}>
                <input type="text" readOnly value={streamableUrl} className={styles.monoCode} />
                <button type="button" className={styles.secondary} onClick={() => void copyValue(streamableUrl, "url")}>
                  <CopyIcon size={14} /> {copied === "url" ? "Copied" : "Copy"}
                </button>
              </div>
            </label>
            <label className={styles.adminMcpSecretLabel}>
              Bearer endpoint (send <code>Authorization: Bearer twg_amcp_…</code>)
              <div className={styles.adminMcpCopyRow}>
                <input type="text" readOnly value={bearerUrl} className={styles.monoCode} />
                <button type="button" className={styles.secondary} onClick={() => void copyValue(bearerUrl, "bearer")}>
                  <CopyIcon size={14} /> {copied === "bearer" ? "Copied" : "Copy"}
                </button>
              </div>
            </label>
            <p className={styles.mutedText}>
              Admin MCP tokens are isolated from portal sessions and customer/restaurant MCP
              links. Removing your account from <code>TWIGGY_ADMIN_USER_IDS</code> immediately
              invalidates all tokens.
            </p>
          </div>
        )}
      </article>

      <article className={styles.card}>
        <h3>Active &amp; revoked connections</h3>
        {loadFailed && <RequestError message="Could not load admin MCP connections." retry={() => void loadTokens()} />}
        {loading && connections.length === 0 && <p className={styles.empty} role="status">Loading connections…</p>}
        {!loading && !loadFailed && connections.length === 0 && (
          <p className={styles.empty}>No admin MCP connections created yet.</p>
        )}
        {connections.length > 0 && (
          <div className={styles.tableWrap}>
            <table className={`${styles.table} ${styles.responsiveTable}`}>
              <thead>
                <tr>
                  <th>Name</th>
                  <th>Prefix</th>
                  <th>Status</th>
                  <th>Last used</th>
                  <th>Expires</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {connections.map((item) => (
                  <tr key={item.id}>
                    <td data-label="Name"><strong>{item.name}</strong></td>
                    <td data-label="Prefix"><code className={styles.monoCode}>{item.token_prefix}…</code></td>
                    <td data-label="Status">
                      <Badge tone={item.is_active ? "brand" : "danger"}>
                        {item.is_active ? "Active" : item.revoked_at ? "Revoked" : "Expired"}
                      </Badge>
                    </td>
                    <td data-label="Last used">{item.last_used_at ? formatDate(item.last_used_at) : "Never"}</td>
                    <td data-label="Expires">{formatDate(item.expires_at)}</td>
                    <td data-label="Actions" data-actions="true">
                      {item.is_active ? (
                        <button
                          type="button"
                          className={styles.secondary}
                          disabled={busy}
                          onClick={() => void handleRevoke(item.id)}
                        >
                          Disconnect
                        </button>
                      ) : (
                        <span className={styles.mutedText}>—</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </article>

      <article className={styles.card}>
        <details>
          <summary className={styles.adminMcpSummary}>
            <strong>Custom Admin MCP tools ({ADMIN_MCP_TOOLS.length})</strong>
            <span className={styles.mutedText}>Read-only &amp; confirm-gated operations</span>
          </summary>
          <div className={styles.adminMcpToolList}>
            {ADMIN_MCP_TOOLS.map((tool) => (
              <div key={tool.name} className={styles.adminMcpToolRow}>
                <div>
                  <code className={styles.monoCode}>{tool.name}</code>
                  <p>{tool.summary}</p>
                </div>
                <Badge tone={tool.kind === "Read" ? "brand" : "accent"}>
                  {tool.kind === "Read" ? "Read-only" : "Confirm gate"}
                </Badge>
              </div>
            ))}
          </div>
        </details>
      </article>
    </section>
  );
}
