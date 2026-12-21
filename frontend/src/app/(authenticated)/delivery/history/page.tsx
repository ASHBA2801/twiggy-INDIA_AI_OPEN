import { PageShell } from "@/components/ui/page-shell";

export default function Page() {
  return (
    <PageShell
      title="Delivery History"
      description="Your completed deliveries."
      planned={["Past deliveries"]}
    />
  );
}
