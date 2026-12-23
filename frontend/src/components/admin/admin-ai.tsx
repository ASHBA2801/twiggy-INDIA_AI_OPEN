"use client";

import { useRef, useState, type FormEvent } from "react";
import { SparkleIcon } from "@/components/customer/icons";
import type { AdminAgent, AdminProvider, AdminProviders } from "@/types/admin";
import {
  ActionDialog, AdminDialog, Badge, RequestError, adminMutation, formatDate, useAdminResource,
} from "./admin-ui";
import styles from "./admin.module.css";

const PROVIDER_LABELS = {
  gemini: "Gemini",
  openrouter: "OpenRouter",
  anthropic: "Anthropic",
  openai: "OpenAI",
};

const AGENT_INFO = {
  genie: { label: "Genie", description: "Customer chat and recommendations, including the local fallback." },
  mcp: { label: "Built-in MCP agent", description: "Agent chat inside Twiggy. External MCP connections stay available." },
};

const KEY_SOURCES = {
  environment: "Environment source",
  managed: "Managed key",
  removed: "Key removed",
};

type ProviderAction = {
  type: "provider" | "key" | "remove" | "reset";
  provider: AdminProvider;
};

function ProviderKeyDialog({ token, provider, onClose, onSaved }: {
  token: string;
  provider: AdminProvider;
  onClose: () => void;
  onSaved: (message: string) => void;
}) {
  const field = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const label = PROVIDER_LABELS[provider.provider];
  const replacing = provider.configured;
  const title = replacing ? `Replace ${label} API key` : `Set ${label} API key`;

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy || !field.current) return;
    const apiKey = field.current.value.trim();
    field.current.value = "";
    if (!apiKey) {
      setError("Enter an API key.");
      return;
    }

    setError("");
    setBusy(true);
    try {
      await adminMutation<AdminProvider>(token, `/ai/providers/${provider.provider}/key`, "PUT", {
        api_key: apiKey,
      });
      onSaved(`${label} API key saved.`);
    } catch {
      setError("The key could not be saved. Enter it again to retry.");
      setBusy(false);
    }
  }

  return (
    <AdminDialog title={title} onClose={onClose} busy={busy}>
      <p>{replacing
        ? "Saving this key will replace the credential currently used for this provider."
        : "The saved key is used for future requests to this provider."}</p>
      <form className={styles.form} onSubmit={(event) => void submit(event)} autoComplete="off">
        <label>New API key
          <input ref={field} type="password" autoComplete="off" autoCapitalize="none" spellCheck={false}
            required maxLength={4096} disabled={busy} />
        </label>
        {error && <p className={styles.error} role="alert">{error}</p>}
        <div className={styles.dialogActions}>
          <button type="button" className={styles.secondary} onClick={onClose} disabled={busy}>Cancel</button>
          <button type="submit" className={styles.primary} disabled={busy}>
            {busy ? "Saving…" : replacing ? "Replace key" : "Save key"}
          </button>
        </div>
      </form>
    </AdminDialog>
  );
}

export function AdminAi({ token }: { token: string }) {
  const agents = useAdminResource<{ agents: AdminAgent[] }>(token, "/ai/agents");
  const providers = useAdminResource<AdminProviders>(token, "/ai/providers");
  const [agentAction, setAgentAction] = useState<AdminAgent | null>(null);
  const [providerAction, setProviderAction] = useState<ProviderAction | null>(null);
  const [notice, setNotice] = useState("");

  function providerSaved(message: string) {
    setProviderAction(null);
    setNotice(message);
    providers.reload();
  }

  function renderProviderAction(action: ProviderAction) {
    const provider = action.provider;
    const label = PROVIDER_LABELS[provider.provider];
    const base = `/ai/providers/${provider.provider}`;
    const close = () => setProviderAction(null);

    if (action.type === "key") return (
      <ProviderKeyDialog token={token} provider={provider} onClose={close} onSaved={providerSaved} />
    );

    if (action.type === "remove") return (
      <ActionDialog title={`Remove ${label} API key?`}
        description={`Remove the managed credential and block environment fallback for ${label}. Requests that require this provider will stop using it.`}
        action="Remove key" danger onClose={close} failure="The key could not be removed. Try again."
        onConfirm={async () => {
          await adminMutation<AdminProvider>(token, `${base}/key`, "DELETE");
          providerSaved(`${label} API key removed.`);
        }} />
    );

    if (action.type === "reset") return (
      <ActionDialog title={`Restore environment source for ${label}?`}
        description="This clears any managed key or removal setting. The provider will use the environment credential when one is configured."
        action="Restore environment source" danger onClose={close} failure="The environment source could not be restored. Try again."
        onConfirm={async () => {
          await adminMutation<AdminProvider>(token, `${base}/key/reset`, "POST");
          providerSaved(`${label} now uses the environment source.`);
        }} />
    );

    const verb = provider.enabled ? "Disable" : "Enable";
    return (
      <ActionDialog title={`${verb} ${label}?`}
        description={provider.enabled
          ? `${label} will be skipped for new requests from Twiggy agents.`
          : `Twiggy agents can use ${label} when it has a configured key.`}
        action={`${verb} provider`} danger={provider.enabled} onClose={close}
        failure="The provider could not be updated. Try again."
        onConfirm={async () => {
          await adminMutation<AdminProvider>(token, base, "PATCH", { enabled: !provider.enabled });
          providerSaved(`${label} was ${provider.enabled ? "disabled" : "enabled"}.`);
        }} />
    );
  }

  return (
    <section className={styles.section} aria-labelledby="ai-heading">
      <div className={styles.sectionHeading}>
        <div><h2 id="ai-heading">AI settings</h2><p>Manage agent availability, providers, and API credentials.</p></div>
      </div>
      {notice && <p role="status" className={styles.notice}>{notice}</p>}
      <section className={styles.subsection} aria-labelledby="agents-heading">
        <h3 id="agents-heading">Agents</h3>
        {agents.failed && <RequestError message="Agent settings could not be loaded." retry={agents.reload} />}
        {agents.pending && !agents.data && <p className={styles.empty} role="status">Loading agents…</p>}
        {agents.data && <div className={styles.surface} aria-busy={agents.pending}>
          <ul className={styles.recordList}>
            {agents.data.agents.map((agent) => {
              const { label, description } = AGENT_INFO[agent.agent];
              return <li key={agent.agent} className={styles.record}>
                <div className={styles.recordHeading}>
                  <div><h4>{label}</h4><p className={styles.muted}>{description}</p></div>
                  <Badge tone={agent.enabled ? "brand" : "neutral"}>{agent.enabled ? "Enabled" : "Disabled"}</Badge>
                </div>
                <div className={styles.recordHeading}>
                  {agent.updated_at ? <time className={styles.muted} dateTime={agent.updated_at}>Updated {formatDate(agent.updated_at)}</time> : <span />}
                  <button type="button" className={styles.secondary} disabled={agents.pending}
                    aria-label={`${agent.enabled ? "Disable" : "Enable"} ${label}`}
                    onClick={() => setAgentAction(agent)}>{agent.enabled ? "Disable" : "Enable"}</button>
                </div>
              </li>;
            })}
          </ul>
        </div>}
      </section>
      <section className={styles.subsection} aria-labelledby="providers-heading">
        <h3 id="providers-heading">Providers</h3>
        {providers.failed && <RequestError message="Provider settings could not be loaded." retry={providers.reload} />}
        {providers.pending && !providers.data && <p className={styles.empty} role="status">Loading providers…</p>}
        {providers.data && !providers.data.key_management_available && (
          <p className={styles.notice}>Managed API keys are unavailable on this deployment.</p>
        )}
        <div className={styles.providerGrid} aria-busy={providers.pending}>
          {providers.data?.providers.map((provider) => {
            const label = PROVIDER_LABELS[provider.provider];
            return (
              <article className={styles.card} key={provider.provider}>
                <div className={styles.recordHeading}>
                  <h4 className={styles.providerName}><SparkleIcon size={17} /> {label}</h4>
                  <Badge tone={provider.enabled ? "brand" : "neutral"}>{provider.enabled ? "Enabled" : "Disabled"}</Badge>
                </div>
                <dl className={styles.metrics}>
                  <div><dt>Credential</dt><dd>{provider.configured ? "Configured" : "Unavailable"}</dd></div>
                  <div><dt>Key source</dt><dd>{KEY_SOURCES[provider.key_source]}</dd></div>
                  <div><dt>Agents</dt><dd>{provider.agents.map((agent) => AGENT_INFO[agent].label).join(", ") || "—"}</dd></div>
                </dl>
                <div className={styles.actions}>
                  <button type="button" className={styles.secondary} disabled={providers.pending}
                    aria-label={`${provider.enabled ? "Disable" : "Enable"} ${label}`}
                    onClick={() => setProviderAction({ type: "provider", provider })}>{provider.enabled ? "Disable" : "Enable"}</button>
                  {providers.data?.key_management_available && (
                    <>
                      <button type="button" className={styles.secondary} disabled={providers.pending}
                        aria-label={`${provider.configured ? "Replace" : "Set"} ${label} API key`}
                        onClick={() => setProviderAction({ type: "key", provider })}>{provider.configured ? "Replace key" : "Set key"}</button>
                      {provider.key_source !== "removed" && (
                        <button type="button" className={styles.dangerLink} disabled={providers.pending}
                          aria-label={`Remove ${label} API key`} onClick={() => setProviderAction({ type: "remove", provider })}>Remove key</button>
                      )}
                      {provider.key_source !== "environment" && (
                        <button type="button" className={styles.secondary} disabled={providers.pending}
                          aria-label={`Restore environment source for ${label}`}
                          onClick={() => setProviderAction({ type: "reset", provider })}>Use environment key</button>
                      )}
                    </>
                  )}
                </div>
              </article>
            );
          })}
        </div>
      </section>
      {providerAction && renderProviderAction(providerAction)}
      {agentAction && (
        <ActionDialog title={`${agentAction.enabled ? "Disable" : "Enable"} ${AGENT_INFO[agentAction.agent].label}?`}
          description={AGENT_INFO[agentAction.agent].description}
          action={agentAction.enabled ? "Disable agent" : "Enable agent"} danger={agentAction.enabled}
          onClose={() => setAgentAction(null)} failure="The agent could not be updated. Try again."
          onConfirm={async () => {
            const updated = await adminMutation<AdminAgent>(token, `/ai/agents/${agentAction.agent}`, "PATCH", {
              enabled: !agentAction.enabled,
            });
            setAgentAction(null);
            setNotice(`${AGENT_INFO[updated.agent].label} was ${updated.enabled ? "enabled" : "disabled"}.`);
            agents.reload();
          }} />
      )}
    </section>
  );
}
