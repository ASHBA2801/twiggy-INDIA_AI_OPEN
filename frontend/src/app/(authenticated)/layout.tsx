import type { ReactNode } from "react";

/** Shared authenticated wrapper. Individual workspace layouts render their own shells. */
export default function AuthenticatedLayout({ children }: { children: ReactNode }) {
  return <>{children}</>;
}
