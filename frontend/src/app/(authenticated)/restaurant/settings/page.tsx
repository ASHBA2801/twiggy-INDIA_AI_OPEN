import { PageShell } from "@/components/ui/page-shell";

export default function Page() {
  return (
    <PageShell
      title="Restaurant Settings"
      description="Owner-only settings."
      planned={["Profile", "Opening hours"]}
    />
  );
}
