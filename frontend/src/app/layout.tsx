import "./globals.css";
import type { Metadata, Viewport } from "next";
import type { ReactNode } from "react";
import { AuthProvider } from "@/providers/auth-provider";
import { WorkspaceProvider } from "@/providers/workspace-provider";
import { CartProvider } from "@/providers/cart-provider";
import { GenieProvider } from "@/providers/genie-provider";
import { PwaProvider } from "@/providers/pwa-provider";
import { SessionExpiryBanner } from "@/components/auth/session-expiry-banner";

export const metadata: Metadata = {
  title: "Twiggy — Fresh Food & Genie Assistant",
  description:
    "Discover nearby kitchens, inspect every ingredient, order effortlessly, and track deliveries live.",
  appleWebApp: {
    capable: true,
    statusBarStyle: "default",
    title: "Twiggy",
  },
  icons: {
    icon: [
      { url: "/icons/icon-192.png", sizes: "192x192", type: "image/png" },
      { url: "/icons/icon.svg", type: "image/svg+xml" },
    ],
    apple: [{ url: "/icons/apple-touch-icon.png", sizes: "180x180" }],
  },
};

export const viewport: Viewport = {
  themeColor: "#D13B1F",
  width: "device-width",
  initialScale: 1,
  viewportFit: "cover",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <head>
        <link rel="preconnect" href="https://fonts.googleapis.com" />
        <link rel="preconnect" href="https://fonts.gstatic.com" crossOrigin="anonymous" />
        <link
          href="https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;500;600&family=Plus+Jakarta+Sans:wght@400;500;600;700;800&display=swap"
          rel="stylesheet"
        />
      </head>
      <body>
        <AuthProvider>
          <WorkspaceProvider>
            <CartProvider>
              <GenieProvider>
                <PwaProvider>
                  <SessionExpiryBanner />
                  {children}
                </PwaProvider>
              </GenieProvider>
            </CartProvider>
          </WorkspaceProvider>
        </AuthProvider>
      </body>
    </html>
  );
}
