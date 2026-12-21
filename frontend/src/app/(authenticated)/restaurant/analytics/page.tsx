import { PageShell } from "@/components/ui/page-shell";

export default function Page() {
  return (
    <PageShell
      title="Sales Analytics"
      description="Owner-only analytics."
      planned={["Sales reports"]}
    />
  );
}
