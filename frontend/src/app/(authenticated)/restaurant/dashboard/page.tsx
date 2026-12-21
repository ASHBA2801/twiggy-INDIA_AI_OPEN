import { PageShell } from "@/components/ui/page-shell";

export default function Page() {
  return (
    <PageShell
      title="Restaurant Dashboard"
      description="Operational overview for restaurants where you hold a membership."
      planned={["Incoming orders summary", "Open/close controls"]}
    />
  );
}
