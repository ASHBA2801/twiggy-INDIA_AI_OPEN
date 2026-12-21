# Twiggy — Visual Design System (`DESIGN.md`)

> Crafted to avoid generic "AI slop" (no Inter-only defaults, no purple/blue gradients, no cards-inside-cards clutter) and intentionally distinct from Swiggy Orange (`#FC8019`) and Zomato Red (`#E23744`).

## Color Palette — Botanical Herb Emerald & Warm Oat Paper

All tokens are defined in `frontend/src/app/globals.css` using OKLCH values with hex fallbacks.

| Token | Value (OKLCH / Hex) | Usage |
|---|---|---|
| `--bg` | `oklch(0.985 0.006 85)` (`#FAF8F4`) | Warm oat paper application background |
| `--bg-subtle` | `oklch(0.962 0.010 85)` (`#F2EFE9`) | Chips, subtle surfaces, side-panel wells, secondary buttons |
| `--card` | `#FFFFFF` | Elevated restaurant cards, food cards, cart bill card, modals |
| `--fg` | `oklch(0.20 0.015 65)` (`#191815`) | Primary ink / headings |
| `--muted` | `oklch(0.46 0.015 65)` (`#635E56`) | Secondary copy, subtitles, metadata |
| `--border` | `oklch(0.90 0.010 85)` (`#E5E0D5`) | Hairline structural borders |
| `--brand` | `oklch(0.47 0.115 162)` (`#0D6B53`) | Primary CTAs, active nav, brand wordmark, Genie accents |
| `--brand-strong` | `#08523F` | Hover/active state for primary CTAs |
| `--brand-soft` | `#E5F4EE` | Selected chips, active tabs, subtle Genie tint |
| `--accent` | `oklch(0.68 0.145 70)` (`#C8741A`) | Warm saffron-amber for ratings, offers, bestseller highlights |
| `--accent-soft` | `#FDF3E3` | Offer pill background |
| `--veg` | `#18794E` | Indian FSSAI vegetarian mark (square + circle) |
| `--non-veg` | `#B4342A` | Indian FSSAI non-vegetarian mark (square + triangle) |
| `--danger` | `#B42318` | Cancellation / validation errors / allergen warnings |
| `--danger-soft` | `#FEF3F2` | Allergen chip & destructive notice fill |

## Typography
- **Display & UI (`--font-sans`):** `Plus Jakarta Sans` (weights 400, 500, 600, 700, 800) via `next/font/google`.
- **Tabular Numerals & Technical Data (`--font-mono`):** `JetBrains Mono` (weights 400, 500, 600) with `font-variant-numeric: tabular-nums` on **every** price, rating, distance, ETA, macro, and bill row.

## Layout & Responsive PWA Architecture
- **Desktop / Laptop (`>= 1024px`):**
  - Sticky top header (`64px`): Brand mark, Delivery Address pill, Global search bar, Navigation (`Restaurants`, `Orders`, `Cart` with count, `Profile`), PWA Install button (when available), and `Genie` panel toggle.
  - Two-column body: Scrollable customer workspace canvas (`flex: 1`, max readable inner width) + docked, collapsible **Genie AI Chat Side Panel** (`380px` width, `border-left: 1px solid var(--border)`).
- **Mobile PWA (`< 1024px`):**
  - Compact top header with logo + delivery address selector + Genie button.
  - Floating `"View Cart"` bar rendered above the bottom navigation whenever the cart has items.
  - Fixed bottom navigation (`Restaurants`, `Cart`, `Genie`, `Orders`, `Profile`) respecting `env(safe-area-inset-bottom)`.
  - Genie opens as a smooth slide-over sheet / drawer.
  - Minimum interactive target height: `40px` (`44px` preferred on primary mobile actions).
  - Zero horizontal overflow at `390×844` and `1440×900`.

## Key Interaction Patterns
- **Food Card Ingredient Expansion:**
  - Laptop / web: explicit `Maximize` icon button in the card corner opens `DishIngredientsModal` (centered modal).
  - Mobile: touch/pointer **long-press (`450ms`)** with movement cancellation (`> 10px`) and visual hold progress bar opens `DishIngredientsModal` (bottom sheet).
- **Live Order Tracking Map:**
  - Loads Google Maps JS SDK when `NEXT_PUBLIC_GOOGLE_MAPS_API_KEY` is configured.
  - Renders a high-contrast botanical vector live coordinate map fallback with animated route polyline, restaurant pin, home pin, and live rider marker updated by WebSocket packets when the API key is absent.

## Motion & Restraint
- Crisp `160–220ms` cubic-bezier transitions for drawers, modals, hold-progress rings, and card hover elevation.
- Respect `prefers-reduced-motion: reduce`.
