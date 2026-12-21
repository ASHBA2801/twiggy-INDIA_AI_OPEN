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
    else setActive("CUSTOMER");
  }, [user, allowedWorkspaces]);

  // Keep the active workspace in sync with the current route (if authorized).
  useEffect(() => {
    const fromPath: WorkspaceType | null = pathname.startsWith("/restaurant")
      ? "RESTAURANT"
      : pathname.startsWith("/delivery")
        ? "DELIVERY"
        : null;
    if (fromPath && allowedWorkspaces.includes(fromPath)) setActive(fromPath);
  }, [pathname, allowedWorkspaces]);

  const switchWorkspace = useCallback(
    (target: WorkspaceType) => {
      if (!user || !allowedWorkspaces.includes(target)) return false;
      setActive(target);
      window.localStorage.setItem(storageKey(user.id), target);
      router.push(WORKSPACES[target].defaultRoute);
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
