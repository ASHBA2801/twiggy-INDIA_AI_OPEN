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
    <section className="surface-card" style={{ padding: 24, maxWidth: 760 }}>
      <h1>Connect an AI agent</h1>
      <p>
        Connect an MCP-compatible agent to your restaurant. Its access is
        limited to your restaurant and your current role.
      </p>
      <p>
        Connections expire after 90 days. Treat the link like a password and
        share it only with your agent provider. Cloud agents require a public
        HTTPS deployment.
      </p>
      {membership && (
        <p>
          Access: {membership.role} · {membership.restaurantName}
        </p>
      )}
      {memberships.length > 1 && (
        <p>
          <label htmlFor="restaurant-mcp-restaurant">Restaurant</label>{" "}
          <select
            id="restaurant-mcp-restaurant"
            value={membership?.restaurantId ?? ""}
            onChange={(event) => setSelected(event.target.value)}
          >
            {memberships.map((m) => (
              <option key={m.restaurantId} value={m.restaurantId}>
                {m.restaurantName} · {m.role}
              </option>
            ))}
          </select>
        </p>
      )}
      <label htmlFor="restaurant-mcp-name">Connection name</label>{" "}
      <input
        id="restaurant-mcp-name"
        value={name}
        maxLength={80}
        onChange={(event) => setName(event.target.value)}
      />{" "}
      <button
        className="btn-primary"
        disabled={busy || !name.trim() || !endpoint}
        onClick={create}
      >
        Create connection
      </button>
      {error && <p role="alert">{error}</p>}
      {link && (
        <div style={{ marginTop: 20 }}>
          <strong>Copy this link now; it will not be shown again.</strong>
          <p>
            <input
              aria-label="Connection link"
              readOnly
              value={link}
              style={{ width: "100%" }}
            />
          </p>
          <button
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
          <p>Paste it into your agent&apos;s remote MCP server settings.</p>
        </div>
      )}
      <h2>Connections</h2>
      {connections.length === 0 && <p>No connections yet.</p>}
      {connections.map((item) => (
        <div
          key={item.id}
          style={{
            display: "flex",
            gap: 12,
            alignItems: "center",
            marginBottom: 10,
          }}
        >
          <span>
            {item.name} · {item.membership_role} ·{" "}
            {item.is_active
              ? `Expires ${new Date(item.expires_at).toLocaleDateString()}`
              : "Inactive"}
          </span>
          {item.is_active && (
            <button
              className="btn-secondary"
              disabled={busy}
              onClick={() => revoke(item.id)}
            >
              Disconnect
            </button>
          )}
        </div>
      ))}
    </section>
  );
}
