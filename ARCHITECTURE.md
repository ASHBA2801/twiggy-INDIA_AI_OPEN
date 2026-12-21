# Twiggy Architecture & Codebase Reference (`ARCHITECTURE.md`)

> **Legend:** **[Implemented]** = present and tested in code; **[Planned]** = documented only, not implemented.
>
> **For agents:** Read this file and [`AgentLogs.md`](AgentLogs.md) before scanning the repository, and keep both updated per [`Agents.md`](AGENTS.md).

---

## 1. Account Types & Invariants

Three mutually exclusive account types — every user has exactly one **[Implemented]**:

- `CUSTOMER`
- `RESTAURANT`
- `DELIVERY_PARTNER`

Invariants:
- All account types inherit **customer** capabilities (browsing, ordering, cart, Genie, personal order tracking/history).
- `RESTAURANT` and `DELIVERY_PARTNER` privileges can **never** coexist (`rbac.service.ensure_mutually_exclusive_roles` **[Implemented]**; composite DB constraints **[Planned]**).
- Public registration (`POST /api/auth/register`) creates `CUSTOMER` accounts only (`PublicRegisterRequest` uses `extra="forbid"` and omits `account_type`).
- Account-type conversion is a separate administrative operation — never a workspace switch.
- **Customer UI Role Isolation:** In the Customer role/UI and public/auth screens, zero links, tabs, labels, or references to `RESTAURANT` or `DELIVERY_PARTNER` roles/workspaces are rendered. `WorkspaceSwitcher` returns `null` when `allowedWorkspaces.length <= 1`.
- **Delivery Partner Privacy:** Customer order responses and WebSocket tracking packets serialize **only** `delivery_partner_name: str | None` and `delivery_vehicle: str | None` for the single partner assigned to *that customer's own order* — never `delivery_partner_id`, phone numbers, or any directory/list of other delivery partners.

## 2. Workspaces & Access Matrix

Three workspaces: `CUSTOMER`, `RESTAURANT`, `DELIVERY` **[Implemented]**.
Authoritative matrix: `backend/app/core/permissions.py::WORKSPACE_ACCESS_MATRIX` (mirrored for UX only in `frontend/src/types/permissions.ts`).

| Account Type | Customer | Restaurant | Delivery |
|---|---|---|---|
| `CUSTOMER` | Allowed | Denied | Denied |
| `RESTAURANT` | Allowed | Allowed | Denied |
| `DELIVERY_PARTNER` | Allowed | Denied | Allowed |

## 3. Authentication vs. Authorization

- **Authentication** (`backend/app/core/security.py`) **[Implemented]**:
  - PBKDF2-SHA256 password hashing (`hash_password`, `verify_password`, 120,000 iterations, `hmac.compare_digest`).
  - HMAC-SHA256 signed bearer tokens (`create_access_token`, `verify_access_token`). Every token verification re-loads the authoritative user record from SQLite (`is_active`, `account_type`) so stale claims cannot escalate privileges.
- **Authorization** (`backend/app/core/authorization.py`) **[Implemented]**:

| Dependency | Current Behavior |
|---|---|
| `get_current_user` | `401` without Bearer credentials or on `InvalidTokenError`; `501` if a test monkeypatches `NotImplementedError` |
| `require_account_type(*types)` | `403` on inactive user or account-type mismatch |
| `require_workspace_access(workspace)` | Enforces `WORKSPACE_ACCESS_MATRIX`; `403` if denied |
| `require_permission(permission)` | Enforces account-level permissions; restaurant-scoped permissions are **always denied** here |
| `require_restaurant_membership(...)` | `403` for non-`RESTAURANT` accounts; **`501` fail-closed** for `RESTAURANT` until DB lookup exists |
| `require_restaurant_owner(...)` | Delegates to `require_restaurant_membership` restricted to `OWNER` |
| `require_delivery_assignment(...)` | `403` for non-`DELIVERY_PARTNER` accounts; **`501` fail-closed** otherwise |
| `require_resource_ownership(...)` | Enforces `owner_id == user.id` when a resolver is injected; **`501` fail-closed** without one |

## 4. Database Schema

### SQLite Runtime Schema (`backend/app/database/db.py` & `seed.py`) **[Implemented]**
Uses short-lived `sqlite3` connections (`WAL`, `foreign_keys=ON`), overrideable via `TWIGGY_DB_PATH` (defaults to `backend/twiggy.sqlite3`).
- `users`: `id PK`, `email UNIQUE`, `full_name`, `phone`, `password_hash`, `account_type CHECK('CUSTOMER','RESTAURANT','DELIVERY_PARTNER')`, `is_active`, `created_at`, `updated_at`
- `customer_profiles`: `user_id PK FK`, `diet_preference`, `allergens_json`, `allergen_ingredients_json`, `spice_level`, `default_budget`, `favourite_restaurant_ids_json`, `updated_at`
- `customer_addresses`: `id PK`, `user_id FK`, `label`, `line1`, `landmark`, `area`, `city`, `pincode`, `lat`, `lng`, `is_default`, `created_at`
- `restaurants`: `id PK`, `name`, `slug UNIQUE`, `cuisine_tags_json`, `rating`, `rating_count`, `delivery_time_mins`, `cost_for_two`, `distance_base_km`, `lat`, `lng`, `locality`, `offer_text`, `is_pure_veg`, `fssai_license`, `hero_theme`, `is_open`
- `menu_items`: `id PK`, `restaurant_id FK`, `category`, `name`, `description`, `price`, `is_veg`, `is_bestseller`, `spice_level`, `calories`, `protein_g`, `carbs_g`, `fat_g`, `rating`, `rating_count`, `ingredients_json` (complete ingredient objects `{ name, quantity, note, is_allergen }`), `allergens_json`, `is_available`
- `carts` & `cart_items`: personal cart state (`restaurant_id`, `coupon_code`, `tip_amount`, `opt_out_cutlery`, `cooking_instructions`) and per-dish quantities + `allergen_note` (for group ordering)
- `delivery_partner_directory`: internal-only table (`id PK`, `display_name`, `vehicle_label`, `is_active`) used exclusively to assign **one** partner per placed order (**never** exposed as a list endpoint)
- `orders`: `id PK`, `user_id FK`, `restaurant_id FK`, `address_snapshot_json`, `items_snapshot_json`, itemized bill columns, `coupon_code`, `payment_method`, `cooking_instructions`, `opt_out_cutlery`, `status CHECK(...)`, `assigned_partner_id FK NULL`, `placed_at`, `updated_at`

Seed data (`seed_db()`, idempotent): 7 Bengaluru restaurants, 42+ dishes (each with 7–10 ingredients, macros, and allergen flags), 4 internal delivery partners, and 1 optional demo `CUSTOMER` account (`arjun@twiggy.local` / `TwiggyPass123!`, verified through real login).

### Planned Production Postgres Schema (`backend/app/database/schema_spec.py`) **[Planned]**
Tracks future `restaurant_memberships`, `delivery_partner_profiles`, `delivery_assignments`, and `workspace_preferences` tables with composite-FK mutual exclusion.

## 5. Mounted API & WebSocket Endpoints

### Implemented (`backend/app/main.py` under `/api`, plus `GET /health`)
| Method / Protocol | Path | Auth / Permission | Purpose |
|---|---|---|---|
| `GET` | `/health` | Public | Health check (`phase: "customer-pwa-workflow"`) |
| `POST` | `/api/auth/register` | Public | Creates `CUSTOMER` account only (`PublicRegisterRequest`, `extra="forbid"`) |
| `POST` | `/api/auth/login` | Public | Verifies credentials, returns bearer token + user |
| `GET` | `/api/auth/me` | `get_current_user` | Returns server-derived identity & allowed workspaces |
| `GET` | `/api/customer/restaurants` | `customer:browse_restaurants` | Haversine distance calculation, sort (`relevance`, `distance`, `rating`, `price_low`, `price_high`, `delivery_time`), filters (`veg_only`, `cuisine`, `min_rating`, `max_cost_for_two`, `max_delivery_time`, `search`) |
| `GET` | `/api/customer/restaurants/{restaurant_id}` | `customer:view_menu` | Restaurant metadata + categorized menu items with full `ingredients` & `allergens` |
| `GET` / `PATCH` | `/api/customer/profile` | `customer:manage_profile` / `customer:manage_preferences` | Read/update name, phone, diet, allergens, custom `allergen_ingredients`, spice level, default budget, favourites |
| `GET` / `POST` / `PATCH` / `DELETE` | `/api/customer/addresses[/{address_id}]` | `customer:manage_addresses` | Ownership-checked saved address CRUD |
| `GET` / `DELETE` | `/api/customer/cart` | `customer:manage_cart` | View or clear personal cart with server-computed bill and per-item allergen warnings/notes |
| `PUT` | `/api/customer/cart/items` | `customer:manage_cart` | Add/set/remove item (accepts optional `allergen_note`; preserves existing note on quantity updates; `409` on cross-restaurant conflict unless `replace_restaurant=true`) |
| `PATCH` | `/api/customer/cart/items/{menu_item_id}/allergen` | `customer:manage_cart` | Save or clear per-dish `allergen_note` (group ordering) for an item in the customer's cart |
| `PATCH` | `/api/customer/cart/meta` | `customer:manage_cart` | Coupon (`TWIGGY50`, `HERB20`, `FREEDEL`), tip, cutlery opt-out, cooking instructions |
| `POST` / `GET` | `/api/customer/orders` | `customer:place_order` / `customer:view_order_history` | Place order (optionally flushes `item_allergen_notes`, snapshots allergen warnings & per-dish notes, assigns 1 internal delivery partner) or list own orders |
| `GET` | `/api/customer/orders/{order_id}` | `customer:track_order` | Fetch single own order (`403` for non-owners) |
| `POST` | `/api/customer/orders/{order_id}/cancel` | `customer:cancel_order` | Cancel own order while `CONFIRMED` or `PREPARING` |
| `WS` | `/api/customer/orders/{order_id}/ws?token=...` | Bearer token + `customer:track_order` + ownership | Streams live tracking packets (`status`, `rider_lat`, `rider_lng`, `route_polyline`, `eta_minutes`, `progress_pct`, `delivery_partner_name`, `timeline`); closes `1008` on auth/ownership failure |
| `POST` | `/api/customer/genie/chat` | `customer:use_genie` + `can_invoke_mcp_tool` | Personal customer Genie MCP tool router (`search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`) |

### Planned / Unmounted (No Fake `200 OK` Placeholders)
- `GET /api/workspaces`, `GET /api/workspaces/active`, `PATCH /api/workspaces/active`
- `GET /api/restaurant/{dashboard,orders,menu,staff}` (Restaurant owner/handler phase)
- `GET /api/delivery/{dashboard,assignments,history}` (Delivery partner phase)
- Real payment gateway integration (currently simulated in checkout UI and labeled clearly)

## 6. MCP Authorization

Policy implemented in `backend/app/mcp/authorization.py::can_invoke_mcp_tool`. Mandatory 8 customer tools: `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`. Every account type may invoke them strictly inside its own personal customer context.

## 7. Backend Codebase Catalog (`backend/`)

| File | Key Exports / Use |
|---|---|
| `app/main.py` | `create_app()`, `app`, lifespan DB init/seed, CORS middleware, mounts `/api/auth`, `/api/customer/*`, and `GET /health`. |
| `app/core/config.py` | `Settings` (`secret_key`, `access_token_ttl_seconds`, `database_path`, `cors_origins`), `settings`. |
| `app/core/permissions.py` | Enums (`AccountType`, `WorkspaceType`, `RestaurantMembershipRole`, `Permission`), permission sets, `WORKSPACE_ACCESS_MATRIX`, pure policy helpers. |
| `app/core/security.py` | `InvalidTokenError`, `AuthenticatedUser`, `hash_password`, `verify_password`, `create_access_token`, `extract_bearer_token`, `verify_access_token`. |
| `app/core/authorization.py` | `get_current_user` (`401`/`501`), `require_account_type`, `require_workspace_access`, `require_permission`, `require_restaurant_membership` (`501`), `require_restaurant_owner` (`501`), `require_delivery_assignment` (`501`), `require_resource_ownership`. |
| `app/database/db.py` | `resolve_db_path()`, `get_connection()`, `SCHEMA_SQL`, `init_db()` (includes idempotent `ALTER TABLE` migration checks for `allergen_ingredients_json` and `allergen_note`). |
| `app/database/seed.py` | `seed_db()`, 7 restaurants, 42+ dishes with full ingredients, internal delivery partners, optional demo customer account. |
| `app/database/schema_spec.py` | `PROPOSED_SCHEMA` (planned Postgres schema spec). |
| `app/modules/auth/{schemas,router}.py` | `PublicRegisterRequest`, `LoginRequest`, `CurrentUserResponse`, `AuthTokenResponse`, `/api/auth/{register,login,me}`. |
| `app/modules/restaurants/router.py` | `IngredientSchema`, `MenuItemResponse` (with `matched_allergens`, `has_allergen_warning`), `RestaurantSummaryResponse`, `RestaurantDetailResponse`, `_haversine_km`, `/api/customer/restaurants[/{id}]`. |
| `app/modules/customers/allergens.py` | `normalize_string_list()`, `_stem_token()`, `match_dish_allergens()`, `get_user_allergen_profile()` — token-stemmed matching avoiding substring false positives (e.g., `egg` vs `eggplant`, `nut` vs `coconut`). |
| `app/modules/customers/router.py` | Profile (including `allergen_ingredients`) & saved address schemas + CRUD endpoints with strict ownership checks. |
| `app/modules/carts/router.py` | `COUPONS`, `compute_bill`, `get_cart_state` (with allergen warnings & `allergen_note`), `set_cart_item_for_user`, `/api/customer/cart*` including `PATCH /items/{menu_item_id}/allergen`. |
| `app/modules/orders/router.py` | `TRACKING_STAGES`, `CustomerOrderResponse` (single `delivery_partner_name` privacy invariant + snapshotted item allergen warnings/notes), `place_order_for_user` (with optional `item_allergen_notes` flush), HTTP order endpoints + `WS /api/customer/orders/{order_id}/ws`. |
| `app/agent/router.py` | `genie_chat` routing natural language to the 8 MCP-authorized customer tools (`_ensure_mcp_allowed`). |
| `app/mcp/authorization.py` | `MANDATORY_MCP_TOOLS`, `MCP_TOOL_PERMISSIONS`, `can_invoke_mcp_tool`. |
| `app/modules/{rbac,workspaces,users,restaurant_memberships,delivery_partners}/` | RBAC services & DTOs from initial scaffolding phase. |

### Backend Tests (`backend/tests/`)
| File | What It Verifies |
|---|---|
| `test_workspace_access.py` | Enum values, 9-cell matrix, mutual exclusion, switch validation. |
| `test_permissions.py` | Inheritance, `HANDLER` vs `OWNER`, cross-role isolation, registration schema forbids `account_type`. |
| `test_authorization_dependencies.py` | `401` missing/invalid token, `200` valid server-issued token, workspace/permission/membership/assignment/ownership dependencies. |
| `test_mcp_authorization.py` | Exact 8 mandatory tools allowed; admin/delivery/unknown tools denied. |
| `test_customer_workflow.py` | End-to-end API & WebSocket tests on isolated temp SQLite DB: registration (`CUSTOMER` only), sorting, full ingredients, cart/coupon/bill, privacy (no partner ID/list), cross-user denial (`403`), WebSocket auth + live packets, Genie MCP routing. |

## 8. Frontend Codebase Catalog (`frontend/`)

Next.js 15 App Router + React 19 + TypeScript + PWA + Playwright E2E.

### Design & Product Docs (Root)
- `PRODUCT.md` — customer workflow scope, role isolation invariants, honest integration status.
- `DESIGN.md` — Botanical Herb Emerald (`#0D6B53`) & Warm Oat Paper (`#FAF8F4`) OKLCH tokens, typography (`Plus Jakarta Sans` + `JetBrains Mono` tabular numerals), responsive PWA layout.

### Config, PWA & Root (`frontend/`)
| File | Purpose |
|---|---|
| `next.config.ts` | Proxies `/api/:path*` to `BACKEND_ORIGIN` (defaults to `http://127.0.0.1:8000`). |
| `playwright.config.ts` | `testDir: "./e2e"`, two projects: `laptop-chromium` (`1440×900`) and `mobile-pwa` (`390×844`, touch), auto-starts backend & frontend `webServer`s. |
| `src/app/manifest.ts` | Web App Manifest (`display: "standalone"`, `theme_color: "#0D6B53"`, icons, shortcuts). |
| `public/sw.js` | Service worker caching static shell assets and `/offline` fallback (never caches `/api/*`). |
| `public/icons/*` | `icon-192.png`, `icon-512.png`, `icon-maskable-512.png`, `apple-touch-icon.png`, `icon.svg`. |
| `src/app/offline/page.tsx` | Offline fallback screen. |
| `src/app/layout.tsx` | Root metadata, viewport, build-safe Google Fonts `<link>`, wraps `AuthProvider`, `WorkspaceProvider`, `CartProvider`, `GenieProvider`, `PwaProvider`. |
| `src/app/globals.css` | Complete Botanical Herb Emerald & Warm Oat Paper design system, responsive laptop docked panel + mobile drawer/bottom-nav layout, FSSAI veg/non-veg marks. |

### Types, Lib & Providers
| File | Key Exports / Use |
|---|---|
| `src/types/customer.ts` | TypeScript DTOs for restaurants, menu items (with `matched_allergens`, `has_allergen_warning`), ingredients, addresses, profile (with `allergen_ingredients`), cart (with per-item `allergen_note`), bill, orders, tracking packets, Genie chat. |
| `src/types/auth.ts`, `workspace.ts`, `permissions.ts` | Identity, workspace metadata (`CUSTOMER` defaultRoute: `"/restaurants"`), UX-only permission helpers. |
| `src/lib/api.ts` | `apiFetch`, token storage helpers (`twiggy:access_token`), `getOrderWebSocketUrl`. |
| `src/providers/auth-provider.tsx` | Real server-verified auth (`login`, `register`, `logout`, `refreshUser`); fails closed; no client role-mutation API. |
| `src/providers/cart-provider.tsx` | Syncs personal cart & saved addresses with backend; exposes quantity steppers (with optional `allergenNote`), `setItemAllergenNote`, metadata updates, toast banner. |
| `src/providers/genie-provider.tsx` | Genie chat state + `isPanelOpen` (**docked open on `>= 1024px`, closed drawer by default on `< 1024px`**). |
| `src/providers/pwa-provider.tsx` | Registers `/sw.js`, handles `beforeinstallprompt`, tracks online/offline banner. |
| `src/providers/workspace-provider.tsx` | UI-only workspace preference context. |

### Components (`frontend/src/components/`)
| File | Key Exports / Use |
|---|---|
| `customer/icons.tsx` | Consistent-stroke SVG icons (`SearchIcon`, `MapPinIcon`, `StarIcon`, `MaximizeIcon`, `SparkleIcon`, `CartIcon`, `UserIcon`, `BagIcon`, `HomeIcon`, `HeartIcon`, `CloseIcon`, `SendIcon`, `DownloadIcon`, `ArrowLeftIcon`, `ClockIcon`, `BikeIcon`). |
| `customer/customer-shell.tsx` | Sticky topbar (logo, address selector popover, nav links, cart badge, PWA install CTA, Genie toggle), persistent floating desktop `GenieSidePanel` widget (mobile drawer) with reserved desktop right gutter, mobile floating cart bar, fixed mobile bottom nav. |
| `customer/genie-side-panel.tsx` | Persistent floating card widget on the right side (laptop, `position: fixed`), slide-over drawer (mobile), or full-page variant (`/genie`). |
| `customer/food-card.tsx` | Dish card with FSSAI mark, price, rating, calories, allergen-greyed state + badge (still orderable), `ADD`/stepper, **Maximize button** (laptop/web click), and **`450ms` long-press gesture** (mobile touch/pointer with move cancellation and hold bar). |
| `customer/dish-ingredients-modal.tsx` | Centered modal (laptop) / bottom sheet (mobile) showing complete ingredients list, quantities, culinary notes, allergen chips, user allergen match banner/highlighting, nutrition macros, and cart stepper. |
| `customer/order-tracking-map.tsx` | Google Maps JS SDK loader (`NEXT_PUBLIC_GOOGLE_MAPS_API_KEY`) with live polyline/markers + interactive live coordinate vector map fallback when unset. |
| `workspace/workspace-switcher.tsx` | Returns `null` when `!user || allowedWorkspaces.length <= 1` (zero role UI shown to `CUSTOMER`). |
| `workspace/workspace-guard.tsx` | UX-only auth/workspace guard with customer-clean sign-in prompt. |

### App Router Pages (`frontend/src/app/`)
- Public & Auth: `/` (customer landing, zero other-role links), `/login` (real login + optional demo customer credential fill button), `/register` (customer signup only), `/offline`.
- Customer `(authenticated)/(customer)/`: `/restaurants`, `/restaurants/[restaurantId]`, `/cart`, `/orders`, `/orders/[orderId]`, `/profile`, `/genie`.
- Restaurant & Delivery scaffolds (untouched, unlinked from Customer UI): `/restaurant/*` (6 pages), `/delivery/*` (5 pages).

### Frontend Tests (`frontend/tests/` & `frontend/e2e/`)
| File | Runner | What It Verifies |
|---|---|---|
| `tests/workspace-access.test.mjs` | `node --test` | Workspace access matrix, mutual exclusion, UX permission checks. |
| `e2e/customer-workflow.spec.ts` | `npx playwright test` | Runs across `laptop-chromium` (`1440×900`) and `mobile-pwa` (`390×844`, touch): PWA manifest/icons/sw, role isolation & overflow/palette audit, ARIA snapshot, sorting (`distance`, `rating`, `price_low`), food-card Maximize click (laptop) & long-press (mobile) -> complete ingredients modal, cart + coupon bill, live WebSocket order tracking + single delivery partner privacy, Genie side panel `track_order`, profile tabs, and isolated-user allergen workflow (profile `allergen_ingredients` -> greyed-out menu card -> cart warning banner & badge -> per-dish checkout allergen details -> order tracking summary). |
