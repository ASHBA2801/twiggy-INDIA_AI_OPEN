"use client";

import { useContext } from "react";
import { WorkspaceContext } from "@/providers/workspace-provider";

export function useWorkspace() {
  return useContext(WorkspaceContext);
}
