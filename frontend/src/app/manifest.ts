import type { MetadataRoute } from "next";

export default function manifest(): MetadataRoute.Manifest {
  return {
    name: "Twiggy — Fresh Food & Genie Assistant",
    short_name: "Twiggy",
    description:
      "Discover nearby kitchens, inspect every dish ingredient, order smoothly, and track deliveries live with Genie.",
    start_url: "/restaurants",
    scope: "/",
    display: "standalone",
    orientation: "portrait-primary",
    background_color: "#FAF8F4",
    theme_color: "#0D6B53",
    categories: ["food", "shopping", "lifestyle"],
    icons: [
      {
        src: "/icons/icon-192.png",
        sizes: "192x192",
        type: "image/png",
        purpose: "any",
      },
      {
        src: "/icons/icon-512.png",
        sizes: "512x512",
        type: "image/png",
        purpose: "any",
      },
      {
        src: "/icons/icon-maskable-512.png",
        sizes: "512x512",
        type: "image/png",
        purpose: "maskable",
      },
    ],
    shortcuts: [
      {
        name: "Nearby Restaurants",
        short_name: "Restaurants",
        url: "/restaurants",
      },
      {
        name: "Your Cart",
        short_name: "Cart",
        url: "/cart",
      },
      {
        name: "Track Orders",
        short_name: "Orders",
        url: "/orders",
      },
    ],
  };
}
