"use client";

import { MessageSquareIcon, SparkleIcon } from "@/components/customer/icons";

export interface GenieFabProps {
  open: boolean;
  onClick: () => void;
  label?: string;
  testId?: string;
  hasMobileCartBar?: boolean;
}

export function GenieFab({
  open,
  onClick,
  label = "Open Genie assistant",
  testId,
  hasMobileCartBar = false,
}: GenieFabProps) {
  if (open) {
    return null;
  }

  return (
    <button
      type="button"
      className={`genie-fab${hasMobileCartBar ? " has-cart-bar" : ""} no-print`}
      onClick={onClick}
      aria-label={label}
      title={label}
      aria-expanded={open}
      data-testid={testId}
    >
      <MessageSquareIcon size={24} />
      <span className="genie-fab-sparkle" aria-hidden="true">
        <SparkleIcon size={11} />
      </span>
    </button>
  );
}
