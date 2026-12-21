"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { useAuth } from "@/hooks/use-auth";

export default function RestaurantDashboardRedirect() {
  const { user, isLoading } = useAuth();
  const router = useRouter();

  useEffect(() => {
    if (isLoading) return;
    if (!user) {
      router.replace("/login");
      return;
    }
    const isOwner = (user.restaurantMemberships ?? []).some((m) => m.role === "OWNER");
    router.replace(isOwner ? "/restaurant/owner" : "/restaurant/handler");
  }, [user, isLoading, router]);

  return (
    <div className="auth-stage">
      <p className="muted-copy">Opening your restaurant portal…</p>
    </div>
  );
}
