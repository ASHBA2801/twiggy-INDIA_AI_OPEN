"use client";

import { useAuth } from "@/hooks/use-auth";
import { useWorkspace } from "@/hooks/use-workspace";
import { type WorkspaceType } from "@/types/workspace";

/**
 * Reusable role-aware workspace switcher.
 * - CUSTOMER accounts: renders nothing (zero visibility of other roles or workspace concepts).
 * - RESTAURANT (Owner / Handler) and DELIVERY_PARTNER accounts: renders the toggle on both
 *   their portal pages AND Customer pages so they can switch seamlessly without re-logging in.
 */
export function WorkspaceSwitcher() {
  const { user } = useAuth();
  const { activeWorkspace, allowedWorkspaces, switchWorkspace } = useWorkspace();

  if (
    !user ||
    user.accountType === "CUSTOMER" ||
    user.accountType === "RESTAURANT" ||
    allowedWorkspaces.length <= 1
  ) {
    return null;
  }

  const isRestaurantOwner = (user.restaurantMemberships ?? []).some(
    (m) => m.role === "OWNER",
  );

  const labelFor = (ws: WorkspaceType): string => {
    if (ws === "CUSTOMER") return "Customer";
    if (ws === "RESTAURANT") return isRestaurantOwner ? "Owner Portal" : "Handler Portal";
    return "Delivery Partner";
  };

  return (
    <div
      className="workspace-switcher"
      role="tablist"
      aria-label="Workspace"
      data-testid="workspace-switcher"
    >
      {allowedWorkspaces.map((ws) => (
        <button
          key={ws}
          type="button"
          role="tab"
          data-testid={`workspace-tab-${ws}`}
          aria-selected={ws === activeWorkspace}
          className={ws === activeWorkspace ? "active" : ""}
          onClick={() => switchWorkspace(ws)}
        >
          {labelFor(ws)}
        </button>
      ))}
    </div>
  );
}
