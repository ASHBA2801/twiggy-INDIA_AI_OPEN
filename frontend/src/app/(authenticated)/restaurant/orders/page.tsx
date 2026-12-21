import { PageShell } from "@/components/ui/page-shell";

export default function Page() {
  return (
    <PageShell
      title="Restaurant Orders"
      description="Incoming order management."
      planned={["Accept or reject orders", "Preparation status updates", "Order history"]}
    />
  );
}
