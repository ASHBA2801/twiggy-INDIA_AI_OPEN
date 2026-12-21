import { PageShell } from "@/components/ui/page-shell";

export default function Page() {
  return (
    <PageShell
      title="Delivery Dashboard"
      description="Delivery partner overview."
      planned={["Online/offline availability", "Current assignments"]}
    />
  );
}
