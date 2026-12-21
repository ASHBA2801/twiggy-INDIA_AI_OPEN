import type { ReactNode } from "react";
import { DeliveryPortalShell } from "@/components/delivery/delivery-portal-shell";

export default function Layout({ children }: { children: ReactNode }) {
  return <DeliveryPortalShell>{children}</DeliveryPortalShell>;
}
