import type { ReactNode } from "react";
import { WorkspaceGuard } from "@/components/workspace/workspace-guard";

export default function Layout({ children }: { children: ReactNode }) {
  return <WorkspaceGuard requiredWorkspace="RESTAURANT">{children}</WorkspaceGuard>;
}
