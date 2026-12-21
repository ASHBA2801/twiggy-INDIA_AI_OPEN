import type { ReactNode } from "react";
import Link from "next/link";
import { WorkspaceGuard } from "@/components/workspace/workspace-guard";
import { WorkspaceNavigation } from "@/components/workspace/workspace-navigation";
import { WorkspaceSwitcher } from "@/components/workspace/workspace-switcher";

export default function Layout({ children }: { children: ReactNode }) {
  return (
    <WorkspaceGuard requiredWorkspace="DELIVERY">
      <header className="topbar">
        <Link href="/delivery/dashboard" className="brand">Twiggy</Link>
        <WorkspaceSwitcher />
      </header>
      <div className="layout">
        <WorkspaceNavigation workspace="DELIVERY" />
        <main className="content">{children}</main>
      </div>
    </WorkspaceGuard>
  );
}
