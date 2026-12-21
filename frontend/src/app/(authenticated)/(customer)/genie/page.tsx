import { PageShell } from "@/components/ui/page-shell";

export default function Page() {
  return (
    <PageShell
      title="Genie"
      description="AI assistant for ordering. Available to every account type in its own personal customer context."
      planned={["Conversational restaurant discovery", "Cart and order placement via MCP tools"]}
    />
  );
}
