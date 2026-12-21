import { PageShell } from "@/components/ui/page-shell";

export default function Page() {
  return (
    <PageShell
      title="Orders"
      description="Your personal order history and tracking."
      planned={["Order confirmation", "Tracking and cancellation", "Order history"]}
    />
  );
}
