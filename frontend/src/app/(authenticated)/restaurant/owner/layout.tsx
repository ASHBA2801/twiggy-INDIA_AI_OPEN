import type { ReactNode } from "react";
import { OwnerPortalShell } from "@/components/restaurant/owner-portal-shell";

export default function OwnerLayout({ children }: { children: ReactNode }) {
  return <OwnerPortalShell>{children}</OwnerPortalShell>;
}
