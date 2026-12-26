import type { Metadata } from "next";
import { AdminConsole } from "@/components/admin/admin-console";

export const metadata: Metadata = { title: "Admin order tracking | Twiggy" };

export default function AdminOrdersPage() {
  return <AdminConsole initialSection="order-tracking" standaloneOrders />;
}
