"use client";

import Link from "next/link";
import { ShieldCheckIcon } from "@/components/customer/icons";
import { useAdminAccess } from "@/hooks/use-admin-access";

export function AdminNavLink() {
  const { access } = useAdminAccess();
  if (access !== "allowed") return null;

  return (
    <Link href="/admin" className="header-icon-btn" title="Admin console" aria-label="Admin console">
      <ShieldCheckIcon size={19} />
    </Link>
  );
}
