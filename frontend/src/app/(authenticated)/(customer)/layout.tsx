import type { ReactNode } from "react";
import { WorkspaceGuard } from "@/components/workspace/workspace-guard";
import { CustomerShell } from "@/components/customer/customer-shell";

export default function Layout({ children }: { children: ReactNode }) {
  return (
    <WorkspaceGuard requiredWorkspace="CUSTOMER">
      <CustomerShell>{children}</CustomerShell>
    </WorkspaceGuard>
  );
}
