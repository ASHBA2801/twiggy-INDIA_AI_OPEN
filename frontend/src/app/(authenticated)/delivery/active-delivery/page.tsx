import { PageShell } from "@/components/ui/page-shell";

export default function Page() {
  return (
    <PageShell
      title="Active Delivery"
      description="Current delivery in progress."
      planned={["Pickup confirmation", "Status updates", "Completion"]}
    />
  );
}
