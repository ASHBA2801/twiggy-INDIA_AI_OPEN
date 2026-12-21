import { PageShell } from "@/components/ui/page-shell";

export default function Page() {
  return (
    <PageShell
      title="Menu Management"
      description="Menu, pricing and dish availability (owner vs handler permissions apply)."
      planned={["Menu items (owner)", "Pricing (owner)", "Dish availability (owner and handler)"]}
    />
  );
}
