"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { WORKSPACE_NAV, type WorkspaceType } from "@/types/workspace";

export function WorkspaceNavigation({ workspace }: { workspace: WorkspaceType }) {
  const pathname = usePathname();
  return (
    <nav className="workspace-nav" aria-label={`${workspace} navigation`}>
      {WORKSPACE_NAV[workspace].map((item) => (
        <Link
          key={item.href}
          href={item.href}
          className={pathname === item.href ? "active" : ""}
        >
          {item.label}
        </Link>
      ))}
    </nav>
  );
}
