"use client";
import { useEffect, useRef, useState } from "react";
import { useAuth } from "@/hooks/use-auth";
import { apiFetch } from "@/lib/api";

type Connection = {
  id: string;
  name: string;
  membership_role: string;
  expires_at: string;
  is_active: boolean;
  token?: string;
};
export function RestaurantMcpConnections({
  role,
}: {
  role: "OWNER" | "HANDLER";
}) {
  const { user, token } = useAuth();
  const memberships = (user?.restaurantMemberships ?? []).filter((m) =>
    role === "OWNER" ? m.role === "OWNER" : true,
  );
  const [selected, setSelected] = useState("");
  const membership =
    memberships.find((m) => m.restaurantId === selected) ??
    memberships.find((m) => m.role === role) ??
    memberships[0];
  const [connections, setConnections] = useState<Connection[]>([]);
  const [name, setName] = useState("My agent");
  const [link, setLink] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const generation = useRef(0);
  const endpoint = membership
    ? `/api/restaurant/${encodeURIComponent(membership.restaurantId)}/mcp/tokens`
    : "";
  useEffect(() => {
    let current = true;
    const loadGeneration = ++generation.current;
    setLink("");
    setConnections([]);
    setError("");
    if (endpoint && token)
      apiFetch<Connection[]>(endpoint, { token })
        .then((items) => {
          if (current && generation.current === loadGeneration)
            setConnections(items);
        })
        .catch((e: unknown) => {
          if (current && generation.current === loadGeneration)
            setError(
              e instanceof Error ? e.message : "Could not load connections.",
            );
        });
    return () => {
      current = false;
    };
  }, [endpoint, token]);
  async function create() {
    if (!endpoint || !token || busy) return;
    const currentGeneration = ++generation.current;
    setBusy(true);
    setError("");
    setLink("");
    try {
      const result = await apiFetch<Connection>(endpoint, {
        method: "POST",
        token,
        body: JSON.stringify({ name, expires_in_days: 90 }),
      });
      if (generation.current !== currentGeneration) return;
      const { token: rawToken, ...metadata } = result;
      setConnections((items) => [metadata, ...items]);
      setLink(
        `${window.location.origin}/api/mcp/restaurant/connect/${rawToken}`,
      );
    } catch (e) {
      if (generation.current === currentGeneration)
        setError(
          e instanceof Error ? e.message : "Could not create connection.",
        );
    } finally {
      setBusy(false);
    }
  }
  async function revoke(id: string) {
    if (!token || busy) return;
    const currentGeneration = ++generation.current;
    setBusy(true);
    setError("");
    try {
      const result = await apiFetch<Connection>(
        `${endpoint}/${encodeURIComponent(id)}`,
        { method: "DELETE", token },
      );
      if (generation.current !== currentGeneration) return;
      setConnections((items) =>
        items.map((item) => (item.id === id ? result : item)),
      );
      setLink("");
    } catch (e) {
      if (generation.current === currentGeneration)
        setError(e instanceof Error ? e.message : "Could not disconnect.");
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="portal-page">
      <section className="surface-card restaurant-mcp-card">
        <div className="page-head" style={{ marginBottom: 4 }}>
          <div>
            <h1>Connect an AI agent</h1>
            <p className="muted-copy" style={{ marginTop: 6, fontSize: 14 }}>
              Connect an MCP-compatible agent to your restaurant. Its access is
              limited to your restaurant and your current role.
            </p>
          </div>
        </div>
        <p className="muted-copy" style={{ margin: 0, fontSize: 13 }}>
          Connections expire after 90 days. Treat the link like a password and
          share it only with your agent provider. Cloud agents require a public
          HTTPS deployment.
        </p>
        {membership && (
          <div className="portal-subpanel" style={{ fontSize: 13.5 }}>
            <strong>Access:</strong> {membership.role} · {membership.restaurantName}
          </div>
        )}
        {memberships.length > 1 && (
          <div className="field-group">
            <label htmlFor="restaurant-mcp-restaurant">Restaurant</label>
            <select
              id="restaurant-mcp-restaurant"
              className="field-input"
              value={membership?.restaurantId ?? ""}
              onChange={(event) => setSelected(event.target.value)}
            >
              {memberships.map((m) => (
                <option key={m.restaurantId} value={m.restaurantId}>
                  {m.restaurantName} · {m.role}
                </option>
              ))}
            </select>
          </div>
        )}
        <div className="restaurant-mcp-form-row">
          <div className="field-group" style={{ flex: 1 }}>
            <label htmlFor="restaurant-mcp-name">Connection name</label>
            <input
              id="restaurant-mcp-name"
              className="field-input"
              value={name}
              maxLength={80}
              onChange={(event) => setName(event.target.value)}
            />
          </div>
          <button
            type="button"
            className="btn-primary restaurant-mcp-create-btn"
            disabled={busy || !name.trim() || !endpoint}
            onClick={create}
          >
            Create connection
          </button>
        </div>
        {error && (
          <div className="error-banner" role="alert">
            {error}
          </div>
        )}
        {link && (
          <div className="portal-subpanel restaurant-mcp-link-box">
            <strong>Copy this link now; it will not be shown again.</strong>
            <input
              aria-label="Connection link"
              className="field-input num"
              readOnly
              value={link}
            />
            <div className="restaurant-mcp-link-actions">
              <button
                type="button"
                className="btn-secondary"
                onClick={() =>
                  navigator.clipboard
                    .writeText(link)
                    .catch(() =>
                      setError("Copy failed; select and copy the link above."),
                    )
                }
              >
                Copy link
              </button>
              <span className="muted-copy" style={{ fontSize: 12.5 }}>
                Paste it into your agent&apos;s remote MCP server settings.
              </span>
            </div>
          </div>
        )}
        <div className="restaurant-mcp-list">
          <h2 style={{ margin: 0, fontSize: 17 }}>Connections</h2>
          {connections.length === 0 && (
            <p className="muted-copy" style={{ margin: 0 }}>
              No connections yet.
            </p>
          )}
          {connections.map((item) => (
            <div key={item.id} className="portal-subpanel restaurant-mcp-item">
              <div className="restaurant-mcp-item-meta">
                <strong>{item.name}</strong>
                <span className="muted-copy" style={{ fontSize: 12.5 }}>
                  {item.membership_role} ·{" "}
                  {item.is_active
                    ? `Expires ${new Date(item.expires_at).toLocaleDateString()}`
                    : "Inactive"}
                </span>
              </div>
              {item.is_active && (
                <button
                  type="button"
                  className="btn-secondary restaurant-row-action-btn"
                  disabled={busy}
                  onClick={() => revoke(item.id)}
                >
                  Disconnect
                </button>
              )}
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}
