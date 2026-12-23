import type { Metadata } from "next";
import { AdminConsole } from "@/components/admin/admin-console";

export const metadata: Metadata = { title: "Admin console | Twiggy" };

export default function AdminPage() {
  return <AdminConsole />;
}
