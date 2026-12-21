import type { ReactNode } from "react";
import Link from "next/link";
import { WorkspaceGuard } from "@/components/workspace/workspace-guard";
import { WorkspaceNavigation } from "@/components/workspace/workspace-navigation";
import { WorkspaceSwitcher } from "@/components/workspace/workspace-switcher";

export default function Layout({ children }: { children: ReactNode }) {
  return (
    <WorkspaceGuard requiredWorkspace="RESTAURANT">
      <header className="topbar">
        <Link href="/restaurant/dashboard" className="brand">Twiggy</Link>
        <WorkspaceSwitcher />
      </header>
      <div className="layout">
        <WorkspaceNavigation workspace="RESTAURANT" />
        <main className="content">{children}</main>
      </div>
    </WorkspaceGuard>
  );
}
