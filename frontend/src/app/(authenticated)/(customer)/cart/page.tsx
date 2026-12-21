import { PageShell } from "@/components/ui/page-shell";

export default function Page() {
  return (
    <PageShell
      title="Cart"
      description="Your personal cart. Preserved across workspace switches."
      planned={["Add and remove items", "Preview order"]}
    />
  );
}
