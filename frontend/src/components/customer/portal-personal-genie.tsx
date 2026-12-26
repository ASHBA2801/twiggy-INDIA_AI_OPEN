"use client";
import { useState } from "react";
import { GenieFab } from "@/components/common/genie-fab";
import { GenieSidePanel } from "@/components/customer/genie-side-panel";
import { useGenie } from "@/providers/genie-provider";

/** Personal customer Genie is available in every account workspace. */
export function PortalPersonalGenie() {
  const [opened, setOpened] = useState(false);
  const { isPanelOpen, setPanelOpen } = useGenie();
  return (
    <>
      <GenieFab
        open={opened && isPanelOpen}
        onClick={() => {
          setOpened(true);
          setPanelOpen(true);
        }}
        label="Open personal food Genie"
        testId="delivery-genie-toggle"
      />
      {opened && <GenieSidePanel variant="docked" />}
    </>
  );
}
