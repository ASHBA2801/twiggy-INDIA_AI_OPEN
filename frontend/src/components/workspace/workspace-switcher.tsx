"use client";

import { useAuth } from "@/hooks/use-auth";
import { useWorkspace } from "@/hooks/use-workspace";
import { WORKSPACES } from "@/types/workspace";

/**
 * Reusable workspace switcher.
 * - CUSTOMER accounts: a static label, no controls.
 * - RESTAURANT / DELIVERY_PARTNER: switch only among the allowed workspaces.
 * Only lists workspaces the account may access, so the opposite one is never rendered.
 * Switching changes UI context only, never identity or account type.
 */
export function WorkspaceSwitcher() {
  const { user } = useAuth();
  const { activeWorkspace, allowedWorkspaces, switchWorkspace } = useWorkspace();

  if (!user) return null;

  if (allowedWorkspaces.length <= 1) {
    return <span className="workspace-label">{WORKSPACES.CUSTOMER.label}</span>;
  }

  return (
    <div className="workspace-switcher" role="tablist" aria-label="Workspace">
      {allowedWorkspaces.map((ws) => (
        <button
          key={ws}
          role="tab"
          aria-selected={ws === activeWorkspace}
          className={ws === activeWorkspace ? "active" : ""}
          onClick={() => switchWorkspace(ws)}
        >
          {WORKSPACES[ws].label}
        </button>
      ))}
    </div>
  );
}
