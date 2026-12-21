import { PageShell } from "@/components/ui/page-shell";

export default function Page() {
  return (
    <PageShell
      title="Profile"
      description="Customer profile available to all account types."
      planned={["Addresses", "Dietary and allergen preferences", "Default budget"]}
    />
  );
}
