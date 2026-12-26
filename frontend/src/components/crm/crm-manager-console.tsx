"use client";

import { useCallback, useEffect, useState, type FormEvent } from "react";
import { useRouter } from "next/navigation";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/hooks/use-auth";
import {
  BarChartIcon, CheckIcon, CloseIcon, CopyIcon, LinkIcon, MessageSquareIcon, RotateCcwIcon, ShieldCheckIcon, UserIcon,
} from "@/components/customer/icons";
import { GenieFab } from "@/components/common/genie-fab";
import type {
  CrmAgentSummary,
  CrmManagerOverview,
  LegalCategory,
  LegalCounselOption,
  LegalReferral,
  SupportConversation,
} from "@/types/crm";
import { CrmGeniePanel } from "./crm-genie-panel";
import { CrmMcpConnections } from "./crm-mcp-connections";
import styles from "./crm.module.css";

type ManagerSection = "overview" | "queries" | "agents" | "legal" | "mcp";

const NAV_ITEMS: Array<{ id: ManagerSection; label: string; icon: typeof BarChartIcon }> = [
  { id: "overview", label: "Overview", icon: BarChartIcon },
  { id: "queries", label: "All Agent Queries", icon: MessageSquareIcon },
  { id: "agents", label: "Manage Agents", icon: UserIcon },
  { id: "legal", label: "Legal Assistance", icon: ShieldCheckIcon },
  { id: "mcp", label: "Connect AI (MCP)", icon: LinkIcon },
];

function generateTempPassword(): string {
  const chars = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnpqrstuvwxyz23456789";
  let suffix = "";
  if (typeof window !== "undefined" && window.crypto?.getRandomValues) {
    const bytes = new Uint8Array(8);
    window.crypto.getRandomValues(bytes);
    for (let i = 0; i < bytes.length; i += 1) {
      suffix += chars[bytes[i] % chars.length];
    }
  } else {
    for (let i = 0; i < 8; i += 1) {
      suffix += chars[Math.floor(Math.random() * chars.length)];
    }
  }
  return `Twg@${suffix}`;
}

export function CrmManagerConsole() {
  const { user, token, logout, isLoading } = useAuth();
  const router = useRouter();
  const [section, setSection] = useState<ManagerSection>("overview");
  const [genieOpen, setGenieOpen] = useState(false);

  const [overview, setOverview] = useState<CrmManagerOverview | null>(null);
  const [queries, setQueries] = useState<SupportConversation[]>([]);
  const [selectedQuery, setSelectedQuery] = useState<SupportConversation | null>(null);
  const [agents, setAgents] = useState<CrmAgentSummary[]>([]);
  const [reassignAgentId, setReassignAgentId] = useState("");
  const [replyText, setReplyText] = useState("");

  // Agent creation state
  const [aName, setAName] = useState("");
  const [aEmail, setAEmail] = useState("");
  const [aPhone, setAPhone] = useState("");
  const [aTempPassword, setATempPassword] = useState("");
  const [copiedTempPw, setCopiedTempPw] = useState(false);
  const [tempCred, setTempCred] = useState<{ email: string; password: string } | null>(null);

  // Legal assistance state
  const [legalCatFilter, setLegalCatFilter] = useState<string>("");
  const [directory, setDirectory] = useState<LegalCounselOption[]>([]);
  const [referrals, setReferrals] = useState<LegalReferral[]>([]);
  const [refConvId, setRefConvId] = useState("");
  const [refCategory, setRefCategory] = useState<LegalCategory>("FOOD_SAFETY");
  const [refSeverity, setRefSeverity] = useState<"MEDIUM" | "HIGH" | "CRITICAL">("HIGH");
  const [refFirm, setRefFirm] = useState("");
  const [refSummary, setRefSummary] = useState("");

  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadOverview = useCallback(async () => {
    if (!token) return;
    try {
      const ov = await apiFetch<CrmManagerOverview>("/api/crm/manager/overview", {
        token,
        cache: "no-store",
      });
      setOverview(ov);
      setAgents(ov.agents);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load overview.");
    }
  }, [token]);

  const loadQueries = useCallback(async () => {
    if (!token) return;
    try {
      const [qs, ags] = await Promise.all([
        apiFetch<SupportConversation[]>("/api/crm/manager/conversations", { token, cache: "no-store" }),
        apiFetch<CrmAgentSummary[]>("/api/crm/manager/agents", { token, cache: "no-store" }),
      ]);
      setQueries(qs);
      setAgents(ags);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load queries.");
    }
  }, [token]);

  const loadLegal = useCallback(async () => {
    if (!token) return;
    try {
      const qs = legalCatFilter ? `?category=${encodeURIComponent(legalCatFilter)}` : "";
      const [dir, refs] = await Promise.all([
        apiFetch<LegalCounselOption[]>(`/api/crm/manager/legal/directory${qs}`, {
          token,
          cache: "no-store",
        }),
        apiFetch<LegalReferral[]>("/api/crm/manager/legal/referrals", { token, cache: "no-store" }),
      ]);
      setDirectory(dir);
      setReferrals(refs);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load legal resources.");
    }
  }, [token, legalCatFilter]);

  useEffect(() => {
    if (!token) return;
    if (section === "overview") void loadOverview();
    if (section === "queries") void loadQueries();
    if (section === "agents") void loadOverview();
    if (section === "legal") void loadLegal();
  }, [token, section, loadOverview, loadQueries, loadLegal]);

  const handleCreateAgent = async (e: FormEvent) => {
    e.preventDefault();
    if (!token || !aName.trim() || !aEmail.trim()) return;
    const trimmedTempPw = aTempPassword.trim();
    if (trimmedTempPw && trimmedTempPw.length < 8) {
      setError("Temporary password must be at least 8 characters, or leave blank to auto-generate.");
      return;
    }
    setError(null);
    setTempCred(null);
    setCopiedTempPw(false);
    try {
      const payload: {
        full_name: string;
        email: string;
        phone: string;
        temporary_password?: string;
      } = {
        full_name: aName.trim(),
        email: aEmail.trim(),
        phone: aPhone.trim(),
      };
      if (trimmedTempPw) {
        payload.temporary_password = trimmedTempPw;
      }
      const res = await apiFetch<{ agent: CrmAgentSummary; temporary_password: string }>(
        "/api/crm/manager/agents",
        {
          method: "POST",
          token,
          body: JSON.stringify(payload),
        },
      );
      setTempCred({ email: res.agent.email, password: res.temporary_password });
      setAName("");
      setAEmail("");
      setAPhone("");
      setATempPassword("");
      await loadOverview();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not create agent.");
    }
  };

  const handleCopyTempPassword = async (password: string) => {
    try {
      await navigator.clipboard.writeText(password);
      setCopiedTempPw(true);
      window.setTimeout(() => setCopiedTempPw(false), 2000);
    } catch {
      setCopiedTempPw(false);
    }
  };

  const handleToggleAgent = async (agent: CrmAgentSummary) => {
    if (!token) return;
    setError(null);
    await apiFetch(`/api/crm/manager/agents/${agent.id}`, {
      method: "PATCH",
      token,
      body: JSON.stringify({ is_active: !agent.is_active }),
    });
    setNotice(`${agent.email} is now ${!agent.is_active ? "active" : "disabled"}.`);
    await loadOverview();
  };

  const handleReassign = async () => {
    if (!token || !selectedQuery) return;
    setError(null);
    const updated = await apiFetch<SupportConversation>(
      `/api/crm/manager/conversations/${selectedQuery.id}/reassign`,
      {
        method: "POST",
        token,
        body: JSON.stringify({ agent_user_id: reassignAgentId || null }),
      },
    );
    setSelectedQuery(updated);
    setNotice(`Reassigned ${updated.id}.`);
    await loadQueries();
  };

  const handleCreateReferral = async (e: FormEvent) => {
    e.preventDefault();
    if (!token || refSummary.trim().length < 10) return;
    setError(null);
    try {
      const created = await apiFetch<LegalReferral>("/api/crm/manager/legal/referrals", {
        method: "POST",
        token,
        body: JSON.stringify({
          conversation_id: refConvId.trim() || null,
          category: refCategory,
          severity: refSeverity,
          counsel_firm: refFirm.trim(),
          summary: refSummary.trim(),
        }),
      });
      setNotice(`Legal referral ${created.id} created.`);
      setRefSummary("");
      setRefConvId("");
      await loadLegal();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not create legal referral.");
    }
  };

  if (isLoading) {
    return <div className="auth-stage"><p className="muted-copy">Loading Manager Console…</p></div>;
  }

  if (!user || !token) {
    return (
      <div className="auth-stage">
        <section className="surface-card auth-card">
          <h1>Sign in required</h1>
          <p className="muted-copy">Sign in with your Customer Relationship Manager account.</p>
          <button type="button" className="btn-primary" onClick={() => router.push("/login")}>
            Go to sign in
          </button>
        </section>
      </div>
    );
  }

  if (user.accountType !== "CUSTOMER_RELATIONSHIP_MANAGER") {
    return (
      <div className="auth-stage">
        <section className="surface-card auth-card">
          <h1>Access denied</h1>
          <p className="muted-copy">This console is restricted to Customer Relationship Managers.</p>
          <button type="button" className="btn-secondary" onClick={() => void logout()}>
            Sign out
          </button>
        </section>
      </div>
    );
  }

  return (
    <div className={styles.shell}>
      <header className={styles.topbar}>
        <div className={styles.brandGroup}>
          <div className={styles.brandMark}>T</div>
          <div className={styles.brandMeta}>
            <strong className={styles.brandTitle}>Twiggy CRM Oversight</strong>
            <span className={styles.muted}>{user.fullName || user.email}</span>
          </div>
          <span className={styles.rolePill}>Relationship Manager</span>
        </div>
        <div className={styles.topbarActions}>
          <button
            type="button"
            className={`${styles.secondaryBtn} ${styles.signOutBtn}`}
            onClick={() => void logout()}
          >
            Sign out
          </button>
        </div>
      </header>

      <div className={styles.layout}>
        <nav className={styles.sidebar} aria-label="Manager navigation">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            return (
              <button
                key={item.id}
                type="button"
                className={`${styles.navBtn} ${section === item.id ? styles.navBtnActive : ""}`}
                onClick={() => setSection(item.id)}
              >
                <Icon size={17} /> {item.label}
              </button>
            );
          })}
        </nav>

        <main className={styles.main}>
          {error && <div className={styles.error} role="alert">{error}</div>}
          {notice && <div className={styles.notice} role="status">{notice}</div>}

          {section === "overview" && overview && (
            <>
              <div className={styles.kpiGrid}>
                <div className={styles.kpiCard}><span>Active Agents</span><strong>{overview.active_agents}/{overview.total_agents}</strong></div>
                <div className={styles.kpiCard}><span>Waiting for Agent</span><strong>{overview.waiting_agent_chats}</strong></div>
                <div className={styles.kpiCard}><span>Escalated to Manager</span><strong>{overview.escalated_manager_chats}</strong></div>
                <div className={styles.kpiCard}><span>Active Legal Referrals</span><strong>{overview.active_legal_referrals}</strong></div>
                <div className={styles.kpiCard}><span>Open Formal Complaints</span><strong>{overview.open_formal_complaints}</strong></div>
              </div>
              <div className={styles.card}>
                <div className={styles.row}>
                  <h2 style={{ margin: 0, fontSize: 18 }}>Agent Workload</h2>
                  <button type="button" className={styles.secondaryBtn} onClick={() => void loadOverview()}>
                    <RotateCcwIcon size={14} /> Refresh
                  </button>
                </div>
                <div className={styles.tableWrap}>
                  <table className={styles.table}>
                    <thead>
                      <tr>
                        <th>Agent</th>
                        <th>Email</th>
                        <th>Status</th>
                        <th>Active Queries</th>
                        <th>Resolved</th>
                        <th>Formal Complaints</th>
                      </tr>
                    </thead>
                    <tbody>
                      {overview.agents.map((a) => (
                        <tr key={a.id}>
                          <td data-label="Agent"><strong>{a.full_name}</strong></td>
                          <td data-label="Email">{a.email}</td>
                          <td data-label="Status"><span className={`${styles.badge} ${a.is_active ? styles.badgeBrand : ""}`}>{a.is_active ? "Active" : "Disabled"}</span></td>
                          <td data-label="Active Queries">{a.active_queries_count}</td>
                          <td data-label="Resolved">{a.resolved_queries_count}</td>
                          <td data-label="Formal Complaints">{a.formal_complaints_filed}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </>
          )}

          {section === "queries" && (
            <div className={styles.split}>
              <div className={styles.card}>
                <div className={styles.row}>
                  <strong style={{ fontSize: 14 }}>All Queries ({queries.length})</strong>
                  <button type="button" className={styles.secondaryBtn} onClick={() => void loadQueries()}>Refresh</button>
                </div>
                <div className={styles.list}>
                  {queries.map((q) => (
                    <button
                      key={q.id}
                      type="button"
                      className={`${styles.listItem} ${selectedQuery?.id === q.id ? styles.listItemActive : ""}`}
                      onClick={async () => {
                        const d = await apiFetch<SupportConversation>(
                          `/api/crm/manager/conversations/${q.id}`,
                          { token, cache: "no-store" },
                        );
                        setSelectedQuery(d);
                        setReassignAgentId(d.assigned_agent_id ?? "");
                        setRefConvId(d.id);
                      }}
                    >
                      <div className={styles.row}>
                        <strong style={{ fontSize: 13 }}>{q.subject || q.id}</strong>
                        <span className={`${styles.badge} ${q.status === "LEGAL_ESCALATED" ? styles.badgeBrand : q.status === "ESCALATED_MANAGER" ? styles.badgeWarn : ""}`}>
                          {q.status.replaceAll("_", " ")}
                        </span>
                      </div>
                      <span className={styles.muted}>
                        {q.assigned_agent_name ? `Agent: ${q.assigned_agent_name}` : "Unassigned"} · {q.priority}
                      </span>
                    </button>
                  ))}
                </div>
              </div>

              <div className={styles.card}>
                {!selectedQuery ? (
                  <p className={styles.muted}>Select any agent query to inspect, reassign, reply, or escalate to legal counsel.</p>
                ) : (
                  <>
                    <div className={styles.row}>
                      <div>
                        <h3 style={{ margin: 0, fontSize: 16 }}>{selectedQuery.subject}</h3>
                        <span className={styles.muted}>
                          {selectedQuery.id} · {selectedQuery.customer_name} · Legal: {selectedQuery.legal_case_status}
                        </span>
                      </div>
                      <div className={styles.filterBar}>
                        <select
                          className={styles.select}
                          style={{ width: "auto", flex: "1 1 160px" }}
                          value={reassignAgentId}
                          onChange={(e) => setReassignAgentId(e.target.value)}
                        >
                          <option value="">Unassigned queue</option>
                          {agents.filter((a) => a.is_active).map((a) => (
                            <option key={a.id} value={a.id}>{a.full_name}</option>
                          ))}
                        </select>
                        <button type="button" className={styles.secondaryBtn} onClick={() => void handleReassign()}>
                          Reassign
                        </button>
                        <button
                          type="button"
                          className={styles.secondaryBtn}
                          onClick={() => {
                            setRefConvId(selectedQuery.id);
                            setSection("legal");
                          }}
                        >
                          Seek Legal Help
                        </button>
                      </div>
                    </div>

                    <div className={styles.chatStream}>
                      {selectedQuery.messages.map((m) => (
                        <div
                          key={m.id}
                          className={`${styles.bubble} ${
                            m.sender_type === "SYSTEM"
                              ? styles.bubbleSystem
                              : m.is_internal
                                ? styles.bubbleInternal
                                : m.sender_type === "AGENT" || m.sender_type === "MANAGER"
                                  ? styles.bubbleStaff
                                  : ""
                          }`}
                        >
                          <div style={{ fontSize: 11, fontWeight: 700, opacity: 0.75 }}>{m.sender_label}</div>
                          {m.content}
                        </div>
                      ))}
                    </div>

                    <form
                      className={styles.replyForm}
                      onSubmit={async (e) => {
                        e.preventDefault();
                        if (!replyText.trim()) return;
                        const updated = await apiFetch<SupportConversation>(
                          `/api/crm/manager/conversations/${selectedQuery.id}/messages`,
                          {
                            method: "POST",
                            token,
                            body: JSON.stringify({ content: replyText.trim(), is_internal: false }),
                          },
                        );
                        setSelectedQuery(updated);
                        setReplyText("");
                      }}
                    >
                      <input
                        className={styles.input}
                        placeholder="Send manager response…"
                        value={replyText}
                        onChange={(e) => setReplyText(e.target.value)}
                      />
                      <button type="submit" className={styles.primaryBtn}>Reply</button>
                    </form>
                  </>
                )}
              </div>
            </div>
          )}

          {section === "agents" && (
            <div style={{ display: "grid", gap: 16 }}>
              <form className={styles.card} onSubmit={(e) => void handleCreateAgent(e)}>
                <h2 style={{ margin: 0, fontSize: 18 }}>Create Customer Relationship Agent</h2>
                <p className={styles.muted} style={{ margin: 0 }}>
                  Agents have no public registration portal and no customer portal. Share the generated temporary password securely.
                </p>
                <div className={styles.formGrid}>
                  <label className={styles.fieldLabel}>
                    Full name
                    <input
                      className={styles.input}
                      required
                      placeholder="e.g. Rohan Kulkarni"
                      value={aName}
                      onChange={(e) => setAName(e.target.value)}
                    />
                  </label>
                  <label className={styles.fieldLabel}>
                    Email address
                    <input
                      className={styles.input}
                      type="email"
                      required
                      placeholder="agent@twiggy.local"
                      value={aEmail}
                      onChange={(e) => setAEmail(e.target.value)}
                    />
                  </label>
                  <label className={styles.fieldLabel}>
                    Phone (optional)
                    <input
                      className={styles.input}
                      placeholder="+91 98765 43210"
                      value={aPhone}
                      onChange={(e) => setAPhone(e.target.value)}
                    />
                  </label>
                  <label className={styles.fieldLabel}>
                    Temporary password
                    <div className={styles.passwordFieldRow}>
                      <input
                        className={styles.input}
                        type="text"
                        autoComplete="new-password"
                        placeholder="Min 8 chars (or auto-generate)"
                        value={aTempPassword}
                        onChange={(e) => setATempPassword(e.target.value)}
                        data-testid="crm-agent-temp-password-input"
                      />
                      <button
                        type="button"
                        className={styles.secondaryBtn}
                        onClick={() => setATempPassword(generateTempPassword())}
                        data-testid="crm-agent-generate-password-btn"
                      >
                        Generate
                      </button>
                    </div>
                  </label>
                </div>
                <div>
                  <button type="submit" className={styles.primaryBtn}>Create Agent</button>
                </div>
                {tempCred && (
                  <div className={styles.credentialBanner} role="status" data-testid="crm-agent-temp-password-banner">
                    <div className={styles.credentialBannerRow}>
                      <span>
                        Created <strong>{tempCred.email}</strong>. Share this temporary password securely (shown once):
                      </span>
                      <button
                        type="button"
                        className={styles.secondaryBtn}
                        onClick={() => setTempCred(null)}
                        aria-label="Dismiss temporary password notice"
                        style={{ minHeight: 34, padding: "4px 8px" }}
                      >
                        <CloseIcon size={14} /> Dismiss
                      </button>
                    </div>
                    <div className={styles.credentialBannerRow}>
                      <code className={styles.credentialCode}>{tempCred.password}</code>
                      <button
                        type="button"
                        className={styles.secondaryBtn}
                        onClick={() => void handleCopyTempPassword(tempCred.password)}
                      >
                        {copiedTempPw ? <CheckIcon size={14} /> : <CopyIcon size={14} />}
                        {copiedTempPw ? "Copied" : "Copy"}
                      </button>
                    </div>
                  </div>
                )}
              </form>

              <div className={styles.card}>
                <h3 style={{ margin: 0, fontSize: 15 }}>Agents Directory</h3>
                <div className={styles.tableWrap}>
                  <table className={styles.table}>
                    <thead>
                      <tr>
                        <th>Name</th>
                        <th>Email</th>
                        <th>Active Chats</th>
                        <th>Status</th>
                        <th />
                      </tr>
                    </thead>
                    <tbody>
                      {agents.map((a) => (
                        <tr key={a.id}>
                          <td data-label="Name"><strong>{a.full_name}</strong></td>
                          <td data-label="Email">{a.email}</td>
                          <td data-label="Active Chats">{a.active_queries_count}</td>
                          <td data-label="Status"><span className={`${styles.badge} ${a.is_active ? styles.badgeBrand : ""}`}>{a.is_active ? "Active" : "Disabled"}</span></td>
                          <td data-label="Action" data-actions="true">
                            <button type="button" className={styles.secondaryBtn} onClick={() => void handleToggleAgent(a)}>
                              {a.is_active ? "Deactivate" : "Activate"}
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </div>
          )}

          {section === "legal" && (
            <div style={{ display: "grid", gap: 16 }}>
              <div className={styles.card}>
                <div className={styles.row}>
                  <h2 style={{ margin: 0, fontSize: 18 }}>Legal Assistance Directory</h2>
                  <select
                    className={styles.select}
                    style={{ width: "auto" }}
                    value={legalCatFilter}
                    onChange={(e) => setLegalCatFilter(e.target.value)}
                  >
                    <option value="">All specialties</option>
                    <option value="FOOD_SAFETY">Food Safety / FSSAI</option>
                    <option value="HARASSMENT_OR_MISCONDUCT">Harassment / Misconduct</option>
                    <option value="FRAUD_OR_THEFT">Fraud / Theft</option>
                    <option value="CONSUMER_DISPUTE">Consumer Dispute</option>
                  </select>
                </div>
                <div className={styles.formGrid}>
                  {directory.map((opt) => (
                    <div key={opt.id} className={styles.listItem} onClick={() => setRefFirm(opt.firm_name)}>
                      <strong>{opt.firm_name}</strong>
                      <span className={styles.muted}>{opt.specialty}</span>
                      <span className={styles.mono}>{opt.contact_email} · {opt.contact_phone}</span>
                      <span className={styles.muted}>{opt.statutory_guidance}</span>
                      <span className={styles.badge}>SLA: {opt.sla_response}</span>
                    </div>
                  ))}
                </div>
              </div>

              <form className={styles.card} onSubmit={(e) => void handleCreateReferral(e)}>
                <h3 style={{ margin: 0, fontSize: 16 }}>Create Legal Referral</h3>
                <div className={styles.formGrid}>
                  <input className={styles.input} placeholder="Conversation ID (CONV-...)" value={refConvId} onChange={(e) => setRefConvId(e.target.value)} />
                  <select className={styles.select} value={refCategory} onChange={(e) => setRefCategory(e.target.value as LegalCategory)}>
                    <option value="FOOD_SAFETY">Food Safety</option>
                    <option value="HARASSMENT_OR_MISCONDUCT">Harassment / Misconduct</option>
                    <option value="FRAUD_OR_THEFT">Fraud / Theft</option>
                    <option value="CONSUMER_DISPUTE">Consumer Dispute</option>
                    <option value="REGULATORY_FSSAI">Regulatory FSSAI</option>
                  </select>
                  <select className={styles.select} value={refSeverity} onChange={(e) => setRefSeverity(e.target.value as "MEDIUM" | "HIGH" | "CRITICAL")}>
                    <option value="MEDIUM">Medium</option>
                    <option value="HIGH">High</option>
                    <option value="CRITICAL">Critical</option>
                  </select>
                  <input className={styles.input} placeholder="Counsel firm (auto-matched if blank)" value={refFirm} onChange={(e) => setRefFirm(e.target.value)} />
                </div>
                <textarea
                  className={styles.textarea}
                  rows={3}
                  required
                  minLength={10}
                  placeholder="Case summary & legal assistance needed…"
                  value={refSummary}
                  onChange={(e) => setRefSummary(e.target.value)}
                />
                <div>
                  <button type="submit" className={styles.primaryBtn}>Submit Legal Referral</button>
                </div>
              </form>

              <div className={styles.card}>
                <h3 style={{ margin: 0, fontSize: 15 }}>Active Legal Referrals ({referrals.length})</h3>
                <div className={styles.tableWrap}>
                  <table className={styles.table}>
                    <thead>
                      <tr>
                        <th>ID</th>
                        <th>Category</th>
                        <th>Severity</th>
                        <th>Counsel Firm</th>
                        <th>Conversation</th>
                        <th>Status</th>
                      </tr>
                    </thead>
                    <tbody>
                      {referrals.map((r) => (
                        <tr key={r.id}>
                          <td data-label="ID" className={styles.mono}>{r.id}</td>
                          <td data-label="Category">{r.category.replaceAll("_", " ")}</td>
                          <td data-label="Severity"><span className={`${styles.badge} ${styles.badgeBrand}`}>{r.severity}</span></td>
                          <td data-label="Counsel Firm">{r.counsel_firm}</td>
                          <td data-label="Conversation" className={styles.mono}>{r.conversation_id || "—"}</td>
                          <td data-label="Status"><span className={styles.badge}>{r.status}</span></td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </div>
          )}

          {section === "mcp" && <CrmMcpConnections role="MANAGER" token={token} />}
        </main>
      </div>

      <nav className={styles.mobileNav} aria-label="Manager mobile navigation">
        {NAV_ITEMS.map((item) => {
          const Icon = item.icon;
          return (
            <button
              key={item.id}
              type="button"
              className={`${styles.mobileNavBtn} ${section === item.id ? styles.mobileNavBtnActive : ""}`}
              onClick={() => setSection(item.id)}
            >
              <Icon size={16} />
              {item.label.split(" ")[0]}
            </button>
          );
        })}
      </nav>

      <GenieFab
        open={genieOpen}
        onClick={() => setGenieOpen(true)}
        label="Open Manager Genie assistant"
        testId="manager-genie-toggle"
      />

      <CrmGeniePanel role="MANAGER" token={token} open={genieOpen} onClose={() => setGenieOpen(false)} />
    </div>
  );
}
