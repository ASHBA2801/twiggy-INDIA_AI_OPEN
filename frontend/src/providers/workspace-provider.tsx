"use client";

import { createContext, useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import { usePathname, useRouter } from "next/navigation";
import { useAuth } from "@/hooks/use-auth";
import { getAllowedWorkspaces } from "@/types/permissions";
import { WORKSPACES, type WorkspaceType } from "@/types/workspace";

export interface WorkspaceContextValue {
  activeWorkspace: WorkspaceType;
  allowedWorkspaces: readonly WorkspaceType[];
  /** Returns false (and does nothing) if the target is not allowed for this account. */
  switchWorkspace: (target: WorkspaceType) => boolean;
}

export const WorkspaceContext = createContext<WorkspaceContextValue>({
  activeWorkspace: "CUSTOMER",
  allowedWorkspaces: [],
  switchWorkspace: () => false,
});

const storageKey = (userId: string) => `twiggy:last_workspace:${userId}`;

/**
 * Workspace is a UI preference only. Switching never touches the session, identity,
 * account type, cart, conversations or orders. The backend re-validates every request.
 */
export function WorkspaceProvider({ children }: { children: ReactNode }) {
  const { user } = useAuth();
  const router = useRouter();
  const pathname = usePathname();
  const [activeWorkspace, setActive] = useState<WorkspaceType>("CUSTOMER");

  const allowedWorkspaces = useMemo(
    () => (user ? getAllowedWorkspaces(user.accountType) : []),
    [user],
  );

  // Restore the last selected workspace, only if still authorized.
  useEffect(() => {
    if (!user) return;
    const stored = window.localStorage.getItem(storageKey(user.id)) as WorkspaceType | null;
    if (stored && allowedWorkspaces.includes(stored)) setActive(stored);
    else setActive(allowedWorkspaces[0] ?? "CUSTOMER");
  }, [user, allowedWorkspaces]);

  // Keep the active workspace in sync with the current route (if authorized).
  useEffect(() => {
    const isRestaurantPath =
      pathname === "/restaurant" || pathname.startsWith("/restaurant/");
    const isDeliveryPath =
      pathname === "/delivery" || pathname.startsWith("/delivery/");
    const isSupportAgentPath =
      pathname === "/support-agent" || pathname.startsWith("/support-agent/");
    const isSupportManagerPath =
      pathname === "/support-manager" || pathname.startsWith("/support-manager/");
    const isCustomerPath =
      pathname === "/restaurants" ||
      pathname.startsWith("/restaurants/") ||
      pathname === "/orders" ||
      pathname.startsWith("/orders/") ||
      pathname === "/cart" ||
      pathname === "/profile" ||
      pathname === "/support" ||
      pathname === "/genie";

    const fromPath: WorkspaceType | null = isRestaurantPath
      ? "RESTAURANT"
      : isDeliveryPath
        ? "DELIVERY"
        : isSupportAgentPath
          ? "SUPPORT_AGENT"
          : isSupportManagerPath
            ? "SUPPORT_MANAGER"
            : isCustomerPath
              ? "CUSTOMER"
              : null;
    if (fromPath && allowedWorkspaces.includes(fromPath)) setActive(fromPath);
  }, [pathname, allowedWorkspaces]);

  const switchWorkspace = useCallback(
    (target: WorkspaceType) => {
      if (!user || !allowedWorkspaces.includes(target)) return false;
      setActive(target);
      window.localStorage.setItem(storageKey(user.id), target);

      let destination = WORKSPACES[target].defaultRoute;
      if (target === "RESTAURANT") {
        const isOwner = (user.restaurantMemberships ?? []).some(
          (m) => m.role === "OWNER",
        );
        destination = isOwner ? "/restaurant/owner" : "/restaurant/handler";
      }
      router.push(destination);
      return true;
    },
    [user, allowedWorkspaces, router],
  );

  const value = useMemo(
    () => ({ activeWorkspace, allowedWorkspaces, switchWorkspace }),
    [activeWorkspace, allowedWorkspaces, switchWorkspace],
  );
  return <WorkspaceContext.Provider value={value}>{children}</WorkspaceContext.Provider>;
}
