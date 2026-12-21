"use client";

import { useAuth } from "@/hooks/use-auth";
import { useWorkspace } from "@/hooks/use-workspace";
import { WORKSPACES } from "@/types/workspace";

/**
 * Reusable workspace switcher.
 * - CUSTOMER accounts: renders nothing (zero visibility of other roles or workspace concepts).
 * - Multi-workspace accounts: switches only among allowed workspaces.
 */
export function WorkspaceSwitcher() {
  const { user } = useAuth();
  const { activeWorkspace, allowedWorkspaces, switchWorkspace } = useWorkspace();

  if (!user || allowedWorkspaces.length <= 1) {
    return null;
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
