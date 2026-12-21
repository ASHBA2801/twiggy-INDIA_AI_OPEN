import type { ReactNode } from "react";
import Link from "next/link";
import { WorkspaceSwitcher } from "@/components/workspace/workspace-switcher";

/** Shared authenticated shell: common top bar + workspace switcher. Workspace layouts nest inside. */
export default function AuthenticatedLayout({ children }: { children: ReactNode }) {
  return (
    <>
      <header className="topbar">
        <Link href="/" className="brand">Twiggy</Link>
        <WorkspaceSwitcher />
      </header>
      {children}
    </>
  );
}
