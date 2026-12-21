import { PageShell } from "@/components/ui/page-shell";

export default function Page() {
  return (
    <PageShell
      title="Assignments"
      description="Only your own authorized assignments will be shown."
      planned={["Accept assignment", "Pickup information"]}
    />
  );
}
