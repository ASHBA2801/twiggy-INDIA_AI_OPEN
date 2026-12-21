"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { ApiError, apiFetch } from "@/lib/api";
import { useAuth } from "@/hooks/use-auth";
import type { CartState, CustomerAddress } from "@/types/customer";

const EMPTY_CART: CartState = {
  restaurant_id: null,
  restaurant_name: null,
  restaurant_locality: null,
  items: [],
  item_count: 0,
  coupon_code: null,
  coupon_error: null,
  tip_amount: 0,
  opt_out_cutlery: false,
  cooking_instructions: "",
  bill: {
    item_total: 0,
    delivery_fee: 0,
    platform_fee: 0,
    tax_amount: 0,
    discount_amount: 0,
    tip_amount: 0,
    grand_total: 0,
  },
};

export interface CartContextValue {
  cart: CartState;
  addresses: CustomerAddress[];
  selectedAddress: CustomerAddress | null;
  selectAddress: (addressId: string) => void;
  refreshCart: () => Promise<void>;
  refreshAddresses: () => Promise<void>;
  setItemQuantity: (
    menuItemId: string,
    quantity: number,
    replaceRestaurant?: boolean,
    allergenNote?: string,
  ) => Promise<{ conflict?: boolean; error?: string }>;
  setItemAllergenNote: (
    menuItemId: string,
    allergenNote: string,
  ) => Promise<{ error?: string }>;
  updateCartMeta: (patch: {
    coupon_code?: string;
    tip_amount?: number;
    opt_out_cutlery?: boolean;
    cooking_instructions?: string;
  }) => Promise<void>;
  clearCart: () => Promise<void>;
  getItemQuantity: (menuItemId: string) => number;
  toast: string | null;
  showToast: (message: string) => void;
}

const CartContext = createContext<CartContextValue>({
  cart: EMPTY_CART,
  addresses: [],
  selectedAddress: null,
  selectAddress: () => {},
  refreshCart: async () => {},
  refreshAddresses: async () => {},
  setItemQuantity: async () => ({}),
  setItemAllergenNote: async () => ({}),
  updateCartMeta: async () => {},
  clearCart: async () => {},
  getItemQuantity: () => 0,
  toast: null,
  showToast: () => {},
});

export function CartProvider({ children }: { children: ReactNode }) {
  const { isAuthenticated, token } = useAuth();
  const [cart, setCart] = useState<CartState>(EMPTY_CART);
  const [addresses, setAddresses] = useState<CustomerAddress[]>([]);
  const [selectedAddressId, setSelectedAddressId] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);

  const showToast = useCallback((message: string) => {
    setToast(message);
    window.setTimeout(() => {
      setToast((prev) => (prev === message ? null : prev));
    }, 2600);
  }, []);

  const refreshCart = useCallback(async () => {
    if (!token) {
      setCart(EMPTY_CART);
      return;
    }
    try {
      const data = await apiFetch<CartState>("/api/customer/cart", { token });
      setCart(data);
    } catch {
      // Keep prior state silently on transient network issues
    }
  }, [token]);

  const refreshAddresses = useCallback(async () => {
    if (!token) {
      setAddresses([]);
      setSelectedAddressId(null);
      return;
    }
    try {
      const list = await apiFetch<CustomerAddress[]>("/api/customer/addresses", { token });
      setAddresses(list);
      setSelectedAddressId((prev) => {
        if (prev && list.some((a) => a.id === prev)) return prev;
        return list.find((a) => a.is_default)?.id ?? list[0]?.id ?? null;
      });
    } catch {
      // Ignore transient errors
    }
  }, [token]);

  useEffect(() => {
    if (isAuthenticated && token) {
      void refreshCart();
      void refreshAddresses();
    } else {
      setCart(EMPTY_CART);
      setAddresses([]);
      setSelectedAddressId(null);
    }
  }, [isAuthenticated, token, refreshCart, refreshAddresses]);

  const setItemQuantity = useCallback(
    async (
      menuItemId: string,
      quantity: number,
      replaceRestaurant = false,
      allergenNote?: string,
    ) => {
      if (!token) return { error: "Please sign in to manage your cart." };
      try {
        const body: Record<string, unknown> = {
          menu_item_id: menuItemId,
          quantity: Math.max(0, quantity),
          replace_restaurant: replaceRestaurant,
        };
        if (allergenNote !== undefined) {
          body.allergen_note = allergenNote;
        }
        const next = await apiFetch<CartState>("/api/customer/cart/items", {
          method: "PUT",
          token,
          body: JSON.stringify(body),
        });
        setCart(next);
        return {};
      } catch (err) {
        if (err instanceof ApiError && err.status === 409) {
          return { conflict: true, error: err.message };
        }
        return { error: err instanceof Error ? err.message : "Could not update cart." };
      }
    },
    [token],
  );

  const setItemAllergenNote = useCallback(
    async (menuItemId: string, allergenNote: string) => {
      if (!token) return { error: "Please sign in to manage your cart." };
      try {
        const next = await apiFetch<CartState>(
          `/api/customer/cart/items/${encodeURIComponent(menuItemId)}/allergen`,
          {
            method: "PATCH",
            token,
            body: JSON.stringify({ allergen_note: allergenNote }),
          },
        );
        setCart(next);
        return {};
      } catch (err) {
        return {
          error:
            err instanceof Error
              ? err.message
              : "Could not save allergen details.",
        };
      }
    },
    [token],
  );

  const updateCartMeta = useCallback(
    async (patch: {
      coupon_code?: string;
      tip_amount?: number;
      opt_out_cutlery?: boolean;
      cooking_instructions?: string;
    }) => {
      if (!token) return;
      const next = await apiFetch<CartState>("/api/customer/cart/meta", {
        method: "PATCH",
        token,
        body: JSON.stringify(patch),
      });
      setCart(next);
    },
    [token],
  );

  const clearCart = useCallback(async () => {
    if (!token) return;
    const next = await apiFetch<CartState>("/api/customer/cart", {
      method: "DELETE",
      token,
    });
    setCart(next);
  }, [token]);

  const getItemQuantity = useCallback(
    (menuItemId: string) =>
      cart.items.find((i) => i.menu_item_id === menuItemId)?.quantity ?? 0,
    [cart.items],
  );

  const selectedAddress = useMemo(
    () =>
      addresses.find((a) => a.id === selectedAddressId) ??
      addresses.find((a) => a.is_default) ??
      addresses[0] ??
      null,
    [addresses, selectedAddressId],
  );

  const value = useMemo<CartContextValue>(
    () => ({
      cart,
      addresses,
      selectedAddress,
      selectAddress: setSelectedAddressId,
      refreshCart,
      refreshAddresses,
      setItemQuantity,
      setItemAllergenNote,
      updateCartMeta,
      clearCart,
      getItemQuantity,
      toast,
      showToast,
    }),
    [
      cart,
      addresses,
      selectedAddress,
      refreshCart,
      refreshAddresses,
      setItemQuantity,
      setItemAllergenNote,
      updateCartMeta,
      clearCart,
      getItemQuantity,
      toast,
      showToast,
    ],
  );

  return <CartContext.Provider value={value}>{children}</CartContext.Provider>;
}

export function useCart() {
  return useContext(CartContext);
}
