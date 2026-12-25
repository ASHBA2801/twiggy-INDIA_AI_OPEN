"use client";
import { useState } from "react";
import { GenieSidePanel } from "@/components/customer/genie-side-panel";
import { useGenie } from "@/providers/genie-provider";

/** Personal customer Genie is available in every account workspace. */
export function PortalPersonalGenie() {
  const [opened, setOpened] = useState(false);
  const { setPanelOpen } = useGenie();
  return <div>
    <button type="button" className="btn-secondary" onClick={() => { setOpened(true); setPanelOpen(true); }}>Open personal food Genie</button>
    {opened && <GenieSidePanel variant="docked" />}
  </div>;
}
