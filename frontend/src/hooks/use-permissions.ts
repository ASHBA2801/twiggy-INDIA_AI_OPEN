"use client";

import { useCallback } from "react";
import { useAuth } from "@/hooks/use-auth";
import type { RestaurantMembershipRole } from "@/types/auth";
import { hasPermission, type Permission } from "@/types/permissions";

/** UX-only permission hints. The backend enforces authorization. */
export function usePermissions() {
  const { user } = useAuth();
  const can = useCallback(
    (permission: Permission, restaurantRole?: RestaurantMembershipRole | null) =>
      !!user && hasPermission(user.accountType, permission, restaurantRole),
    [user],
  );
  return { can };
}
