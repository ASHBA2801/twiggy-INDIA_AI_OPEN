import { PageShell } from "@/components/ui/page-shell";

export default function Page() {
  return (
    <PageShell
      title="Restaurants"
      description="Restaurant discovery and menu browsing."
      planned={["Search restaurants", "Browse menus"]}
    />
  );
}
