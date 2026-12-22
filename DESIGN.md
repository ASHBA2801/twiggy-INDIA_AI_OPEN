# Twiggy — Visual Design System (`DESIGN.md`)

> Warm, appetizing Indian food-delivery palette inspired by the culinary energy of Swiggy and Zomato — intentionally distinct from Swiggy Orange (`#FC8019`) and Zomato Red (`#E23744`), with **zero green** in the UI theme. (The sole exception is the statutory 15–16px Indian FSSAI vegetarian food-safety square-and-dot mark.)

## Color Palette — Spiced Vermilion & Saffron-Marigold on Warm Sesame Ivory

All tokens are defined in `frontend/src/app/globals.css`.

| Token | Value | Usage |
|---|---|---|
| `--bg` | `#FFF9F5` | Warm culinary sesame ivory application background |
| `--bg-subtle` | `#F8EFEA` | Blush-sand secondary surfaces, chips, subtle wells |
| `--card` | `#FFFFFF` | Elevated restaurant cards, food cards, cart bill card, modals |
| `--surface-dark` | `#1F1614` | Tandoor charcoal hero/preview & code surfaces |
| `--fg` | `#1F1614` | Primary roasted espresso ink / headings (17.4:1 on `#FFFFFF`) |
| `--muted` | `#6B5853` | Warm cocoa-slate secondary copy & metadata (6.8:1 on `#FFFFFF`) |
| `--border` | `#EADCD5` | Warm clay hairline structural borders |
| `--border-strong` | `#D8C3B8` | Input / control borders |
| `--brand` | `#D13B1F` | Spiced Vermilion / Kashmiri Paprika primary CTAs, active nav, routes, Genie accents (4.82:1 with `#FFFFFF`) |
| `--brand-strong` | `#AD2B13` | Hover/active state & high-contrast accent ink on `--brand-soft` |
| `--brand-soft` | `#FFF0EC` | Warm coral-blush active chip/tab/receipt tint |
| `--brand-border` | `#F5C2B6` | Warm coral border for active/confirmed cards |
| `--accent` | `#C46A0E` | Saffron-Marigold ratings, offers, bestseller highlights, rider pins |
| `--accent-strong` | `#934D06` | High-contrast saffron text on `--accent-soft` |
| `--accent-soft` | `#FFF4E4` | Saffron-cream pill background |
| `--accent-border` | `#F2D2A7` | Warm saffron border |
| `--veg` | `#1E7A46` | Statutory 15–16px Indian FSSAI vegetarian food-safety square+dot mark **only** |
| `--non-veg` | `#B42318` | Statutory 15–16px Indian FSSAI non-vegetarian square+triangle mark |
| `--danger` | `#B91C1C` | Cancellation / validation errors / allergen warnings |
| `--danger-soft` | `#FEF2F2` | Allergen & destructive notice fill |
| `--danger-border` | `#F5C2C2` | Allergen & destructive border |

## Real Food Photography
- Every seeded restaurant (`7`) and menu dish (`42`) serves a real local JPEG photograph stored under `frontend/public/images/restaurants/` (`800×480`) and `frontend/public/images/dishes/` (`440×330`), fetched via `backend/scripts/fetch_seed_images.py` and linked from PostgreSQL/SQLite `image_url` columns.
- Restaurant covers and menu hero banners pair `object-fit: cover` photography with dark culinary scrims (`rgba(24,14,12,0.25)` → `0.84`) and warm non-green fallback gradients.
- `FoodCard` uses a Swiggy/Zomato 2-column horizontal layout: dish details on the left, rounded dish photo with top-right `Maximize` button and bottom-anchored `ADD`/quantity stepper on the right.
- `DishIngredientsModal` displays a dish hero banner photo, mobile sheet grab handle, and sticky bottom action bar.

## Typography
- **Display & UI (`--font-sans`):** `Plus Jakarta Sans` (weights 400–800).
- **Tabular Numerals & Technical Data (`--font-mono`):** `JetBrains Mono` (weights 400–600) with `font-variant-numeric: tabular-nums` on every price, rating, distance, ETA, macro, and bill row.

## Layout & Responsive Mobile PWA Architecture
- **Desktop / Laptop (`>= 1024px`):**
  - Sticky top header (`68px`): Brand mark (`#D13B1F` icon), Delivery Address popover, Navigation (`Restaurants`, `Orders`, `Support`, `Cart`, `Profile`), App Settings icon button, PWA Install CTA, and `Genie` panel toggle.
  - Persistent floating **Genie AI Concierge** (`360px` wide) with reserved right gutter.
- **Mobile PWA (`< 1024px`):**
  - Compact header with mobile-accessible Support & Settings icon links (`40×40px`, `42×42px` on coarse pointers) and a full-width fixed address popover (`left: 12px; right: 12px`) with click-outside backdrop.
  - Full-width stacked search & sort bar on `< 640px`, horizontally scrollable filter rails with hidden scrollbars, and `font-size: 16px` form inputs (`< 768px`) to prevent iOS auto-zoom.
  - Elevated `#D13B1F` floating `"View Cart"` bar positioned cleanly above the fixed 5-tab bottom navigation (`env(safe-area-inset-bottom)`). Toast notifications sit above the cart bar with `pointer-events: none` so they never intercept taps.
  - Genie opens as a rounded bottom sheet (`border-radius: 22px 22px 0 0`, `min(88dvh, ...)` height) with safe-area composer padding and `36–38px` mobile tap targets.
  - Delivery Partner status selector renders as a 3-column full-width segmented control on `< 640px`.
  - Support desk scrolls smoothly to the ticket detail panel when selecting a ticket on `< 1024px`.
  - Zero horizontal overflow at `390×844` and `1440×900`.

## Motion & Restraint
- Crisp `140–220ms` ease transitions for cards, drawers, modals, and the `450ms` long-press hold progress bar.
- `@media (prefers-reduced-motion: reduce)` disables keyframe pulsing and movement transforms while preserving subtle `120ms` color/opacity feedback.
