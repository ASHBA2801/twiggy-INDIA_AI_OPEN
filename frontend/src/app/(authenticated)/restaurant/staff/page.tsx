import { PageShell } from "@/components/ui/page-shell";

export default function Page() {
  return (
    <PageShell
      title="Staff"
      description="Owner-only staff membership management."
      planned={["Invite handlers", "Deactivate memberships"]}
    />
  );
}
