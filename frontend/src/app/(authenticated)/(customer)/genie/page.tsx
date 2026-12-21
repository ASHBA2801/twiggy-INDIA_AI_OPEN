import { GenieSidePanel } from "@/components/customer/genie-side-panel";

export default function GeniePage() {
  return (
    <div className="page-container">
      <div className="page-head">
        <div>
          <h1>Genie Assistant</h1>
          <p className="muted-copy" style={{ marginTop: 4, fontSize: 14 }}>
            Discover dishes, check exact ingredients, manage your cart, and track orders conversationally.
          </p>
        </div>
      </div>
      <GenieSidePanel variant="page" />
    </div>
  );
}
