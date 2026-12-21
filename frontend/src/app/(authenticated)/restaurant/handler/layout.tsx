import type { ReactNode } from "react";
import { HandlerPortalShell } from "@/components/restaurant/handler-portal-shell";

export default function HandlerLayout({ children }: { children: ReactNode }) {
  return <HandlerPortalShell>{children}</HandlerPortalShell>;
}
