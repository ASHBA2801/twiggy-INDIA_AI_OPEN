import type { ReactNode } from "react";
import { WorkspaceGuard } from "@/components/workspace/workspace-guard";
import { WorkspaceNavigation } from "@/components/workspace/workspace-navigation";

export default function Layout({ children }: { children: ReactNode }) {
  return (
    <WorkspaceGuard requiredWorkspace="RESTAURANT">
      <div className="layout">
        <WorkspaceNavigation workspace="RESTAURANT" />
        <main className="content">{children}</main>
      </div>
    </WorkspaceGuard>
  );
}
