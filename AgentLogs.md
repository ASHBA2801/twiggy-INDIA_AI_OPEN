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

## [2026-12-21 15:30 IST] Delivery Partner Portal, Google Maps SDK Backend, Equal-Priority Dispatch & WebSocket-Only Live Tracking
- **Summary:** Implemented the end-to-end Delivery Partner Portal inside the FastAPI modular monolith (`backend/app/modules/delivery_partners/`) and Next.js frontend (`/delivery/*`). Integrated Google Maps Directions & Distance Matrix SDK (`maps_service.py`) with encoded polyline decoding and urban Haversine fallback; built equal-opportunity dispatch (`assignment_service.py`) ranking nearby partners by **lowest daily order count first**, then **highest rating**; implemented the no-partner waitlist policy keeping the lowest-price ready order (or last order created on a price tie) waiting; enforced 2–3 km SLA-safe multi-order batching; implemented the 3-state status lifecycle (partner toggles `AVAILABLE` ↔ `NOT_AVAILABLE`, `BUSY` auto-switched on pickup and cleared on batch delivery completion); wired WebSocket **exclusively** for live partner GPS location (`WS /api/delivery/location/ws`) and customer post-pickup package tracking (`WS /api/customer/orders/{id}/ws`, hiding partner GPS until `PICKED_UP`/`ON_THE_WAY`); and built the Delivery Partner dashboard displaying deliveries done, amount received, and a separate count of customer tips.
- **Files Created:**
  - `backend/migrations/20261221_153000_delivery_partner_portal.sql` — PostgreSQL migration extending `delivery_partner_directory` & `orders` and creating `delivery_location_logs`.
  - `backend/app/modules/delivery_partners/maps_service.py` — Google Maps Directions & Distance Matrix SDK client, polyline decoder, road estimator fallback, and `evaluate_multi_order_batch` (2–3 km + SLA safety).
  - `backend/app/modules/delivery_partners/location_hub.py` — `DeliveryLocationHub` connecting partner GPS WS updates to customer order WS streams.
  - `backend/app/modules/delivery_partners/assignment_service.py` — `rank_nearby_partners_for_restaurant`, `assign_partner_for_order`, `rebalance_ready_orders_waitlist`, `set_partner_manual_status`, `confirm_order_pickup`, `complete_order_delivery`.
  - `backend/app/modules/delivery_partners/router.py` — `/api/delivery/*` REST endpoints + `WS /api/delivery/location/ws`.
  - `backend/tests/test_delivery_portal.py` — 6 automated test suites covering Maps SDK fallback, equal-priority dispatch, waitlist swap, 2–3 km batching, status lifecycle, WebSocket post-pickup gate, dashboard tips count, and RBAC.
  - `frontend/src/types/delivery.ts` — Delivery portal DTOs.
  - `frontend/src/components/delivery/{delivery-portal-shell,delivery-route-map}.tsx` — portal shell with `<WorkspaceSwitcher />` and live GPS route map.
  - `frontend/e2e/delivery-portal.spec.ts` — Playwright E2E test for Delivery Partner login, workspace toggle, KPIs, status controls, and portal pages.
- **Files Modified:**
  - Backend: `backend/.env.example`, `backend/app/core/config.py`, `backend/app/database/db.py`, `backend/app/database/seed.py` (seeded 4 `DELIVERY_PARTNER` user accounts + payout/tip backfill), `backend/app/core/authorization.py` (DB-backed `require_delivery_assignment`), `backend/app/modules/orders/router.py` (dispatch assignment + post-pickup WS gate), `backend/app/modules/restaurants/portal_router.py` (delegated ready/pickup/delivery to assignment service), `backend/app/main.py`, `backend/tests/test_authorization_dependencies.py`.
  - Frontend: `frontend/src/lib/api.ts` (`getDeliveryLocationWebSocketUrl`), `frontend/src/types/customer.ts`, `frontend/src/app/(authenticated)/delivery/{layout,dashboard/page,assignments/page,active-delivery/page,earnings/page,history/page}.tsx`, `frontend/src/components/customer/order-tracking-map.tsx`, `frontend/src/app/(authenticated)/(customer)/orders/[orderId]/page.tsx`, `frontend/src/app/globals.css`.
  - Docs: `ARCHITECTURE.md`.
- **Verification:**
  - `backend`: `python -m pytest tests -v` → **100 passed in 23.24s**.
  - PostgreSQL DB CLI: `npm run db:migrate; npm run db:seed; npm run db:status` → applied `20261221_153000_delivery_partner_portal.sql`, seeded idempotently (`schema_migrations: 3`, `users: 40`, `restaurants: 7`, `menu_items: 43`, `orders: 34`).
  - `frontend`: `npm test` → **3 passed** (pre-existing `MODULE_TYPELESS_PACKAGE_JSON` warning); `npm run typecheck` → **passed**; `npm run build` → **33/33 pages generated**.
- **Notes / Open Items:**
  - Set `GOOGLE_MAPS_API_KEY` in `backend/.env` and `NEXT_PUBLIC_GOOGLE_MAPS_API_KEY` in `frontend/.env.local` to enable live Google Maps Platform Directions/Distance Matrix API and map tiles (graceful Haversine urban road fallback runs when unset).
  - Run `cd frontend; npx playwright test e2e/delivery-portal.spec.ts` against running servers for browser E2E verification.

---

## [2026-12-21 14:57 IST] Owner Menu Popup Composer, AI Dietary/Nutrition Agent & Stock Quantity Lifecycle
- **Summary:** Replaced the inline 5-field dish creation form on `/restaurant/owner/menu` with an accessible Add/Edit Dish popup modal (`OwnerDishComposerModal`) where owners enter measured ingredients directly without manual vegetarian guesswork. Added an AI Dietary & Nutrition Agent (`nutrition_agent.py`) that parses ingredient quantities into grams, queries USDA FoodData Central / OpenFoodFacts (with short timeout & cache) backed by an IFCT/USDA culinary reference DB, and authoritatively calculates calories, macros, fiber, serving weight, FSSAI veg/non-veg/eggetarian classification, dietary tags, and allergens. Implemented full two-stage inventory tracking (`inventory_service.py`) with Morning Opening Stock (`MorningStockModal` + store-open prompt on `OwnerPortalShell`), anytime restocking (`+ Add`), stock reservation on order placement, restoration on pre-pickup cancel, finalization on delivery partner pickup, and manual Out-of-Stock override (preserving shelf stock). Surfaced AI dietary tags, macros, and live stock counts across Owner Menu, Handler Dish Stock (strictly non-financial), and Customer Menu/Cart UI.
- **Files Created:**
  - `backend/app/modules/restaurants/nutrition_agent.py` — `IngredientInput`, `AnalyzedIngredient`, `NutritionAnalysisResult`, `parse_quantity_to_grams`, `classify_ingredient_safety`, `fetch_online_nutrition_per_100g`, `analyze_dish_ingredients`, `derive_dietary_tags_for_existing_dish`.
  - `backend/app/modules/restaurants/inventory_service.py` — `compute_effective_availability`, `compute_sellable_stock`, `reserve_stock_on_order_placed`, `finalize_stock_on_partner_pickup`, `release_stock_on_order_cancelled`, `record_morning_opening_stock`, `adjust_menu_item_stock`, `set_manual_dish_availability`.
  - `backend/migrations/20261221_090000_menu_nutrition_and_stock.sql` — PostgreSQL migration adding nutrition, dietary, and stock columns to `menu_items`, `orders`, and `restaurant_business_days`.
  - `frontend/src/components/restaurant/owner-dish-composer-modal.tsx` — Add/Edit Dish popup modal with dynamic ingredient/quantity rows and live AI Dietary & Nutrition analysis preview.
  - `frontend/src/components/restaurant/morning-stock-modal.tsx` — shared non-financial Morning Opening Stock modal for Owners and Handlers.
- **Files Modified:**
  - Backend:
    - `backend/app/database/db.py` — updated `POSTGRES_SCHEMA_SQL`/`SCHEMA_SQL` and added idempotent `POSTGRES_ALTER_MIGRATIONS_SQL` + SQLite `_ensure_column` migrations for all 13 new columns.
    - `backend/app/database/seed.py` — seeds AI-derived `dietary_tags_json` and `stock_quantity = 40` / `opening_stock_quantity = 40` with idempotent backfill.
    - `backend/app/modules/restaurants/portal_router.py` — added `/menu/stock-summary`, `/menu/opening-stock`, `/menu/{menu_item_id}/stock`, `/owner/menu/analyze-nutrition`; updated `handler/menu`, `availability`, `owner/menu`, and pickup/handoff handlers (strictly preserving zero financial keys on handler schemas).
    - `backend/app/modules/carts/router.py` — added `available_stock` & `is_available` to `CartItemResponse`; enforced `409 Conflict` when requested quantity exceeds sellable stock.
    - `backend/app/modules/orders/router.py` — reserved stock on order placement (`stock_state='RESERVED'`), released on cancel, finalized on pickup in WS simulator.
    - `backend/app/modules/restaurants/router.py` — exposed `fiber_g`, `serving_weight_g`, `dietary_tags`, `nutrition_source`, and `available_stock` on Customer `MenuItemResponse`.
    - `backend/app/agent/router.py` — filtered Genie `add_to_cart` to in-stock dishes and included dietary tags/stock in `get_menu` replies.
    - `backend/tests/test_restaurant_portals.py` — added `test_ai_nutrition_agent_calculates_macros_veg_allergens_and_dietary_tags_from_quantities` and `test_morning_stock_anytime_restock_order_and_pickup_stock_reduction_and_manual_oos`.
  - Frontend:
    - `frontend/src/types/{restaurant-portal,customer}.ts` — added nutrition/dietary/stock DTOs.
    - `frontend/src/components/restaurant/owner-portal-shell.tsx` — prompts `MorningStockModal` (`openKitchenOnSubmit: true`) when opening a closed kitchen.
    - `frontend/src/app/(authenticated)/restaurant/owner/menu/page.tsx` — popup dish composer button, morning stock banner & modal, inventory KPI strip, inline `+ Add` restock controls, manual Out-of-Stock toggle, Edit/Ingredients action, AI dietary tags & macros.
    - `frontend/src/app/(authenticated)/restaurant/handler/menu/page.tsx` — non-financial morning opening stock modal, live stock/reserved/picked-up counts, inline `+ Add` restock, manual Out-of-Stock toggle, AI dietary tags.
    - `frontend/src/components/customer/{food-card,dish-ingredients-modal}.tsx` & `frontend/src/app/(authenticated)/(customer)/cart/page.tsx` — displayed AI dietary tags, fiber macro, live stock badges, and capped steppers at `available_stock`.
    - `frontend/src/app/globals.css` — added responsive styles for dish composer, AI nutrition panel, dietary tag pills, and inline stock controls (ordered cleanly before `@media (max-width: 600px)`).
    - `frontend/e2e/restaurant-portals.spec.ts` — added E2E test for popup dish composer, AI dietary preview, anytime restocking, manual Out-of-Stock toggle, and Morning Opening Stock modal.
  - Docs: `ARCHITECTURE.md` (updated Sections 4, 5, 7, 8).
- **Verification:**
  - `backend`: `python -m pytest tests -v` → **94 passed in 16.51s**.
  - PostgreSQL DB CLI: `npm run db:migrate; npm run db:seed; npm run db:status` → applied `20261221_090000_menu_nutrition_and_stock.sql`, seeded idempotently (`schema_migrations: 2`, `menu_items: 43`, `restaurants: 7`, `users: 34`, `orders: 33`).
  - `frontend`: `npm test` → **3 passed** (pre-existing `MODULE_TYPELESS_PACKAGE_JSON` warning); `npm run typecheck` → **passed**; `npm run build` → **33/33 pages generated**.
  - `frontend`: Playwright E2E (`npx playwright test e2e/restaurant-portals.spec.ts e2e/customer-workflow.spec.ts`) — first run timed out due to stale dev servers on ports `3000`/`8000` (PIDs `19468`/`20408`); after stopping those stale processes, the fresh rerun was canceled due to a server restart before finishing.
- **Notes / Open Items:**
  - Re-run `cd frontend; npx playwright test e2e/restaurant-portals.spec.ts e2e/customer-workflow.spec.ts` when ready to complete E2E browser verification against fresh servers.
  - Online nutrition lookups (`USDA_FDC_API_KEY` defaults to `DEMO_KEY` with OpenFoodFacts fallback) gracefully fall back to the built-in IFCT/USDA culinary reference DB when offline or rate-limited.

---

## [2026-12-21 13:55 IST] System-Managed 6-Digit QR Codes (Code-Only Sticker & DB Lookup)
- **Summary:** Removed all manual QR key reuse/re-allocation controls, recycle-pool UI counters, and request flags (`prefer_recycled`, `reallocate_from_order_id`). The backend now randomly generates a 6-character `[A-Z0-9]{6}` key checking only that it is not currently active in `pickup_qr_keys`; once an order is delivered/cancelled, the key is deactivated (deleted from `pickup_qr_keys`) and automatically becomes eligible for random reuse by the system. The QR SVG payload encodes **only** the 6-character code, and the printable QR sticker displays **only** the QR image and 6-character code. Added `POST /api/restaurant/{restaurant_id}/qr/lookup` and `POST /api/restaurant/{restaurant_id}/qr/pickup` to match a scanned 6-character code directly against active keys in the DB to fetch order details and confirm pickup.
- **Files Modified:**
  - `backend/app/modules/restaurants/qr.py` — `build_qr_payload` returns only the 6-char code; simplified `allocate_qr_for_order` & `release_order_qr_key` (no recycle pool writes or manual reallocation); added `_normalize_scanned_key` & `lookup_order_by_qr_key`; `verify_pickup_qr_scan` matches strictly on 6-char code.
  - `backend/app/modules/restaurants/portal_router.py` — removed `recycled_qr_keys_available`, restricted `GenerateQrLabelRequest` to `mark_pasted` only (`extra="forbid"`), added `QrScanLookupRequest`, `MatchedQrOrderResponse`, `POST .../qr/lookup`, and `POST .../qr/pickup`.
  - `backend/tests/test_restaurant_portals.py` — verified code-only QR payload, `422` rejection of manual reuse flags, active key collision skip, DB lookup by 6-char code, `404` after delivery deactivation, and post-delivery random reuse by the system.
  - `frontend/src/types/restaurant-portal.ts` — removed `recycled_qr_keys_available` and added `MatchedQrOrder`.
  - `frontend/src/components/restaurant/packing-qr-label-modal.tsx` — removed manual re-allocation UI and order/metadata prose; sticker shows **only** QR SVG and 6-char code.
  - `frontend/src/app/(authenticated)/restaurant/handler/page.tsx` — removed `Recycled QR Keys` KPI card.
  - `frontend/src/app/(authenticated)/restaurant/handler/labels/page.tsx` — added 6-char code DB lookup & pickup handover form; simplified active QR cards.
  - `ARCHITECTURE.md` — updated Sections 4, 5, 7, and 8.
- **Verification:**
  - `backend`: `python -m pytest tests -v` → **92 passed in 15.73s**.
  - `frontend`: `npm test` → **3 passed**; `npm run typecheck` → **passed**; `npm run build` → **33/33 pages generated**.
  - `frontend`: `npx playwright test` → **9 passed, 1 transient mobile timing flake** (`customer-workflow.spec.ts` Allergen test on `mobile-pwa`), which passed immediately on targeted rerun (**1 passed in 25.1s**).

---

## [2026-12-21 13:47 IST] Unified Single Login Page & Role-Aware Workspace Toggle
- **Summary:** Consolidated all logins onto the single `/login` page (redirecting `/restaurant-login` → `/login` and updating all portal sign-in/out links). Authenticated users are automatically routed to their default portal based on server-verified role (`OWNER` → `/restaurant/owner`, `HANDLER` → `/restaurant/handler`, `DELIVERY_PARTNER` → `/delivery/dashboard`, `CUSTOMER` → `/restaurants`). Updated `WorkspaceSwitcher` and fixed a `/restaurant` vs `/restaurants` prefix bug in `WorkspaceProvider` so non-customer roles (`OWNER`, `HANDLER`, `DELIVERY_PARTNER`) see a role-aware toggle (`Customer` ↔ `Owner Portal` / `Handler Portal` / `Delivery Partner`) on both their portal pages **and** Customer pages, while regular `CUSTOMER` accounts continue to see no toggle.
- **Files Modified:**
  - `frontend/src/app/(auth)/login/page.tsx` — unified single login routing, persists initial `twiggy:last_workspace:<userId>`, and fails closed (logs out with error) if a `RESTAURANT` account has no active memberships.
  - `frontend/src/app/(auth)/restaurant-login/page.tsx` — replaced with server `redirect("/login")`.
  - `frontend/src/components/workspace/workspace-switcher.tsx` — hides toggle for `CUSTOMER` accounts; renders role-specific labels (`Customer`, `Owner Portal`, `Handler Portal`, `Delivery Partner`) with `data-testid` attributes.
  - `frontend/src/providers/workspace-provider.tsx` — fixed `/restaurant/` vs `/restaurants` path matching and routed `switchWorkspace("RESTAURANT")` directly to `/restaurant/owner` or `/restaurant/handler`.
  - `frontend/src/components/restaurant/{owner-portal-shell,handler-portal-shell}.tsx` & `frontend/src/app/(authenticated)/restaurant/dashboard/page.tsx` — replaced `/restaurant-login` links/redirects with `/login`.
  - `frontend/src/app/globals.css` — polished `.workspace-switcher` and enabled clean mobile topbar wrapping (`max-width: 1023px`) with zero horizontal overflow.
  - `frontend/e2e/restaurant-portals.spec.ts` — verified `/restaurant-login` → `/login` redirect, single-login auto-routing, and bidirectional `Customer` ↔ `Handler Portal` / `Owner Portal` toggling on desktop and mobile.
  - `frontend/e2e/customer-workflow.spec.ts` — replaced fixed `waitForTimeout(350)` sleeps with `waitForResponse` + `expect.poll` to avoid race conditions against live PostgreSQL.
  - `ARCHITECTURE.md` — updated `workspace-switcher.tsx` and auth routes catalog.
- **Verification:**
  - `frontend`: `npm test` → **3 passed**; `npm run typecheck` → **passed**; `npm run build` → **33/33 pages generated**.
  - `frontend`: `npx playwright test` → **10 passed (1.5m)** across `laptop-chromium` (`1440×900`) and `mobile-pwa` (`390×844`).

---

## [2026-12-21 13:29 IST] Fixed PostgreSQL `GROUP BY` Error & Added Root `npm` DB Scripts
- **Summary:** Fixed `psycopg.errors.GroupingError` in `owner_list_handlers` (`backend/app/modules/restaurants/portal_router.py`) by including all non-aggregated columns in the `GROUP BY` clause (audited all `GROUP BY` queries across `backend/app/`). Added a root `package.json` and `backend/scripts/db.py` CLI supporting `db:init`, `db:generate`, `db:migrate`, `db:seed`, `db:status`, `db:setup`, and `dev:{backend,frontend}` (auto-detecting `backend/.venv/Scripts/python.exe` with `python` fallback).
- **Files Created:**
  - `backend/scripts/db.py` — PostgreSQL/SQLite CLI (`init`, `generate`, `migrate`, `seed`, `status`) with `schema_migrations` tracking.
  - `backend/migrations/20261221_075905_initial_schema.sql` — initial generated PostgreSQL migration snapshot.
  - `package.json` — root npm scripts (`db:init`, `db:generate`, `db:migrate`, `db:seed`, `db:status`, `db:setup`, `dev:backend`, `dev:frontend`).
- **Files Modified:**
  - `backend/app/modules/restaurants/portal_router.py` — fixed `GROUP BY` clause in `owner_list_handlers`.
  - `ARCHITECTURE.md` — documented `backend/scripts/db.py` and root npm scripts.
- **Verification:**
  - `npm run db:init`, `npm run db:generate initial_schema`, `npm run db:migrate`, `npm run db:seed`, `npm run db:status` → all succeeded on live PostgreSQL 19 (`schema_migrations: 1`, `users: 11`, `restaurants: 7`, `menu_items: 42`, `restaurant_memberships: 9`, `orders: 16`, `restaurant_reviews: 8`).
  - Live PostgreSQL execution of fixed `owner_list_handlers` query → returned Raghavendra Rao (3 handled), Kiran Shetty (7 handled, 1 active), Divya Menon (5 handled).
  - `cd backend; python -m pytest tests/test_restaurant_portals.py -q` → **5 passed in 5.25s**.

---

## [2026-12-21 13:08 IST] Seeded Test Restaurant Owner Accounts for All 7 Restaurants
- **Summary:** Added `EXTRA_RESTAURANT_OWNERS` in `backend/app/database/seed.py` so every seeded restaurant has an `OWNER` account (`owner.{dakshin,deccan,hearth,botanical,copper,malabar,saffron}@twiggy.local`, password `TwiggyPass123!`), plus verified `_seed_restaurant_portal_data` runs idempotently even when `arjun@twiggy.local` already exists.
- **Files Modified:**
  - `backend/app/database/seed.py` — added 6 additional `OWNER` users & `restaurant_memberships` for `rest-deccan-dum`, `rest-hearth-crust`, `rest-botanical-bowls`, `rest-copper-tandoor`, `rest-malabar-coast`, and `rest-saffron-crumb`.
  - `ARCHITECTURE.md` — updated seed data description.
- **Verification:**
  - Idempotent double-run `seed_db()` check on isolated temp DB → **7 `OWNER` accounts + 2 `HANDLER` accounts** created cleanly with zero duplicates.
  - `backend/.env` still contains placeholder `YOUR_POSTGRES_PASSWORD`, so live PostgreSQL seeding returns `FATAL: password authentication failed for user "postgres"` until the user sets their local Postgres password in `backend/.env`.
- **Notes / Open Items:**
  - Once the user replaces `YOUR_POSTGRES_PASSWORD` in `backend/.env` (and creates DB `twiggy`), running `python -c "from app.database.db import init_db; from app.database.seed import seed_db; init_db(); seed_db()"` (or starting `uvicorn app.main:app`) will seed all 7 owners directly into PostgreSQL.

---

## [2026-12-21 12:58 IST] Environment Files (`.env` / `.env.example`) & PostgreSQL Database Layer
- **Summary:** Migrated project configuration out of hardcoded code defaults into proper gitignored `.env` / `.env.local` files with committed `.env.example` templates for both backend and frontend, and converted `backend/app/database/db.py` to use **PostgreSQL (`psycopg` 3)** via `DATABASE_URL` as the primary runtime database (while retaining isolated SQLite via explicit `TWIGGY_DB_PATH` for pytest fixtures so automated tests never touch the live database).
- **Files Created:**
  - `backend/.env.example` — template documenting `TWIGGY_ENV`, `TWIGGY_SECRET_KEY`, `TWIGGY_TOKEN_TTL_SECONDS`, `TWIGGY_CORS_ORIGINS`, and `DATABASE_URL`.
  - `backend/.env` — gitignored local env file with freshly generated 64-char hex `TWIGGY_SECRET_KEY` and placeholder `YOUR_POSTGRES_PASSWORD` in `DATABASE_URL`.
  - `frontend/.env.example` — template documenting `BACKEND_ORIGIN` and `NEXT_PUBLIC_GOOGLE_MAPS_API_KEY`.
  - `frontend/.env.local` — gitignored local env file.
- **Files Modified:**
  - `backend/requirements.txt` — added `python-dotenv>=1.0.0` and `psycopg[binary]>=3.2.0`.
  - `backend/app/core/config.py` — loads `backend/.env` via `load_dotenv(..., override=False)` and removes hardcoded secret key / SQLite path defaults.
  - `backend/app/core/security.py` — added `_require_secret_key()` failing loudly if `TWIGGY_SECRET_KEY` is empty.
  - `backend/app/database/db.py` — added `POSTGRES_SCHEMA_SQL`, `_translate_sql_for_postgres()`, `_PgCompatConnection`, `using_postgres()`, `resolve_database_url()`, and Postgres-first `get_connection()` / `init_db()`.
  - `.gitignore` — ignored `*.sqlite3*`.
  - `ARCHITECTURE.md` — updated Sections 4 & 7.
- **Verification:**
  - `backend`: `python -m pytest tests -v` → **92 passed in 19.98s**.
  - SQL translator sanity check → `INSERT INTO users (id) VALUES (%s) ON CONFLICT DO NOTHING` and `SELECT * FROM users WHERE id = %s`.
  - Local PostgreSQL 19 (`postgresql-x64-19`) is running on `127.0.0.1:5432` and requires the user's password (`fe_sendauth: no password supplied`); not bypassed.
- **Notes / Open Items:**
  - User needs to replace `YOUR_POSTGRES_PASSWORD` in `backend/.env`, create the `twiggy` database if not yet created (`CREATE DATABASE twiggy;`), and start FastAPI (`uvicorn app.main:app`) to auto-initialize and seed PostgreSQL.

---

## [2026-12-21 12:10 IST] Separate Restaurant Owner & Kitchen Handler Portals, Backend QR Lifecycle & Cached Credit Settlements
- **Summary:** Implemented the complete Restaurant Owner and Kitchen Handler portals as two strictly separated experiences under `AccountType.RESTAURANT` (server-verified `restaurant_memberships`), with strict API-level financial isolation for handlers, pure-Python backend ISO/IEC 18004 QR SVG generation with unique 6-character alphanumeric pickup keys (deleted on delivery/cancellation and re-allocatable via recycle pool or explicit move), full order lifecycle (`CONFIRMED` -> `PREPARING` -> `PACKED` -> `ORDER_READY` [notifies delivery partners] -> `PICKED_UP` [QR scan verified] -> `DELIVERED` [QR deleted + cached payout]), automatic end-of-day and kitchen-close settlements with a hard cap of 2 early claims per IST business day, multiple handler creation & management, Owner order handling, and interactive SVG business analytics (sales, turnover, profit, margin %, handler throughput, reviews/ratings, top dishes).
- **Files Created:**
  - Backend:
    - `backend/app/modules/restaurants/qr.py` — pure-Python ISO/IEC 18004 QR SVG generator (Byte mode, V1–V4 ECC-M, GF(256) Reed-Solomon, mask evaluation, BCH format bits) + `allocate_qr_for_order`, `release_order_qr_key`, `verify_pickup_qr_scan`.
    - `backend/app/modules/restaurants/portal_service.py` — `get_ist_business_date`, `compute_order_financials`, `ensure_business_day`, `settle_cached_payments`, `sweep_due_eod_settlements`, `record_order_delivered` (`MAX_EARLY_CLAIMS_PER_DAY = 2`).
    - `backend/app/modules/restaurants/portal_router.py` — `/api/restaurant/*` Handler (dedicated non-financial Pydantic schemas) and Owner (`require_restaurant_owner`, `HANDLER` -> `403`) endpoints.
    - `backend/tests/test_restaurant_portals.py` — 5 end-to-end test suites covering financial isolation, QR lifecycle/deletion/re-allocation, multiple handler creation & deactivation, max-2 early claims (`409`), kitchen-close auto-credit, and EOD sweep.
  - Frontend:
    - `frontend/src/types/restaurant-portal.ts` — separated Handler and Owner TypeScript DTOs.
    - `frontend/src/app/(auth)/restaurant-login/page.tsx` — Partner portal login with demo Owner (`owner.dakshin@twiggy.local`) and Handler (`handler.kiran@twiggy.local`) quick-fill buttons.
    - `frontend/src/components/restaurant/packing-qr-label-modal.tsx` — thermal-style printable packing label with backend SVG QR, 6-char key, allergen callout, `Mark Order Ready`, counter pickup scan verification, and key re-allocation controls.
    - `frontend/src/components/restaurant/handler-portal-shell.tsx` & `owner-portal-shell.tsx` — strictly separated navigation shells (`Kitchen Open/Closed` auto-settlement toggle on Owner shell; zero financial UI on Handler shell).
    - `frontend/src/components/restaurant/owner-analytics-charts.tsx` — interactive SVG trend chart (Turnover / Profit / Margin % / Orders, Today / 7d / 30d, hover/click inspector), handler throughput comparison bars, star rating & reviews breakdown, and top dishes table.
    - `frontend/src/app/(authenticated)/restaurant/handler/{layout,page}.tsx`, `labels/page.tsx`, `menu/page.tsx`.
    - `frontend/src/app/(authenticated)/restaurant/owner/{layout,page}.tsx`, `orders/page.tsx`, `handlers/page.tsx`, `settlements/page.tsx`, `menu/page.tsx`.
    - `frontend/e2e/restaurant-portals.spec.ts` — Playwright E2E covering Handler isolation, full QR packing/pickup/delivery lifecycle, Owner interactive charts, handler creation, and settlements meter across laptop and mobile.
- **Files Modified:**
  - Backend: `app/database/db.py` (8 new tables + safe `orders` table-rebuild migration + idempotent column additions), `app/core/authorization.py` (DB-backed `require_restaurant_membership` & `require_restaurant_owner`), `app/modules/auth/{schemas,router}.py` (`restaurant_memberships` summary), `app/modules/orders/router.py` (`PACKED`/`ORDER_READY` stages, QR release on cancel, WS respects active handler state & calls `record_order_delivered`), `app/database/seed.py` (Owner, 2 Handlers, separate seed customer `kavya.seed@twiggy.local` with 12 historical `CREDITED` orders, 2 today `CACHED` orders, 2 live tickets, 8 reviews), `app/main.py` (mounts `restaurant_portal_router`), `tests/test_authorization_dependencies.py` (updated for DB-backed RBAC).
  - Frontend: `src/types/auth.ts`, `src/providers/auth-provider.tsx` (`login()` returns `AuthUser` with `restaurantMemberships`), `src/app/(auth)/login/page.tsx` (role-aware redirect), `src/components/customer/customer-shell.tsx` (renders `<WorkspaceSwitcher />`, which returns `null` for `CUSTOMER`), `src/app/(authenticated)/restaurant/{layout,dashboard,orders,analytics,staff,menu,settings}/page.tsx` (clean redirects without double headers), `src/app/globals.css` (portal, QR label, chart & responsive styles).
  - Docs: `ARCHITECTURE.md` (updated Sections 3, 4, 5, 7, 8).
- **Verification:**
  - `backend`: `python -m pytest tests -v` → **92 passed in 9.52s**.
  - `frontend`: `npm test` → **3 passed** (pre-existing `MODULE_TYPELESS_PACKAGE_JSON` warning unchanged); `npm run typecheck` → **passed**; `npm run build` → **33/33 pages generated** (after stopping stale `next dev` process tree PIDs `28016`/`32236`/`21944` and old `uvicorn` PID `34668`).
  - `frontend`: `npx playwright test` → **10 passed (47.9s)** across `laptop-chromium` (`1440×900`) and `mobile-pwa` (`390×844`).
- **Notes / Open Items:**
  - Ready to proceed to the **Delivery Partner** portal phase next.
  - Real payment gateway integration remains simulated and labeled honestly.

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
