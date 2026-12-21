# Twiggy — Product Context (`PRODUCT.md`)

## Product Summary
Twiggy is a modern food ordering Progressive Web App (PWA) for mobile and laptop featuring **Genie**, a docked AI ordering assistant in the side panel. This phase focuses strictly on the **Customer** workflow.

## Target Users & Core Jobs-to-be-Done
1. **Discover nearby restaurants** with accurate distance, ratings, delivery time, and pricing — sortable and filterable (distance, rating, price low-to-high / high-to-low, delivery time, veg-only, cuisine, budget).
2. **Inspect full dish transparency** before ordering: on laptop/web via an explicit **Maximize** button on every food card, and on mobile via a **long-press** gesture (`450ms`). Both open the complete ingredient list (name, quantity, culinary note, allergen highlight), nutrition macros, and add-to-cart controls.
3. **Checkout smoothly** with a familiar Swiggy/Zomato-style cart experience: quantity steppers, cooking instructions, cutlery opt-out, saved address switcher, coupon drawer, delivery partner tip, itemized bill breakdown, and payment method selection.
4. **Track live orders in real time** via WebSocket updates and the Google Maps JavaScript SDK (with an interactive coordinate vector map fallback when `NEXT_PUBLIC_GOOGLE_MAPS_API_KEY` is unset).
5. **Order conversationally with Genie** in the docked side panel (desktop) or slide-over sheet (mobile), invoking the 8 mandatory customer MCP tools strictly within the user's own personal customer context.

## Strict Role Isolation & Privacy Invariants
- Customer UI renders **zero** links, tabs, labels, or references to other account roles or workspaces.
- Public registration always creates `CUSTOMER` accounts only.
- On an active or past order, a customer sees **only** the name (and vehicle label) of the single delivery partner assigned to *their own order*. No delivery partner IDs, contact details, or lists of other delivery partners are ever exposed.

## Honest Integration Status
- Authentication, SQLite persistence, restaurants, menus (with full ingredients), carts, addresses, profiles, orders, live WebSocket tracking, and Genie MCP tool routing are implemented locally.
- Payment processing is clearly labeled as **Simulated payment (gateway planned)**.
- When `NEXT_PUBLIC_GOOGLE_MAPS_API_KEY` is not set, the tracking map clearly displays **Google Maps SDK Ready · Live Coordinate Map Fallback**.
