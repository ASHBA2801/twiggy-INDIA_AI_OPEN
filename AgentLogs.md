# Agent Logs (`AgentLogs.md`)

Chronological log of all changes performed by AI agents on the **Twiggy** repository.
**Purpose:** Allow future agents to understand recent work and repository state quickly without reading the entire codebase. See [`Agents.md`](Agents.md) for mandatory instructions and [`ARCHITECTURE.md`](ARCHITECTURE.md) for the full codebase & function reference.

## Entry Template

```markdown
## [YYYY-MM-DD HH:MM TZ] <Short Task Title>
- **Summary:** What was requested and accomplished.
- **Files Created:**
  - `path/to/file` — purpose / key symbols
- **Files Modified:**
  - `path/to/file` — what changed
- **Files Deleted:** (omit if none)
- **Verification:** Commands run and results.
- **Notes / Open Items:** Warnings, caveats, or deferred items.
```

---

## [2026-12-21 11:26 IST] Persistent Floating Genie Side Widget & Sticky Scroll Fix
- **Summary:** Fixed the Genie chatbot disappearing while scrolling on desktop (caused by `overflow-x: hidden` on both `html` and `body` breaking `position: sticky`) and converted the desktop Genie side panel from a full-height sidebar column into a persistent floating card widget anchored on the right side (`position: fixed; right: 20px; bottom: 20px; width: 360px; height: min(560px, calc(100vh - var(--topbar-h) - 40px))`), with reserved desktop right padding so it does not overlap restaurant/food cards. Mobile drawer behavior (`< 1024px`) and `/genie` full-page variant remain intact.
- **Files Modified:**
  - `frontend/src/app/globals.css` — changed `overflow-x: hidden` to `overflow-x: clip` on `html, body`; updated `--genie-w` to `360px`; styled `.genie-panel` as a persistent rounded floating widget on desktop (`>= 1024px`) with full-height drawer override on mobile (`< 1024px`); added `.customer-workspace-body.has-genie-widget .customer-main` right gutter on desktop.
  - `frontend/src/components/customer/customer-shell.tsx` — toggled `has-genie-widget` class on `.customer-workspace-body` when `!isGeniePage && isPanelOpen`.
  - `frontend/e2e/customer-workflow.spec.ts` — added desktop scroll-persistence and compact-height assertions for `genie-side-panel`.
  - `ARCHITECTURE.md` — updated `customer-shell.tsx` and `genie-side-panel.tsx` descriptions.
- **Verification:**
  - `frontend`: `npm test` → **3 passed**; `npm run typecheck` → **passed**; `npm run build` → **24/24 pages generated**.
  - `frontend`: `npx playwright test` → timed out waiting for `webServer` because an existing `next dev` process (PID `35216`) was already bound to port `3000` (returning `500` after `next build` overwrote `.next`). Restarting the running `next dev` server will resolve this.

---

## [2026-12-21 11:19 IST] Customer Allergen Ingredients, Greyed-Out Menu Items, Cart Warnings & Per-Dish Checkout Details
- **Summary:** Implemented the complete customer allergen workflow across backend (SQLite + FastAPI modular monolith) and frontend (Next.js PWA): added a separate `allergen_ingredients` field on the customer's personal profile, visually greyed out matching menu dishes while keeping them orderable, surfaced allergen warnings in add-to-cart toasts and on the Cart & Checkout page, and added per-dish allergen details (`allergen_note`) on checkout for group ordering (persisted per cart item, preserved across quantity updates, flushed on order placement, and snapshotted onto orders/reorders for the upcoming Restaurant Owner/Handler portal).
- **Files Created:**
  - `backend/app/modules/customers/allergens.py` — `normalize_string_list`, `_stem_token`, `_tokenize_stemmed`, `_term_matches_target`, `match_dish_allergens`, `get_user_allergen_profile` (token-stemmed matching avoiding false-positive substrings like `egg`/`eggplant` and `nut`/`coconut`).
- **Files Modified:**
  - Backend:
    - `backend/app/database/db.py` — added `customer_profiles.allergen_ingredients_json` and `cart_items.allergen_note` to `SCHEMA_SQL`, plus idempotent `PRAGMA table_info` + `ALTER TABLE` migration in `init_db()`.
    - `backend/app/modules/customers/router.py` — added `allergen_ingredients` to `CustomerProfileResponse` and `UpdateCustomerProfileRequest`, normalized via `normalize_string_list`.
    - `backend/app/modules/restaurants/router.py` — added `matched_allergens` and `has_allergen_warning` to `MenuItemResponse`, computed per authenticated user in `get_restaurant_detail`.
    - `backend/app/modules/carts/router.py` — added `dish_allergens`, `matched_allergens`, `has_allergen_warning`, `allergen_note` to `CartItemResponse`; optional `allergen_note` on `UpdateCartItemRequest` (preserved on quantity updates when omitted); added `PATCH /api/customer/cart/items/{menu_item_id}/allergen`.
    - `backend/app/modules/orders/router.py` — added optional `item_allergen_notes` flush on `PlaceOrderRequest` / `place_order_for_user` so unblurred checkout notes are atomically snapshotted into `orders.items_snapshot_json`.
    - `backend/app/agent/router.py` — appended allergen warning text when Genie's `add_to_cart` adds a flagged dish.
    - `backend/tests/test_customer_workflow.py` — added `test_profile_allergen_ingredients_greyed_menu_cart_warning_and_per_dish_checkout_notes`.
  - Frontend:
    - `frontend/src/types/customer.ts` — updated `MenuItem`, `CustomerProfile`, and `CartItem` DTOs.
    - `frontend/src/providers/cart-provider.tsx` — added `setItemAllergenNote`, optional `allergenNote` parameter on `setItemQuantity`.
    - `frontend/src/components/customer/customer-shell.tsx` — styled allergen warning toasts with `.toast-banner.warning` and `role="alert"`.
    - `frontend/src/app/(authenticated)/(customer)/profile/page.tsx` — added separate `Allergen Ingredients` editor (`allergen-ingredient-input`, immediate persistence + removable chips) on both `overview` (`Profile Details`) and `preferences` (`Dietary & Allergens`) tabs.
    - `frontend/src/components/customer/food-card.tsx` — added `.allergen-greyed` visual styling, `data-allergen-flagged`, and `food-card-allergen-badge-*` while keeping `ADD`, stepper, maximize, and long-press fully enabled.
    - `frontend/src/components/customer/dish-ingredients-modal.tsx` — added matched allergen callout banner and highlighted matching ingredient rows (`"Your allergen"`).
    - `frontend/src/app/(authenticated)/(customer)/restaurants/[restaurantId]/page.tsx` — added `menu-allergen-notice` banner and allergen warning toast when adding flagged dishes.
    - `frontend/src/app/(authenticated)/(customer)/cart/page.tsx` — added `cart-allergen-warning-banner`, per-item allergen warning badges, expandable per-dish allergen details editor with quick-chips + free-text input + blur/button save + atomic `item_allergen_notes` flush on order placement.
    - `frontend/src/app/(authenticated)/(customer)/orders/[orderId]/page.tsx` & `orders/page.tsx` — displayed per-dish allergen warnings/notes and preserved `allergen_note` on Reorder.
    - `frontend/src/app/globals.css` — added styles for allergen editor chips, warning banners/pills, greyed-out food cards, warning toast, cart per-dish editor, and order summary allergen notes.
    - `frontend/e2e/customer-workflow.spec.ts` — added isolated-user E2E test covering profile allergen ingredients -> greyed-out menu card -> cart warnings -> per-dish checkout allergen details -> order tracking summary across `laptop-chromium` and `mobile-pwa`; added demo cart cleanup after login in `Full customer flow` for idempotent repeated runs.
  - Docs: `ARCHITECTURE.md` (updated Sections 4, 5, 7, 8).
- **Verification:**
  - `backend`: `python -m pytest tests -v` → **87 passed** (4.71s).
  - `frontend`: `npm test` → **3 passed** (pre-existing `MODULE_TYPELESS_PACKAGE_JSON` warning unchanged); `npm run typecheck` → **passed**; `npm run build` → **24/24 pages generated**.
  - `frontend`: `npx playwright test` → **6 passed** (42.1s) across `laptop-chromium` (`1440×900`) and `mobile-pwa` (`390×844`).
- **Notes / Open Items:**
  - First Playwright rerun caught a stale item left in `arjun@twiggy.local`'s cart from prior runs triggering the cross-restaurant replace dialog over `DishIngredientsModal`; fixed by clearing the demo account's cart via API after login in the E2E test.
  - Ready to proceed to the Restaurant Owner/Handler portal phase next.

---

## [2026-12-21 10:50 IST] Customer PWA Workflow, Genie Side Panel, & Live WebSocket Tracking
- **Summary:** Implemented the end-to-end Customer PWA workflow with a Botanical Herb Emerald & Warm Oat Paper design system (distinct from Swiggy/Zomato, guided by Impeccable skill `craft-floor.md`), docked Genie AI chat side panel (drawer on mobile), Swiggy/Zomato-style menu/cart/profile flows, Maximize button (laptop) + `450ms` long-press (mobile) dish ingredient modal, Google Maps SDK + live coordinate fallback tracking over authenticated WebSockets, strict customer role isolation, single assigned delivery partner name privacy, real SQLite-backed auth & customer APIs, and Playwright E2E + UI audit across laptop and mobile viewports.
- **Files Created:**
  - Design & tooling: `PRODUCT.md`, `DESIGN.md`, `.agents/skills/impeccable/` (installed via `npx skills add pbakaus/impeccable`), `frontend/playwright.config.ts`, `frontend/e2e/customer-workflow.spec.ts`
  - Backend DB & routers: `backend/app/database/db.py`, `backend/app/database/seed.py`, `backend/app/modules/auth/router.py`, `backend/app/modules/restaurants/router.py`, `backend/app/modules/customers/router.py`, `backend/app/modules/carts/router.py`, `backend/app/modules/orders/router.py`, `backend/app/agent/router.py`, `backend/tests/test_customer_workflow.py`
  - Frontend PWA & core: `frontend/src/app/manifest.ts`, `frontend/public/sw.js`, `frontend/public/icons/{icon-192.png,icon-512.png,icon-maskable-512.png,apple-touch-icon.png,icon.svg}`, `frontend/src/app/offline/page.tsx`, `frontend/src/types/customer.ts`, `frontend/src/lib/api.ts`, `frontend/src/providers/{cart-provider.tsx,genie-provider.tsx,pwa-provider.tsx}`
  - Frontend customer components & routes: `frontend/src/components/customer/{icons.tsx,customer-shell.tsx,genie-side-panel.tsx,food-card.tsx,dish-ingredients-modal.tsx,order-tracking-map.tsx}`, `frontend/src/app/(authenticated)/(customer)/restaurants/[restaurantId]/page.tsx`, `frontend/src/app/(authenticated)/(customer)/orders/[orderId]/page.tsx`
- **Files Modified:**
  - Config/docs: `C:\Users\ashwi\.gemini\config\mcp_config.json` (added `@playwright/mcp` alongside `Neon`), `backend/requirements.txt` (added `uvicorn`, `websockets`), `frontend/package.json` (added `@playwright/test` devDependency), `frontend/next.config.ts` (`/api/*` proxy rewrite), `ARCHITECTURE.md`
  - Backend core & tests: `backend/app/core/{config.py,security.py,authorization.py}`, `backend/app/modules/auth/schemas.py`, `backend/app/main.py`, `backend/tests/test_authorization_dependencies.py`
  - Frontend app & shell: `frontend/src/app/{layout.tsx,globals.css}`, `frontend/src/types/{auth.ts,workspace.ts}`, `frontend/src/providers/auth-provider.tsx`, `frontend/src/components/workspace/{workspace-switcher.tsx,workspace-guard.tsx}`, `frontend/src/app/(public)/page.tsx`, `frontend/src/app/(auth)/{login,register}/page.tsx`, `frontend/src/app/(authenticated)/layout.tsx`, `frontend/src/app/(authenticated)/(customer)/{layout.tsx,restaurants/page.tsx,cart/page.tsx,orders/page.tsx,profile/page.tsx,genie/page.tsx}`, `frontend/src/app/(authenticated)/{restaurant,delivery}/layout.tsx`
- **Verification:**
  - `backend`: `python -m pytest tests -v` → **86 passed** (4.91s), covering RBAC invariants, real token verification, sorting, full ingredients, cart/coupon/bill, single-partner privacy, cross-user `403`, WebSocket auth + live tracking packets, and Genie MCP tool routing.
  - `frontend`: `npm test` → **3 passed**; `npm run typecheck` → **passed**; `npm run build` → **24/24 pages generated**.
  - `frontend` Playwright E2E + UI Audit: `npx playwright test` → **4 passed (24.6s)** across `laptop-chromium` (`1440×900`) and `mobile-pwa` (`390×844`, touch).
- **Bug Fixed During Verification:**
  - Playwright `mobile-pwa` caught that `GenieProvider` defaulted `isPanelOpen` to `true`, which opened the slide-over Genie drawer on mobile initial load and intercepted clicks on restaurant cards. Fixed in `frontend/src/providers/genie-provider.tsx` to dock open only on desktop (`>= 1024px`) and start closed on mobile (`< 1024px`).
  - Replaced `next/font/google` build-time fetch (failed offline with `ENOTFOUND fonts.googleapis.com`) with build-safe `<link>` loading + system fallbacks in `layout.tsx`/`globals.css`.
- **Notes / Open Items:**
  - Payment processing is simulated in the UI and labeled clearly (`Simulated payment — gateway planned`).
  - Google Maps JS SDK loads dynamically when `NEXT_PUBLIC_GOOGLE_MAPS_API_KEY` is configured; otherwise the live coordinate vector map fallback renders clearly labeled.
  - Restaurant Owner/Handler and Delivery Partner APIs remain unmounted and fail closed (`501`) ready for the next phase.
  - Pre-existing `npm test` `MODULE_TYPELESS_PACKAGE_JSON` warning and `npm install` vulnerability summary (1 moderate, 1 high) remain unchanged.

---

## [2026-12-21 09:06 IST] Agent Documentation System (`Agents.md`, `AgentLogs.md`, Expanded `ARCHITECTURE.md`)
- **Summary:** Created `Agents.md` (mandatory agent workflow rules) and `AgentLogs.md` (change log for future agents), and expanded `ARCHITECTURE.md` with a complete codebase inventory detailing every file, class, enum, function, dependency, schema, hook, provider, component, route, and test with their uses.
- **Files Created:**
  - `Agents.md` — mandatory pre-work, in-work, and post-work rules for every agent.
  - `AgentLogs.md` — this log file, seeded with the initial scaffolding entry and this entry.
- **Files Modified:**
  - `ARCHITECTURE.md` — expanded from high-level RBAC overview to full architecture + detailed file/function catalog covering both `backend/` and `frontend/`.
- **Verification:** Documentation-only changes; no application code modified. Verified file listing via PowerShell `Get-ChildItem`.
- **Notes / Open Items:** Future agents must read `AgentLogs.md` and `ARCHITECTURE.md` first and update both after any code changes.

---

## [2026-12-21 08:56 IST] Initial RBAC & Workspace Management Scaffolding
- **Summary:** Scaffolded the foundational RBAC and workspace management architecture across the FastAPI modular monolith (`backend/`) and Next.js App Router frontend (`frontend/`), plus unit tests and initial documentation. No auth bypasses, no mock users, and no fake `200 OK` placeholder `/api/*` endpoints were introduced.
- **Files Created:**
  - Root: `.gitignore`, `README.md`, `ARCHITECTURE.md`
  - Backend core:
    - `backend/requirements.txt` (`fastapi>=0.115.0`, `pydantic>=2.9.0`, `pytest>=8.3.0`, `httpx>=0.27.0`)
    - `backend/app/__init__.py`, `backend/app/main.py` (`create_app`, `app`, `GET /health`)
    - `backend/app/core/__init__.py`, `backend/app/core/config.py` (`Settings`, `settings`)
    - `backend/app/core/permissions.py` (`AccountType`, `WorkspaceType`, `RestaurantMembershipRole`, `Permission`, permission sets, `WORKSPACE_ACCESS_MATRIX`, `get_allowed_workspaces`, `can_access_workspace`, `validate_workspace_switch`, `get_account_base_permissions`, `get_restaurant_role_permissions`, `has_permission`)
    - `backend/app/core/security.py` (`AuthenticatedUser`, `extract_bearer_token`, `verify_access_token` [raises `NotImplementedError`])
    - `backend/app/core/authorization.py` (`bearer_scheme`, `RestaurantMembershipRepository`, `DeliveryAssignmentRepository`, `get_current_user`, `require_account_type`, `require_workspace_access`, `require_permission`, `require_restaurant_membership`, `require_restaurant_owner`, `require_delivery_assignment`, `require_resource_ownership`)
  - Backend modules & layers:
    - `backend/app/modules/__init__.py`
    - `backend/app/modules/auth/__init__.py`, `schemas.py` (`PublicRegisterRequest` with `extra="forbid"` and no `account_type`, `CurrentUserResponse`)
    - `backend/app/modules/users/__init__.py`, `schemas.py` (`UserSummary`)
    - `backend/app/modules/rbac/__init__.py`, `service.py` (`evaluate_workspace_access`, `evaluate_permission`, `ensure_mutually_exclusive_roles`)
    - `backend/app/modules/workspaces/__init__.py`, `schemas.py` (`WorkspaceListResponse`, `ActiveWorkspaceResponse`, `UpdateActiveWorkspaceRequest`), `service.py` (`WorkspaceService.resolve_active_workspace`)
    - `backend/app/modules/restaurant_memberships/__init__.py`, `schemas.py` (`RestaurantMembershipSchema`, `validate_membership_account_type`)
    - `backend/app/modules/delivery_partners/__init__.py`, `schemas.py` (`DeliveryPartnerProfileSchema`, `validate_delivery_profile_account_type`)
    - Module boundary packages (`__init__.py` only): `customers`, `restaurants`, `menus`, `carts`, `orders`, `confirmations`, `delivery_assignments`, `guardrails`, `agent`, `workers`
    - `backend/app/mcp/__init__.py`, `authorization.py` (`MANDATORY_MCP_TOOLS`, `MCP_TOOL_PERMISSIONS`, `can_invoke_mcp_tool`)
    - `backend/app/database/__init__.py`, `schema_spec.py` (`PROPOSED_SCHEMA` for 6 tables)
  - Backend tests:
    - `backend/tests/conftest.py`
    - `backend/tests/test_workspace_access.py`
    - `backend/tests/test_permissions.py`
    - `backend/tests/test_authorization_dependencies.py`
    - `backend/tests/test_mcp_authorization.py`
  - Frontend config & root:
    - `frontend/package.json`, `frontend/tsconfig.json`, `frontend/next.config.ts`
    - `frontend/src/app/layout.tsx`, `frontend/src/app/globals.css`
  - Frontend types:
    - `frontend/src/types/auth.ts` (`AccountType`, `RestaurantMembershipRole`, `RestaurantMembership`, `AuthUser`, `AuthState`)
    - `frontend/src/types/workspace.ts` (`WorkspaceType`, `WorkspaceMetadata`, `WorkspaceNavItem`, `WORKSPACES`, `WORKSPACE_NAV`)
    - `frontend/src/types/permissions.ts` (UX-only mirror of backend permissions & matrix + `getAllowedWorkspaces`, `canAccessWorkspace`, `getRestaurantRolePermissions`, `hasPermission`)
  - Frontend providers & hooks:
    - `frontend/src/providers/auth-provider.tsx` (`AuthContext`, `AuthProvider` — defaults to unauthenticated)
    - `frontend/src/providers/workspace-provider.tsx` (`WorkspaceContext`, `WorkspaceProvider` — `localStorage` persistence per user id, revalidated)
    - `frontend/src/hooks/use-auth.ts`, `use-workspace.ts`, `use-permissions.ts`
  - Frontend components:
    - `frontend/src/components/workspace/workspace-switcher.tsx` (`WorkspaceSwitcher`)
    - `frontend/src/components/workspace/workspace-navigation.tsx` (`WorkspaceNavigation`)
    - `frontend/src/components/workspace/workspace-guard.tsx` (`WorkspaceGuard`)
    - `frontend/src/components/ui/page-shell.tsx` (`PageShell`), `index.ts`
    - Boundary `index.ts` files in `components/{auth,customer,restaurant,delivery}/`
  - Frontend App Router routes:
    - `(public)/page.tsx`
    - `(auth)/login/page.tsx`, `(auth)/register/page.tsx`
    - `(authenticated)/layout.tsx`
    - `(authenticated)/(customer)/layout.tsx` + `genie`, `restaurants`, `cart`, `orders`, `profile` pages
    - `(authenticated)/restaurant/layout.tsx` + `dashboard`, `menu`, `orders`, `analytics`, `staff`, `settings` pages
    - `(authenticated)/delivery/layout.tsx` + `dashboard`, `assignments`, `active-delivery`, `history`, `earnings` pages
  - Frontend tests:
    - `frontend/tests/workspace-access.test.mjs`
- **Verification:**
  - `backend`: `python -m pytest tests -q` → **81 passed** (system Python 3.14.7, pytest 9.1.1).
  - `frontend`: `npm test` → **3 passed**; `npm run typecheck` → **passed**; `npm run build` → **22/22 static pages generated**.
- **Notes / Open Items:**
  - Used system Python instead of creating `backend/.venv`.
  - `npm install` reported 2 vulnerabilities (1 moderate, 1 high) — not investigated.
  - `npm test` emits a harmless `MODULE_TYPELESS_PACKAGE_JSON` warning for `src/types/permissions.ts`.
  - Manual checks of `/health` and `/api/*` returning `404` were not run yet; `git status` was not run.
  - Production auth, database models/migrations, membership/assignment lookups, MCP server, and `POST /api/eval/token` are all **planned** (not implemented).
