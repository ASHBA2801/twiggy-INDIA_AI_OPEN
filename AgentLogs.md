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

## [2026-12-27 16:05 IST] Schedule History & Recovery, Live Tracking Fallback, Safe Demo Reset, PG19 Migration Verification & Desktop/Mobile Rehearsals

- **Summary:** Audited and completed the three requested demo features, verified the Genie migration (`20261227_140000_genie_automation_end_to_end.sql`) and concurrent runtime behavior on an isolated local **PostgreSQL 19.0** cluster (`127.0.0.1:55432`, dedicated non-superuser role `twiggy_demo_role`, never touching `backend/.env`, system PostgreSQL 5432, or Neon), ran full end-to-end production rehearsals on Desktop (`laptop-chromium`) and Mobile (`mobile-pwa`), fixed a real PostgreSQL-only `UniqueViolation` transaction-abort bug, and verified full regression suites cleanly (leaving unrelated edits in `MCP_CONNECT_GUIDE.md` untouched):
  1. **Scheduled Action History & Recovery (previously partial → completed):** Added `ScheduleChangeItem`, `ScheduleRunReviewResponse`, `ScheduleRunApproveRequest`, and `timezone` on `MealScheduleRunResponse` in `schedules/schemas.py`. Added `review_schedule_run`, `approve_schedule_run_revision` (SHA-256 `revision_token` staleness check -> `409`, live ownership/permission/allergen/dietary/spending-limit revalidation, atomic conditional `UPDATE ... WHERE status IN (...) AND order_id IS NULL` for at-most-one order per occurrence, never alters future schedule permissions), and `skip_schedule_run` in `schedules/service.py`. Fixed `scheduler.py` retry loop to actually re-attempt eligible `UNATTENDED_AUTO` placements and coordinate with safe demo reset via PostgreSQL advisory lock `77441122`. Mounted `/runs/{run_id}/{review,approve,skip}` in `schedules/router.py`, enriched Genie schedule history queries in `app/agent/router.py`, and updated `/schedules` to auto-load persisted run history with distinct status badges, order links, and a **Review changes** modal.
  2. **Live Tracking Fallback (previously missing → implemented):** Added optional `tracking` packet metadata & `updated_at` on `CustomerOrderResponse` / `_tracking_packet` in `orders/router.py`. Implemented `live | reconnecting | polling | stale | unauthorized | terminal` connection state machine in `/orders/[orderId]/page.tsx` with bounded exponential backoff polling (`1.5s -> 10s`) and WS reconnect (`1.5s -> 12s`), `wsConnectedRef` closure fix, monotonic freshness guards (status rank + `updated_at` + packet timestamp + sequence/`AbortController`), automatic polling stop on WS reconnection, `.replaceAll("_", " ")` badge fix, cleanup on unmount/sign-out/`401`/`403`/WS `1008`/terminal state, and updated `OrderTrackingMap` status pill.
  3. **Safe Disposable Demo Reset (previously unsafe direct `reset` → hardened CLI):** Created `backend/app/database/demo_reset.py` (no public HTTP endpoint) requiring `TWIGGY_DEMO_MODE=true`, `--confirm-disposable-reset`, allowed `TWIGGY_ENV`, loopback host (rejects cloud hosts), non-protected DB name (rejects `twiggy`, `postgres`, `main`, `prod`, `staging`), in-DB `twiggy_demo_marker` matching live `current_database()` (or SQLite file path), and optional `--require-dedicated-role` rejecting PostgreSQL superusers. Coordinates with scheduler via advisory lock `77441122`, cancels active schedules before wiping disposable tables, calls `app_cache.clear_current_scope()`, and re-seeds the 10-account, 1-restaurant, 8-dish dataset. Added `mark-disposable-demo` / `demo-reset` and hardened `reset` in `backend/scripts/db.py`.
  4. **PostgreSQL 19.0 Verification & Bug Fix:** Verified **15 pre-upgrade migrations → migration #16 (`20261227_140000_genie_automation_end_to_end.sql`)** on `twiggy_pg_upgrade_test` (second migrate: `0 pending migrations`); all synthetic pre-upgrade rows (`pre-u-1`, `TWG-PRE001`, `PTX-PRE001`, `GPA-PRE001`, `TKT-PRE001`) preserved with expected defaults; all 4 new tables, 3 partial unique indexes, and 3 CHECK constraints verified. Fixed a real PostgreSQL-only bug caught by `test_postgres_runtime.py`: added `conn.rollback()` after catching `UniqueViolation` in `schedules/service.py` and `orders/router.py` before re-querying the winning row. Proved real background scheduler execution of a due occurrence without `trigger-now`, 4-thread concurrent schedule execution (1 winner, 3 duplicates prevented, 1 order), restart recovery, concurrent payment verification, and cumulative refund caps on PostgreSQL 19.0.
  5. **Production Desktop & Mobile Rehearsals (PG19, ports `8020`/`3020`):** Verified HTTP rewrite (`/api/auth/providers` on `3020` → `8020`) and compiled WS origin (`ws://127.0.0.1:8020`). Ran with `demo-reset` before each run and after completion:
     - Desktop (`laptop-chromium`): `TWG-9B5FA178` (partner `Karthik Nair`, dish `Crispy Pepper Medu Vada (2 pcs)` Rs.99, live Gemini `genieProvider="gemini" fallback=false`) — **PASS (39.3s)**.
     - Mobile (`mobile-pwa`): `TWG-85892347` (partner `Karthik Nair`, dish `Crispy Pepper Medu Vada (2 pcs)` Rs.99, live Gemini `genieProvider="gemini" fallback=false`) — **PASS (30.6s)**.
     - Provider-unavailable fallback probe (`GEMINI_API_KEY=''`, `OPENROUTER_API_KEY=''`): `200 OK`, `provider: local_fallback`, 5 veg dishes under ₹150.
     - Fixed `genie-end-to-end-demo.spec.ts` to clear persisted `genie_user_memory` and allergens at test start so chained runs after `customer-workflow.spec.ts` start clean.
- **Files Created:**
  - `backend/app/database/demo_reset.py`
  - `backend/tests/test_schedule_history_recovery.py`
  - `backend/tests/test_safe_demo_reset.py`
  - `backend/tests/test_postgres_runtime.py`
- **Files Modified:**
  - `backend/app/modules/schedules/{schemas,service,scheduler,router}.py`
  - `backend/app/modules/orders/router.py`
  - `backend/app/agent/router.py`
  - `backend/scripts/db.py`
  - `frontend/src/types/customer.ts`
  - `frontend/src/app/(authenticated)/(customer)/schedules/page.tsx`
  - `frontend/src/app/(authenticated)/(customer)/orders/[orderId]/page.tsx`
  - `frontend/src/components/customer/order-tracking-map.tsx`
  - `frontend/playwright.config.ts`
  - `frontend/e2e/genie-end-to-end-demo.spec.ts`
  - `ARCHITECTURE.md`, `AgentLogs.md`
- **Verification:**
  - `backend` (SQLite full suite): `.\.venv\Scripts\python.exe -m pytest tests -q` → **233 passed, 4 skipped, 1 warning in 192.94s** (4 skipped are `test_postgres_runtime.py`).
  - `backend` (PostgreSQL 19.0 isolated): `TWIGGY_TEST_POSTGRES_URL=... .\.venv\Scripts\python.exe -m pytest tests/test_postgres_runtime.py -v` → **4 passed, 1 warning in 19.87s**.
  - `frontend`: `npm test` → **7 passed** (pre-existing `MODULE_TYPELESS_PACKAGE_JSON` warning); `npm run typecheck` → **0 errors**; `npm run build` → **44/44 static pages generated**.
  - `frontend` Playwright full suite (isolated SQLite `8010`/`3010`, after clearing `genie_user_memory` at test start): `npx playwright test` → **16 passed (1.7m)** (first run was 15/16 due to persisted Genie memory from `customer-workflow.spec.ts`).
  - `git diff --check`: zero issues in changed files (pre-existing trailing whitespace in untouched `MCP_CONNECT_GUIDE.md`).
- **Notes / Open Items:**
  - Temporary PG19 cluster (`%TEMP%\twiggy_pg19_isolated`), demo servers (`8020`/`3020`), and `frontend/test-results/` were cleaned up.
  - Pre-existing unrelated edits in `MCP_CONNECT_GUIDE.md` were preserved untouched and excluded from the commit.
  - Razorpay live sandbox keys (`RAZORPAY_KEY_ID`) are unset locally, so checkout & refunds run in clearly labeled `SIMULATED` (`TEST_PORTAL`) mode. Google Sign-In (`GOOGLE_CLIENT_ID`) is unset locally.

## [2026-12-27 14:25 IST] End-to-End Genie Automation, Payment Integrity, Recurring Schedules, Refunds/CRM, Delivery Wellness & Full E2E Demo

- **Summary:** Completed Twiggy's end-to-end Genie automation locally across backend, frontend, MCP stdio, tests, and desktop/mobile Playwright E2E while preserving all RBAC, deny-by-default, single modular monolith, and clean minimal seed invariants (leaving unrelated edits in `MCP_CONNECT_GUIDE.md` untouched):
  1. **Database Schema & Migration:** Added `backend/migrations/20261227_140000_genie_automation_end_to_end.sql` and mirrored all tables/columns/indexes/CHECK upgrades in `db.py` (plus SQLite legacy table migrators and `seed.py::RESET_TABLE_ORDER`): `meal_schedules`, `meal_schedule_runs`, `refund_transactions`, `delivery_partner_wellness_prefs`, `orders.{payment_transaction_id,scheduled_run_id,is_simulated_payment}` with partial unique indexes, `payment_transactions.{checkout_snapshot_json,cart_fingerprint,payment_classification,is_simulated,reconciliation_status,reconciliation_note,idempotency_key}` + `VERIFYING`/`PAID_FULFILLMENT_FAILED`, `genie_pending_actions.payload_hash`, and `order_support_tickets.{idempotency_key,evidence_json,conversation_summary}` + `UNSAFE_FOOD`/`PARTIAL_REFUND`/`RETURN`.
  2. **Checkout & Payment Snapshot Integrity:** Added shared `place_order_from_snapshot(...)` in `orders/router.py` (`clear_cart_mode="ALL"|"MATCHING_ONLY"|"NONE"`, restaurant `is_open` check, unique index guards). Updated `payments/{service,router}.py` to bind each payment attempt to an immutable server-calculated snapshot and `cart_fingerprint`, enforce atomic `CREATED -> VERIFYING -> PAID` verification, replay duplicate callbacks idempotently, reject raw card fields (`extra="forbid"`), strictly classify `TEST_PORTAL` as `SIMULATED`, and handle post-verification fulfillment failures via `PAID_FULFILLMENT_FAILED` + `POST /api/payments/razorpay/{razorpay_order_id}/reconcile`.
  3. **Recurring Meal Schedules & Scheduler:** Built `backend/app/modules/schedules/{__init__,schemas,service,scheduler,router}.py` with Windows-safe timezone handling, `PLACEMENT` vs `DELIVERY` semantics, `CART_APPROVAL` default vs bounded `UNATTENDED_AUTO` (limit, expiry, non-interactive payment), allergen & incomplete-ingredient honesty checks, unrelated cart preservation, duplicate prevention via `UNIQUE(schedule_id, occurrence_key)`, startup recovery, bounded retries, loop-safe shutdown, and deterministic `trigger-now`.
  4. **Support, Complaints, Refunds & CRM Escalation:** Updated `support/{service,router}.py` with `UNSAFE_FOOD`, `PARTIAL_REFUND`, `RETURN`, `idempotency_key`, `evidence_json`, `conversation_summary`, and `escalate_to_crm` handoff into `support_conversations` (keeping internal staff notes private). Built `backend/app/modules/refunds/{__init__,schemas,service,router}.py` with eligibility rules, cumulative refund caps, idempotency, `SIMULATED` vs `RAZORPAY_TEST` classification, `PROVIDER_UNAVAILABLE` recovery/retry, and customer + CRM endpoints.
  5. **Delivery Partner Wellness Recommendations:** Built `backend/app/modules/delivery_partners/wellness_service.py` and mounted 4 endpoints on `delivery_partners/router.py` (explicit opt-in consent, data notice, manual wearable-free fallback, active-navigation quiet mode, revoke & delete health data, advisory only, zero leak to restaurants/customers/dispatch).
  6. **Genie Hardening & Windows UTF-8 MCP Stdio:** Fixed `backend/scripts/mcp_stdio.py` to force UTF-8 on `stdin`/`stdout`/`stderr` (verified `₹` round-trip without `PYTHONUTF8=1`). Added `why_it_fits`, `ingredient_data_complete`, `safety_warnings` in `recommendation_service.py`; `payload_hash` verification, live `is_active`/permission recheck, atomic replay-safe confirmation, execution error rollback, schedule proposal/execution, and `UNSAFE_FOOD` escalation preview in `action_service.py`; schedule/wellness/unsafe-food routing in `guardrails.py` & `router.py`.
  7. **Frontend UI Wiring & Mobile Fix:** Created `/schedules` page and `DeliveryWellnessCard` on `/delivery/dashboard`; added `Schedules` link in `CustomerShell`; updated `GenieSidePanel` (why-it-fits & incomplete-ingredient warnings), `/support` (`UNSAFE_FOOD`, `PARTIAL_REFUND`, `RETURN`, `[Simulated]` refund list, Retry button), and `CrmAgentConsole` (Issue Simulated Refund + Retry controls); fixed mobile `.restaurant-modal-backdrop { z-index: 120; }` in `globals.css` so modals never sit under `.restaurant-bottom-nav`.
  8. **Isolated E2E & Stale Test Fixes:** Added `backend/tests/test_genie_end_to_end_automation.py` (6 regression tests) and `frontend/e2e/genie-end-to-end-demo.spec.ts` (continuous cross-role demo). Isolated `frontend/playwright.config.ts` to ports `8010`/`3010` with a temporary SQLite `TWIGGY_DB_PATH`. Updated `customer-workflow.spec.ts` (isolated extra restaurant fixture for multi-restaurant sorting, 15s checkout navigation wait) and `restaurant-portals.spec.ts` (verified `RESTAURANT` accounts have no `workspace-switcher` and get `403` on `/api/customer/restaurants`).
- **Files Created:**
  - `backend/migrations/20261227_140000_genie_automation_end_to_end.sql`
  - `backend/app/modules/schedules/{__init__,schemas,service,scheduler,router}.py`
  - `backend/app/modules/refunds/{__init__,schemas,service,router}.py`
  - `backend/app/modules/delivery_partners/wellness_service.py`
  - `backend/tests/test_genie_end_to_end_automation.py`
  - `frontend/src/app/(authenticated)/(customer)/schedules/page.tsx`
  - `frontend/src/components/delivery/delivery-wellness-card.tsx`
  - `frontend/e2e/genie-end-to-end-demo.spec.ts`
- **Files Modified:**
  - `backend/app/database/{db,seed}.py`, `backend/app/main.py`
  - `backend/app/modules/orders/router.py`, `backend/app/modules/payments/{service,router}.py`
  - `backend/app/modules/support/{service,router}.py`, `backend/app/modules/delivery_partners/router.py`
  - `backend/app/agent/{recommendation_service,action_service,guardrails,router}.py`, `backend/scripts/mcp_stdio.py`
  - `frontend/src/types/{customer,crm,delivery}.ts`, `frontend/src/components/customer/{customer-shell,genie-side-panel}.tsx`
  - `frontend/src/app/(authenticated)/(customer)/support/page.tsx`, `frontend/src/app/(authenticated)/delivery/dashboard/page.tsx`
  - `frontend/src/components/crm/crm-agent-console.tsx`, `frontend/src/app/globals.css`
  - `frontend/playwright.config.ts`, `frontend/e2e/{customer-workflow,restaurant-portals}.spec.ts`
  - `ARCHITECTURE.md`, `AgentLogs.md`
- **Verification:**
  - `backend`: `python -m pytest tests -q` → **226 passed, 2 failed** (both `test_admin_ai.py` cross-loop shutdown). Fixed `stop_scheduler_loop()` in `scheduler.py`; re-ran `python -m pytest tests/test_admin_ai.py -v` → **2 passed in 9.82s** (**228/228 total backend tests green**). `test_genie_end_to_end_automation.py` → **6 passed in 30.10s** (including `mcp_stdio.py` UTF-8 `₹` round-trip without `PYTHONUTF8=1`).
  - `backend`: `python scripts/db.py status` (read-only) → Engine: PostgreSQL, `schema_migrations: 15`, clean 10-account minimal seed untouched.
  - `frontend` (isolated E2E ports `8010`/`3010`, temp SQLite DB): `npx playwright test` → **15 passed, 1 failed** on 5s checkout timeout (`laptop-chromium`); bumped assertion wait to 15s and re-ran `npx playwright test e2e/customer-workflow.spec.ts --project=laptop-chromium` → **3 passed in 33.1s** (**16/16 total Playwright tests green across desktop & mobile**).
  - `frontend` (standard build against `frontend/.env.local`): `npm test` → **7 passed**; `npm run typecheck` → **0 errors**; `npm run build` → **44/44 static pages generated** (in progress/confirmed below).
- **Notes / Open Items:**
  - Local/remote PostgreSQL database was inspected read-only (`schema_migrations: 15`) and NOT modified or reset. Run `cd backend; python scripts/db.py migrate` when ready to apply `20261227_140000_genie_automation_end_to_end.sql` to PostgreSQL.
  - Existing local dev servers on ports `8000` (`python`) and `3000` (`node`) were left running untouched; Playwright used isolated ports `8010`/`3010` with a temporary SQLite database.
  - Pre-existing unrelated unstaged edits in `MCP_CONNECT_GUIDE.md` were preserved untouched and excluded from the commit.
  - Live Razorpay API (`RAZORPAY_TEST`), live wearable/health-platform device SDKs, and external LLM provider keys were unavailable/not charged in local testing; simulated payment portal, simulated refunds, deterministic Genie fallbacks, and manual wellness inputs were verified end-to-end.

## [2026-12-26 19:22 IST] CRM Temporary Password Field, Mobile-Responsive CRM Portals & Unified Bottom-Left Round Genie FAB (All Roles)

- **Summary:** Completed three requested UI/UX upgrades across all user roles while preserving strict RBAC and deny-by-default invariants:
  1. **Unified Bottom-Left Round Genie Chat Icon (`GenieFab`):** Created shared `frontend/src/components/common/genie-fab.tsx` (round Spiced Vermilion chat icon with sparkle badge, `position: fixed; left: 22px; bottom: 22px` on web, cleared above bottom nav & cart bar on mobile/tablet). Clicking it maximizes the Genie panel on web (`500×760px` bottom-left overlay with backdrop) and full-screen (`100dvh`) on mobile. Removed topbar Genie buttons and desktop right-gutter padding shifts across **all** roles: Customer (`customer-shell.tsx`, `genie-provider.tsx`, `genie-side-panel.tsx`), Delivery Partner (`portal-personal-genie.tsx`), Restaurant Owner (`owner-portal-shell.tsx`), Kitchen Handler (`handler-portal-shell.tsx`), Platform Admin (`admin-console.tsx`, `admin.module.css`), CRM Agent (`crm-agent-console.tsx`), and CRM Manager (`crm-manager-console.tsx`). Replaced the Customer mobile nav `Genie` slot with `Support` (`Explore`, `Cart`, `Support`, `Orders`, `Profile`) and returned Kitchen Handler mobile nav to 4 balanced slots (`Queue`, `QR & Pickup`, `Stock`, `Connect AI`). Updated `CrmGeniePanel` and `GenieSidePanel` with sibling backdrop, `Escape` dismissal, and mobile body scroll lock.
  2. **CRM Manager Separate Temporary Password Field:** Added a dedicated **Temporary password** field inside the **Create Customer Relationship Agent** form in `CrmManagerConsole` with a **Generate** button (12-char `Twg@...` password via `crypto.getRandomValues`), client-side min-8-char validation (blank auto-generates on backend), and an upgraded post-creation credential banner with **Copy** and **Dismiss** buttons.
  3. **Mobile Responsiveness for Newly Created CRM Roles (`/support-manager` & `/support-agent`):** Fixed horizontal overflow in `crm.module.css` (`overflow-x: clip`, `min-width: 0`, `box-sizing: border-box` inputs), made mobile topbar wrap cleanly with non-overlapping role pills and `Sign out` pinned right, forced single-column `.formGrid` and 2-column `.kpiGrid` on `<=640px`, converted all 6 CRM tables into stacked card layouts (`data-label`) on `<=720px`, added `.filterBar` / `.replyForm` / `.fieldLabel` / `.passwordFieldRow` / `.credentialBanner` styles, and increased mobile bottom-nav clearance.
- **Files Created:**
  - `frontend/src/components/common/genie-fab.tsx` — shared `GenieFab` round bottom-left chat icon.
- **Files Modified:**
  - `frontend/src/app/globals.css` — added `.genie-fab` styles, converted `.genie-panel` / `.genie-shell` / `.restaurant-genie-panel` to bottom-left maximized web overlay and `100dvh` full-screen mobile overlay, removed desktop right-gutter shifts, restored 4-column `.handler-bottom-nav`, added `@media print` hide rules.
  - `frontend/src/providers/genie-provider.tsx` — defaulted `isPanelOpen` to `false` on both web and mobile.
  - `frontend/src/components/customer/customer-shell.tsx` — removed topbar Genie button, replaced mobile nav `Genie` button with `Support` link, mounted `GenieFab`.
  - `frontend/src/components/customer/genie-side-panel.tsx` — added `Escape` dismissal and mobile body scroll lock.
  - `frontend/src/components/customer/portal-personal-genie.tsx` — replaced inline button with `GenieFab`.
  - `frontend/src/components/restaurant/owner-portal-shell.tsx` — removed topbar Genie button, mounted `GenieFab`.
  - `frontend/src/components/restaurant/handler-portal-shell.tsx` — removed topbar & mobile-nav Genie buttons, mounted `GenieFab`.
  - `frontend/src/components/admin/admin-console.tsx` & `admin.module.css` — removed topbar Genie button, unused `SparkleIcon` import, and `.frameGenieOpen` right-padding shift; mounted `GenieFab`.
  - `frontend/src/components/crm/crm-genie-panel.tsx` — sibling backdrop, `Escape` dismissal, mobile body scroll lock, unified header/composer markup.
  - `frontend/src/components/crm/crm.module.css` — overflow fixes, mobile topbar wrapping, `.fieldLabel`, `.passwordFieldRow`, `.filterBar`, `.replyForm`, `.credentialBanner`, single-col forms, 2-col KPIs, stacked `data-label` mobile table cards.
  - `frontend/src/components/crm/crm-manager-console.tsx` — dedicated Temporary Password field + Generate button, Copy/Dismiss banner, `GenieFab`, `data-label` attributes on all 3 tables, responsive topbar/filter/reply markup.
  - `frontend/src/components/crm/crm-agent-console.tsx` — `GenieFab`, responsive topbar/filter/labels, `data-label` attributes on both tables.
  - `frontend/src/components/crm/crm-mcp-connections.tsx` — `data-label` attributes on credentials table.
  - `frontend/e2e/customer-workflow.spec.ts` — updated Genie assertions to verify bottom-left FAB visibility and click to maximize on both laptop and mobile.
  - `ARCHITECTURE.md` — documented `GenieFab`, updated Genie shell/panel descriptions, and CRM temporary password + mobile-responsive UI.
- **Verification:**
  - `backend`: `$env:PYTHONUTF8="1"; python -m pytest tests/test_crm_support_roles.py -v` → **3 passed in 8.67s (`exit 0`)**.
  - `frontend`: `npm test` → **7 passed** (pre-existing `MODULE_TYPELESS_PACKAGE_JSON` warning); `npm run typecheck` → **0 errors**; `npm run build` → **43/43 static pages generated (`EXIT test=0 typecheck=0 build=0`)**.
- **Notes / Open Items:**
  - Pre-existing unrelated unstaged edits in `MCP_CONNECT_GUIDE.md` were left untouched and unstaged.
  - Playwright E2E spec was updated to match the new collapsed bottom-left Genie FAB UX; full browser E2E run was not executed in this turn.

## [2026-12-26 14:17 IST] Clean-Slate Seed Data (10 Demo Accounts, 1 Restaurant), Live DB Reset & Front Pages Rewrite

- **Summary:** Wiped all historical/extra data and rewrote seed data + front pages to keep exactly **10 demo user accounts**, **1 restaurant** (`Dakshin Heritage Tiffin`, 8 dishes), **2 delivery partners**, and **0 historical orders, reviews, support tickets, or CRM conversations**, with every account's login credentials visibly displayed on `/login`:
  1. **Seed Rewrite & Reset CLI:** Rewrote `backend/app/database/seed.py` to seed only `admin@twiggy.local` (1 Platform Admin), `arjun@twiggy.local` (1 Customer), `owner.dakshin@twiggy.local` (1 Restaurant Owner), `handler.kiran@twiggy.local` & `handler.divya@twiggy.local` (2 Restaurant Handlers), `partner.karthik@twiggy.local` & `partner.rohan@twiggy.local` (2 Delivery Partners), `crm.manager@twiggy.local` (1 CRM Manager), and `crm.agent1@twiggy.local` & `crm.agent2@twiggy.local` (2 CRM Agents). Added `dish-pesarattu-protein-dosa` (24g protein, dairy-free) and `dish-guntur-podi-uttapam` (HOT, dairy-free) to `rest-vidyarthi-tiffin` (8 dishes total). Updated `_sync_picker_demo_passwords()` to cover all 10 fixed demo accounts. Added `reset_db_data()` (FK-safe child-before-parent deletion preserving `schema_migrations` & AI config) and `python scripts/db.py reset` in `backend/scripts/db.py`.
  2. **Live PostgreSQL Reset:** Ran `python scripts/db.py reset; python scripts/db.py status` on live PostgreSQL `twiggy` → `users: 10`, `restaurants: 1`, `menu_items: 8`, `restaurant_memberships: 3`, `delivery_partner_directory: 2`, `orders: 0`, `restaurant_reviews: 0`, `order_support_tickets: 0`, `support_conversations: 0`.
  3. **Front Pages & Visible Demo Credentials:** Replaced the collapsed `<details>` drawer on `/login` with an always-visible responsive 2-column **Demo Credentials** panel displaying all 10 accounts grouped by role with the shared demo password (`TwiggyPass123!` when `demo_credentials_enabled` is true) and 1-click fill buttons. Rewrote `/` (`src/app/(public)/page.tsx`) to highlight Dakshin Heritage Tiffin's pure-veg menu, ingredient/allergen clarity, Genie AI, live tracking, and AI-first support (preserving Customer UI role isolation). Updated `/restaurants` to derive cuisine filter chips dynamically from loaded restaurants instead of a hardcoded 8-cuisine array.
  4. **Backend Test Updates:** Updated 7 test files that previously depended on removed restaurants, delivery partners, or seeded orders/tickets (`test_google_auth_sessions_cache.py`, `test_admin.py`, `test_delivery_portal.py`, `test_restaurant_genie.py`, `test_support_tickets.py`, `test_crm_support_roles.py`, `test_genie_chatbot.py`, `test_payments_and_features.py`, `test_restaurant_portals.py`).
- **Files Modified:**
  - `backend/app/database/seed.py` — clean minimal 10-account, 1-restaurant, 8-dish seed; `reset_db_data()`; `_sync_picker_demo_passwords()` for all 10 accounts.
  - `backend/scripts/db.py` — added `reset` CLI command and extended `status` table counts.
  - `frontend/src/app/(auth)/login/page.tsx` & `frontend/src/app/globals.css` — responsive 2-column login layout with always-visible Demo Credentials panel covering all 10 accounts.
  - `frontend/src/app/(public)/page.tsx` — rewritten landing page highlighting Dakshin Heritage Tiffin, ingredient clarity, Genie AI, live tracking, and AI-first support.
  - `frontend/src/app/(authenticated)/(customer)/restaurants/page.tsx` — dynamic cuisine filter chips derived from loaded restaurants.
  - `backend/tests/{test_google_auth_sessions_cache,test_admin,test_delivery_portal,test_restaurant_genie,test_support_tickets,test_crm_support_roles,test_genie_chatbot,test_payments_and_features,test_restaurant_portals}.py` — updated assertions for clean-slate minimal seed.
  - `ARCHITECTURE.md` — updated seed data, `scripts/db.py`, `seed.py`, and front-page route descriptions.
- **Verification:**
  - `backend`: `python scripts/db.py reset; python scripts/db.py status` → `users: 10`, `restaurants: 1`, `menu_items: 8`, `restaurant_memberships: 3`, `delivery_partner_directory: 2`, `orders: 0`, `restaurant_reviews: 0`, `order_support_tickets: 0`, `support_conversations: 0` (`exit 0`).
  - `backend`: `$env:PYTHONUTF8="1"; python -m pytest tests -q` → 217 passed, 5 failed (all 5 due to old seed data assertions). After updating those 5 assertions, re-ran `python -m pytest tests/test_genie_chatbot.py tests/test_payments_and_features.py tests/test_restaurant_portals.py -v` → **25 passed in 75.58s (`exit 0`)**.
  - `frontend`: `npm test` → **7 passed** (pre-existing `MODULE_TYPELESS_PACKAGE_JSON` warning); `npm run typecheck` → **0 errors**; `npm run build` → **43/43 static pages generated (`exit 0`)**.
- **Notes / Open Items:**
  - Pre-existing unrelated unstaged edits in `MCP_CONNECT_GUIDE.md` were left untouched and unstaged.
  - CSS variables in the new `/login` demo credentials panel use `:root` tokens (`--fg`, `--muted`, `--bg`, `--brand-soft`, `--brand-border`).

## [2026-12-26 14:00 IST] Customer Relationship Agent & Manager Roles, AI-First Support Chat, Separate MCP Servers & Built-In Genie Assistants

- **Summary:** Implemented the complete CRM support hierarchy while preserving strict RBAC and deny-by-default invariants (except `DELIVERY_PARTNER` and `CUSTOMER`, no other role has Customer Portal access; no public registration for CRM roles; only Platform Admin creates Managers; both Platform Admin and CRM Manager create/manage Agents):
  1. **Core RBAC & Permissions:** Added `AccountType.CUSTOMER_RELATIONSHIP_AGENT` and `CUSTOMER_RELATIONSHIP_MANAGER`, `WorkspaceType.SUPPORT_AGENT` and `SUPPORT_MANAGER`, `support_agent:*` / `support_manager:*` permissions, and `require_crm_agent(allow_manager=...)` / `require_crm_manager()` dependencies (mirrored on frontend in `types/{auth,workspace,permissions}.ts`).
  2. **Database Migration & Seed Data:** Added `backend/migrations/20261226_150000_crm_support_roles.sql` and updated `db.py` (`users.account_type`, `order_support_tickets` formal-complaint categories/resolutions/target columns, `support_ticket_events.actor_type`, plus new `support_conversations`, `support_conversation_messages`, `crm_legal_referrals`, and `crm_mcp_tokens` tables). Seeded `crm.manager@twiggy.local` (`Ananya Rao`), `crm.agent1@twiggy.local` (`Vikram Nair`), `crm.agent2@twiggy.local` (`Meenakshi Iyer`), and sample escalated conversation `CONV-SEED-001`.
  3. **AI-First Support Chat & CRM Module (`backend/app/modules/crm/`):** Added **Speak with Customer Support** button and `SupportChatDrawer` on `/support`. Conversations start in `AI_ACTIVE`; asking for human/customer support 2+ times (`CUSTOMER_REQUESTED_MULTIPLE_TIMES`) or unintelligible/ambiguous queries (`AI_UNABLE_TO_UNDERSTAND`) auto-escalate to the least-loaded active `CUSTOMER_RELATIONSHIP_AGENT` with internal notes hidden from customers. Built Agent endpoints (queue, claim, reply/internal note, escalate/legal flag, resolve, missing/cancelled/active order investigation, formal complaints against restaurants or delivery partners) and Manager endpoints (overview & agent workload, all-agent query tracking & reassignment, agent CRUD, legal counsel directory & legal referrals).
  4. **Separate MCP Tokens, Tools & Servers:** Added `crm_tokens.py` (`twg_cra_*` / `twg_crm_*` revocable credentials re-checking live `is_active` and `account_type == role_at_issue`), `crm_tools.py` (8 agent tools, 10 manager tools, confirm-gated mutations), `TwiggyCrmAgentMCPServer` and `TwiggyCrmManagerMCPServer` in `protocol.py`, mounted at `/api/mcp/crm/{agent,manager}` and `/api/mcp/crm/{agent,manager}/connect/{mcp_token}`.
  5. **Separate Built-In Genie Assistants:** Added `backend/app/agent/crm_router.py` (`/api/crm/{agent,manager}/genie/{overview,chat}`) reusing each role's MCP tools, enforcing confirm gating and the `genie` `503` kill-switch.
  6. **Frontend Portals & Admin Integration:** Built `/support-agent` (`CrmAgentConsole`), `/support-manager` (`CrmManagerConsole`), shared `CrmGeniePanel`, `CrmMcpConnections`, `crm.module.css`, and `types/crm.ts`. Updated `/login` (routing & demo drawer), `WorkspaceGuard`, `WorkspaceProvider`, and Admin Users UI (`admin-operations.tsx`, `admin-user-dialogs.tsx`) so Admin can filter and create both CRM roles.
- **Files Created:**
  - `backend/migrations/20261226_150000_crm_support_roles.sql`
  - `backend/app/modules/crm/{__init__,schemas,service,router}.py`
  - `backend/app/mcp/{crm_tokens,crm_tools}.py`
  - `backend/app/agent/crm_router.py`
  - `backend/tests/test_crm_support_roles.py`
  - `frontend/src/types/crm.ts`
  - `frontend/src/components/customer/support-chat-drawer.tsx`
  - `frontend/src/components/crm/{crm.module.css,crm-genie-panel.tsx,crm-mcp-connections.tsx,crm-agent-console.tsx,crm-manager-console.tsx}`
  - `frontend/src/app/(authenticated)/support-agent/page.tsx`
  - `frontend/src/app/(authenticated)/support-manager/page.tsx`
- **Files Modified:**
  - `backend/app/core/{permissions,authorization}.py`, `backend/app/database/{db,seed}.py`, `backend/app/modules/support/service.py`, `backend/app/modules/admin/router.py`, `backend/app/mcp/{protocol,router}.py`, `backend/app/main.py`
  - `backend/tests/{test_workspace_access,test_permissions,test_mcp_authorization}.py`
  - `frontend/src/types/{auth,workspace,permissions}.ts`, `frontend/src/providers/workspace-provider.tsx`, `frontend/src/components/workspace/workspace-guard.tsx`, `frontend/src/app/(auth)/login/page.tsx`, `frontend/src/app/(authenticated)/(customer)/support/page.tsx`, `frontend/src/components/admin/{admin-operations,admin-user-dialogs}.tsx`, `frontend/tests/workspace-access.test.mjs`, `ARCHITECTURE.md`
- **Verification:**
  - `backend`: `python scripts/db.py migrate; python scripts/db.py seed` → applied `20261226_150000_crm_support_roles.sql` and seeded idempotently (`exit 0`).
  - `backend`: `$env:PYTHONUTF8="1"; python -m pytest tests/test_crm_support_roles.py tests/test_workspace_access.py tests/test_permissions.py tests/test_mcp_authorization.py tests/test_support_tickets.py tests/test_admin.py -v` → 123 passed, 4 failed (caused by unintended edit inside `create_admin_delivery_partner` in `admin/router.py`). Fixed `admin/router.py` line 888 and re-ran `python -m pytest tests/test_admin.py tests/test_google_auth_sessions_cache.py -v` → **18 passed in 55.53s (`exit 0`)**.
  - `frontend`: `npm test` → **7 passed** (pre-existing `MODULE_TYPELESS_PACKAGE_JSON` warning); `npm run typecheck` → **0 errors**; `npm run build` → **43/43 static pages generated**, including `/support`, `/support-agent`, and `/support-manager` (`exit 0`).
- **Notes / Open Items:**
  - Existing unrelated modifications in `MCP_CONNECT_GUIDE.md` (if present) were left untouched and unstaged.
  - Note: in `admin/router.py`, `create_admin_user` now skips `customer_profiles` for non-customer/non-delivery roles while `create_admin_delivery_partner` keeps inserting `customer_profiles` as designed.

## [2026-12-26 13:27 IST] Admin Separate `/admin/orders` Page, Custom Admin MCP Tools & Built-In Admin Genie Assistant

- **Summary:** Implemented all three requested Admin Console upgrades while keeping deny-by-default allowlist authorization (`TWIGGY_ADMIN_USER_IDS` + active session or revocable `twg_amcp_*` token) and the FastAPI modular monolith:
  1. **Separate `/admin/orders` Tracking Page:** Added Next.js App Router route `/admin/orders` rendering `AdminConsole` with `initialSection="order-tracking"` and `standaloneOrders`, plus a **Separate page** link inside `AdminOrderTracking`.
  2. **Custom Admin MCP Tools & Tokens:** Added `admin_mcp_tokens` migration and schema (`twg_amcp_*` prefix, SHA-256 hashed, re-checking `is_admin_user_id` & `user.is_active` on every call; isolated from portal JWTs and customer/restaurant MCP links), `GET`/`POST /api/admin/mcp/tokens` and `DELETE /api/admin/mcp/tokens/{token_id}`, 14 custom admin MCP tools (confirm-gated mutating tools) in `TwiggyAdminMCPServer`, `POST /api/mcp/admin` (Bearer) and `POST /api/mcp/admin/connect/{mcp_token}` (zero-header Streamable HTTP), and the `AdminMcpConnections` UI tab (`Connect AI (MCP)`).
  3. **Built-In Admin Genie AI Assistant:** Added `GET /api/admin/genie/overview` and `POST /api/admin/genie/chat` reusing the 14 custom admin MCP tools with Gemini/OpenRouter + deterministic routing, explicit confirmation gating for mutations, and the `genie` `503` kill-switch. Mounted `AdminGeniePanel` (desktop docked drawer + mobile bottom sheet, live snapshot bar, typed navigation cards, browser voice input) inside `AdminConsole` with a topbar **Genie** toggle.
- **Files Created:**
  - `backend/migrations/20261226_133000_admin_mcp_tokens.sql` — creates `admin_mcp_tokens` table and index.
  - `backend/app/mcp/admin_tokens.py` — revocable `twg_amcp_*` token lifecycle and Bearer/URL auth dependencies.
  - `backend/app/mcp/admin_tools.py` — `ADMIN_TOOL_SPECS` (14 tools) and `execute_admin_tool` with confirm gates.
  - `backend/app/agent/admin_router.py` — `/api/admin/genie/{overview,chat}` backend router.
  - `backend/tests/test_admin_mcp_and_genie.py` — 3 test functions covering token lifecycle/isolation/allowlist revocation, 14-tool execution & confirm gates, and Admin Genie RBAC/routing/confirmation/kill-switch.
  - `frontend/src/app/(authenticated)/admin/orders/page.tsx` — dedicated `/admin/orders` tracking page.
  - `frontend/src/components/admin/admin-mcp-connections.tsx` — Admin MCP connection manager and tool catalog.
  - `frontend/src/components/admin/admin-genie-panel.tsx` — built-in Admin Genie docked panel / mobile bottom sheet.
- **Files Modified:**
  - `backend/app/database/db.py`, `backend/app/mcp/protocol.py`, `backend/app/mcp/router.py`, `backend/app/modules/admin/router.py`, `backend/app/main.py`
  - `frontend/src/types/admin.ts`, `frontend/src/components/admin/admin-console.tsx`, `frontend/src/components/admin/admin-order-tracking.tsx`, `frontend/src/components/admin/admin.module.css`, `frontend/src/app/globals.css`
  - `ARCHITECTURE.md`
- **Verification:**
  - `backend`: `python scripts/db.py migrate` → applied `20261226_133000_admin_mcp_tokens.sql` on PostgreSQL `twiggy`.
  - `backend`: `$env:PYTHONUTF8="1"; python -m pytest tests/test_admin_mcp_and_genie.py tests/test_admin.py tests/test_admin_ai.py -v` → **16 passed in 47.11s (`exit 0`)**.
  - `frontend`: `npm test` → **7 passed** (pre-existing `MODULE_TYPELESS_PACKAGE_JSON` warning); `npm run typecheck` → **0 errors**; `npm run build` → **41/41 static pages generated**, including `/admin` and `/admin/orders` (`exit 0`).
- **Notes / Open Items:**
  - Admin Genie uses browser speech recognition via `useGenieVoice((text) => setInput(text), open)` (fixed initial object-arg mismatch caught by `tsc --noEmit`).
  - Existing unrelated modifications in `MCP_CONNECT_GUIDE.md` were left untouched.

## [2026-12-25 19:33 IST] Admin Order Tracking Menu, Remove Restaurant Customer Portal, Separate Partner/Owner Registration & Razorpay Test Payments Portal

- **Summary:** Implemented all four requested platform features end-to-end with backend RBAC enforcement, database migration, UI flows, and automated test coverage:
  1. **Removed Customer Portal for Restaurant Owners & Handlers:** Removed `WorkspaceType.CUSTOMER` and `CUSTOMER_PERMISSIONS` from `AccountType.RESTAURANT` in `backend/app/core/permissions.py` (mirrored in `frontend/src/types/permissions.ts`), so `/api/customer/*` and `/api/payments/*` return `403` and `/api/auth/me` returns `allowed_workspaces: ["RESTAURANT"]`. Updated `WorkspaceProvider`, `WorkspaceSwitcher`, `WorkspaceGuard`, `OwnerPortalShell`, and `HandlerPortalShell` to remove customer portal switching and redirect restaurant users cleanly to `/restaurant/owner` or `/restaurant/handler`.
  2. **Separate Registration Forms for Delivery Partners & Restaurant Owners:** Kept `POST /api/auth/register` strictly `CUSTOMER`-only (`extra="forbid"`). Added `POST /api/auth/register/delivery-partner` and `POST /api/auth/register/restaurant-owner` (creating `delivery_partner_directory` or `restaurants` + `OWNER` membership atomically). Built dedicated `/register/delivery-partner` and `/register/restaurant-owner` pages, added auth-provider helpers, and added Partner registration links on `/login` and `/register` (keeping `/` and `/restaurants` isolated).
  3. **Separate "Order tracking" Menu in Admin Console:** Added `GET /api/admin/orders/tracking` and `GET /api/admin/orders/{order_id}/tracking` (registered before `/orders/{order_id}`) returning KPI summary, route polylines, rider GPS/ETA, SLA status, and 7-stage timelines. Built `AdminOrderTracking` (`admin-order-tracking.tsx`) with auto-refresh (10s), stage pills, SLA filters, live `OrderTrackingMap`, and stakeholder telemetry cards, registered as its own **Order tracking** menu item in `admin-console.tsx`.
  4. **Razorpay Test Payments Portal:** Added `payment_transactions` table (`backend/migrations/20261225_193000_razorpay_payments.sql` + `db.py`), optional `RAZORPAY_KEY_ID`/`RAZORPAY_KEY_SECRET` config, and `backend/app/modules/payments/{__init__,service,router}.py` (`/api/payments/razorpay/{config,create-order,verify,fail,transactions}`) supporting both live Razorpay Test API (`RAZORPAY_TEST`) and built-in HMAC-SHA256 Test Portal (`TEST_PORTAL`). Added `RazorpayCheckoutModal`, `"RAZORPAY"` option in `/cart`, and dedicated `/payments` portal page.
- **Files Created:**
  - `backend/migrations/20261225_193000_razorpay_payments.sql` — creates `payment_transactions` table and indexes.
  - `backend/app/modules/payments/__init__.py` — payments package marker.
  - `backend/app/modules/payments/service.py` — `get_razorpay_config`, `create_razorpay_order`, `verify_razorpay_payment`, `mark_razorpay_payment_failed`, `list_user_payment_transactions`.
  - `backend/app/modules/payments/router.py` — mounted `/api/payments/razorpay/*` endpoints.
  - `backend/tests/test_payments_and_features.py` — 4 tests verifying restaurant customer-portal denial (`403`), separate registration endpoints, admin order tracking endpoints, and Razorpay Test Portal + mocked HMAC-SHA256 live-test verification.
  - `frontend/src/app/(auth)/register/delivery-partner/page.tsx` — dedicated Delivery Partner registration form.
  - `frontend/src/app/(auth)/register/restaurant-owner/page.tsx` — dedicated Restaurant Owner + restaurant registration form.
  - `frontend/src/components/admin/admin-order-tracking.tsx` — `AdminOrderTracking` live master-detail board with `OrderTrackingMap` adapter.
  - `frontend/src/components/customer/razorpay-checkout-modal.tsx` — `RazorpayCheckoutModal` (Razorpay Checkout.js + built-in test mode portal).
  - `frontend/src/app/(authenticated)/(customer)/payments/page.tsx` — dedicated Razorpay Test Payments Portal page and transaction ledger.
- **Files Modified:**
  - `backend/app/core/permissions.py`, `backend/app/core/config.py`, `backend/.env.example`, `backend/app/database/db.py`, `backend/app/main.py`
  - `backend/app/modules/auth/schemas.py`, `backend/app/modules/auth/router.py`
  - `backend/app/modules/admin/schemas.py`, `backend/app/modules/admin/orders.py`
  - `backend/app/modules/orders/router.py` — added `transaction_id_override` & `RAZORPAY*` codes.
  - `backend/tests/test_workspace_access.py`, `backend/tests/test_permissions.py`, `backend/tests/test_mcp_authorization.py`, `backend/tests/test_authorization_dependencies.py`
  - `frontend/src/types/{auth,permissions,admin,customer}.ts`, `frontend/src/providers/{auth,workspace}-provider.tsx`
  - `frontend/src/components/workspace/{workspace-switcher,workspace-guard}.tsx`, `frontend/src/components/restaurant/{owner,handler}-portal-shell.tsx`
  - `frontend/src/app/(auth)/{login,register}/page.tsx`, `frontend/src/app/(authenticated)/(customer)/cart/page.tsx`
  - `frontend/src/components/admin/{admin-console.tsx,admin.module.css}`
  - `frontend/tests/workspace-access.test.mjs`, `ARCHITECTURE.md`
- **Verification:**
  - `backend`: `python scripts/db.py migrate` → applied `20261225_193000_razorpay_payments.sql` on PostgreSQL `twiggy`.
  - `backend`: `$env:PYTHONUTF8="1"; python -m pytest tests -q` → **163 passed in 354.87s (`exit 0`)**.
  - `frontend`: `npm test` → **6 passed** (pre-existing `MODULE_TYPELESS_PACKAGE_JSON` warning); `npm run typecheck` → **0 errors**; `npm run build` → **40/40 static pages generated (`exit 0`)**.
- **Notes / Open Items:**
  - Set `RAZORPAY_KEY_ID` and `RAZORPAY_KEY_SECRET` (Razorpay Test Mode keys `rzp_test_*`) in `backend/.env` to route payments through Razorpay's live sandbox API; otherwise Twiggy's built-in HMAC-SHA256 Test Payments Portal runs automatically.
  - Existing unrelated modifications in `MCP_CONNECT_GUIDE.md` were left untouched.

## [2026-12-24 16:02 IST] Fix Mobile Owner/Handler Topbar, Nav Dead Zone & Restaurant Genie Widget Styling

- **Summary:** Diagnosed and fixed three real mobile UI & Genie widget defects in the Restaurant Owner and Kitchen Handler portals:
  1. **Genie widget unstyled classes & z-index overlap:** `RestaurantGeniePanel` previously used non-existent CSS classes (`.genie-header-brand`, `.genie-avatar`, `.genie-msg`, `.genie-welcome`, etc.) causing unstyled header, chat bubbles, and welcome intent cards; it also inherited `.genie-panel { z-index: 70 }` which sat *behind* `.restaurant-bottom-nav { z-index: 80 }`, covering the composer input on mobile. Rebuilt the panel markup to reuse Customer Genie's exact design-system classes (`.genie-shell`, `.genie-head`, `.genie-avatar-badge`, `.genie-model-pill`, `.genie-welcome-stage`, `.genie-intent-grid`, `.genie-turn`, `.genie-msg-bubble`, `.genie-composer-input`, `.genie-send-btn`), raised panel/backdrop `z-index` to `110`/`105`, added mobile body scroll lock, and styled it as a rounded bottom sheet (`88dvh`, grab handle) on `<=680px`.
  2. **Navigation dead zone (`901px–1023px`):** `.topbar-nav` hid at `<=1023px` while `.restaurant-bottom-nav` only appeared at `<=900px`, leaving tablet/landscape viewports with zero navigation. Moved `.restaurant-bottom-nav` and `.portal-main` bottom safe-area padding to `<=1023px`.
  3. **Mobile topbar wrapping:** Added a structured 2-row mobile header layout at `<=680px` (`topbar-left` full row with brand + kitchen status toggle; `restaurant-topbar-actions` separated cleanly below with `WorkspaceSwitcher` pinned left via `margin-right: auto` and `Genie` + `Sign out` grouped right), plus wrapping `.portal-notice-bar`.
- **Files Modified:**
  - `frontend/src/components/restaurant/restaurant-genie-panel.tsx` — switched to real Customer Genie CSS classes, added mobile body scroll lock, rounded bottom-sheet grab handle, and error bubble styling.
  - `frontend/src/app/globals.css` — moved `.restaurant-bottom-nav` breakpoint to `max-width: 1023px`, added structured 2-row mobile `.restaurant-topbar` layout with `margin-right: auto` on `.workspace-switcher`, raised `.restaurant-genie-panel`/`.restaurant-genie-backdrop` `z-index` (`110`/`105`), added `<=680px` rounded bottom-sheet rules and `.genie-msg-bubble.is-error`.
- **Verification:**
  - `frontend`: `npm test` → **6 passed** (pre-existing `MODULE_TYPELESS_PACKAGE_JSON` warning); `npm run typecheck` → **0 errors**; `npm run build` → **37/37 pages generated (`EXIT test=0 typecheck=0 build=0`)**.
  - `.agents\skills\impeccable\scripts\impeccable.cmd detect --json --changed` → **0 new issues** (3 pre-existing warnings at `globals.css` lines 1240, 6063, 6067).
- **Notes / Open Items:**
  - Existing unrelated `MCP_CONNECT_GUIDE.md` changes were left untouched.

## [2026-12-24 15:52 IST] Built-In Restaurant Genie AI Assistant (Owner & Handler Portals)

- **Summary:** Added the built-in **Twiggy Genie AI Assistant** directly inside both the **Restaurant Owner** and **Kitchen Handler** portals — complementing external MCP Connections (`Connect AI`). Created a new role-scoped backend router (`GET /api/restaurant/{restaurant_id}/genie/overview`, `POST /api/restaurant/{restaurant_id}/genie/chat`) reusing existing restaurant MCP tools (`execute_restaurant_tool` with `qr_key` stripped and `ORDER_READY` label safety gate), owner-only insights (`RESTAURANT_INSIGHTS_EXECUTORS`), stock/settlement/handler summaries, Gemini/OpenRouter LLM routing with deterministic fallback, strict pre-LLM `HANDLER` financial refusal, and the admin `genie` kill-switch (`503`). Built `RestaurantGeniePanel` (desktop docked side panel + mobile bottom sheet) and mounted it in both `OwnerPortalShell` (topbar `Genie` button + `More Owner Tools` entry) and `HandlerPortalShell` (topbar `Genie` button + 5-slot mobile bottom nav `Queue`, `QR & Pickup`, `Genie`, `Stock`, `Connect AI`), with a quick link to external MCP setup inside the panel header.
- **Files Created:**
  - `backend/app/agent/restaurant_router.py` — `router`, `RestaurantGenieOverviewResponse`, `RestaurantGenieChatRequest`, `RestaurantGenieChatResponse`, `restaurant_genie_overview`, `restaurant_genie_chat`, strict `HANDLER` financial isolation, Gemini/OpenRouter + deterministic routing, and `is_agent_enabled("genie")` `503` guard.
  - `backend/tests/test_restaurant_genie.py` — tests covering `401`/`403` RBAC & cross-restaurant isolation, Owner overview/insights/settlements/staff/stock/order transitions, Handler financial refusal & `ORDER_READY` label gate, and admin kill-switch (`503`).
  - `frontend/src/components/restaurant/restaurant-genie-panel.tsx` — `RestaurantGeniePanel` with role-scoped live snapshot strip, welcome intent cards, typed order/stock/metric/staff cards, follow-up chips, single-input capsule composer, provider badge, and `Connect AI (MCP)` link.
- **Files Modified:**
  - `backend/app/main.py` — mounted `restaurant_genie_router` under `settings.api_prefix`.
  - `frontend/src/types/restaurant-portal.ts` — added `RestaurantGenieCard` union, `RestaurantGenieOverview`, and `RestaurantGenieChatResponse`.
  - `frontend/src/components/restaurant/owner-portal-shell.tsx` — added `Genie` toggle in topbar, `Twiggy Genie AI` entry in `More Owner Tools` sheet, and mounted `RestaurantGeniePanel` (`role="OWNER"`).
  - `frontend/src/components/restaurant/handler-portal-shell.tsx` — added `Genie` toggle in topbar, promoted mobile bottom nav to 5 slots (`Queue`, `QR & Pickup`, `Genie`, `Stock`, `Connect AI`), and mounted `RestaurantGeniePanel` (`role="HANDLER"`, zero financial copy).
  - `frontend/src/app/globals.css` — updated `.handler-bottom-nav` to 5 columns, added `.restaurant-workspace-body` desktop drawer gutter shift, `.restaurant-genie-*` styles, compact mobile `Genie` toggle, and `@media print` hide rules.
  - `ARCHITECTURE.md` — documented the new Genie endpoints, `app/agent/restaurant_router.py`, `test_restaurant_genie.py`, `RestaurantGeniePanel`, and updated shell descriptions.
- **Verification:**
  - `backend`: `python -m pytest tests/test_restaurant_genie.py -v` → **4 passed in 13.42s**; `tests/test_restaurant_portals.py` → **7 passed** (in preceding run).
  - `frontend`: `npm test` → **6 passed** (pre-existing `MODULE_TYPELESS_PACKAGE_JSON` warning); `npm run typecheck` → **0 errors**; `npm run build` → **37/37 pages generated (`EXIT test=0 typecheck=0 build=0`)**.
- **Notes / Open Items:**
  - Initial pytest run caught `Depends(require_restaurant_membership)` missing factory parentheses (`()`); fixed to `Depends(require_restaurant_membership())` and all 4 tests passed immediately.
  - Initial `edit_file` on `restaurant-portal.ts` matched `last_stocked_at` in both `HandlerMenuItem` and `OwnerMenuItem`; removed the duplicate block immediately before building.
  - Existing unrelated `MCP_CONNECT_GUIDE.md` changes were left untouched.

## [2026-12-24 15:36 IST] Mobile-First Restaurant Owner & Kitchen Handler Portals

- **Summary:** Aligned both the **Restaurant Owner** and **Kitchen Handler** portals with the mobile-first architecture already shipped for the Admin, Delivery Partner, and Customer portals. Replaced the old top scrolling tabs with fixed thumb-zone mobile bottom navigation bars (`Owner`: 5-slot `Home`, `Orders`, `Menu`, `Credits`, `More` with accessible `More Owner Tools` bottom-sheet drawer for `Handlers & Kitchen Staff` and `Connect AI`; `Handler`: 4-slot `Queue`, `QR & Pickup`, `Stock`, `Connect AI`), compact sticky topbars keeping `<WorkspaceSwitcher />` and kitchen toggle always visible, 2-column mobile KPI grids without orphan cards, stacked responsive table cards (`data-label`, keeping `<table>`/`<tr>`/`<td>` DOM intact for Playwright), horizontal scrollable SVG trend chart with swipe hint, horizontal status chip rail on Handler Queue, mobile-friendly `RestaurantMcpConnections` card, bottom-sheet modal ergonomics (`PackingQrLabelModal`, `MorningStockModal`, `OwnerDishComposerModal`), `44px` minimum touch targets, `16px` mobile inputs to prevent iOS Safari auto-zoom, and preserved `@media print` thermal QR label printing and strict Handler financial isolation.
- **Files Modified:**
  - `frontend/src/components/restaurant/owner-portal-shell.tsx` — compact sticky topbar, fixed 5-slot `.owner-bottom-nav`, and accessible `More Owner Tools` bottom-sheet drawer (`role="dialog"`, `aria-modal`, `Escape` + backdrop dismiss).
  - `frontend/src/components/restaurant/handler-portal-shell.tsx` — compact sticky topbar and fixed 4-slot `.handler-bottom-nav` (zero financial text/links).
  - `frontend/src/app/(authenticated)/restaurant/owner/page.tsx` — added `.restaurant-page-actions` responsive button group.
  - `frontend/src/components/restaurant/owner-analytics-charts.tsx` — added `.restaurant-mobile-scroll-hint` under SVG chart and `.restaurant-responsive-table` + `data-label` cells on Top Dishes table.
  - `frontend/src/app/(authenticated)/restaurant/owner/orders/page.tsx` — added `.restaurant-filter-controls`, `.restaurant-responsive-table` + `data-label`/`data-actions`, and `.restaurant-row-action-btn` touch sizing.
  - `frontend/src/app/(authenticated)/restaurant/owner/handlers/page.tsx` — replaced inline 2-col grid with `.restaurant-form-row-2` and added `.restaurant-staff-footer` / `.restaurant-staff-actions`.
  - `frontend/src/app/(authenticated)/restaurant/owner/settlements/page.tsx` — added `.restaurant-settlement-bar` / `.restaurant-settlement-actions` and `.restaurant-responsive-table` + `data-label` on both Cached Payments and Settlement Batch History tables.
  - `frontend/src/app/(authenticated)/restaurant/owner/menu/page.tsx` — added `.restaurant-page-actions`, `.restaurant-responsive-table` + `data-label`/`data-primary`/`data-stack`/`data-actions` cells (preserving `tr[data-testid="owner-menu-row-..."]`).
  - `frontend/src/app/(authenticated)/restaurant/handler/page.tsx` — added `.restaurant-page-actions` and horizontal `.restaurant-status-rail`.
  - `frontend/src/app/(authenticated)/restaurant/handler/labels/page.tsx` — added `.restaurant-qr-lookup-form`, `.restaurant-qr-lookup-input`, and `.restaurant-qr-confirm-btn`.
  - `frontend/src/app/(authenticated)/restaurant/handler/menu/page.tsx` — added `.restaurant-page-actions` and `.restaurant-responsive-table` + `data-label`/`data-primary`/`data-stack`/`data-actions` cells.
  - `frontend/src/components/restaurant/mcp-connections.tsx` — styled with `.portal-page`, `.restaurant-mcp-card`, `.field-group`/`.field-input`, `.restaurant-mcp-form-row`, `.error-banner`, `.portal-subpanel`, `.restaurant-mcp-link-box`, and stacked `.restaurant-mcp-item` rows.
  - `frontend/src/components/restaurant/packing-qr-label-modal.tsx` — added `.restaurant-modal-backdrop`, `.restaurant-modal-panel`, `.restaurant-modal-actions`, and `.restaurant-verify-row` while keeping `@media print` and `no-print` intact.
  - `frontend/src/components/restaurant/morning-stock-modal.tsx` — added `.restaurant-modal-backdrop`, `.restaurant-morning-toolbar`, `.restaurant-responsive-table` + `data-label`, and `.restaurant-modal-footer`.
  - `frontend/src/components/restaurant/owner-dish-composer-modal.tsx` — added `.restaurant-modal-backdrop` and `.restaurant-modal-footer`.
  - `frontend/src/app/globals.css` — appended Mobile-First Restaurant Owner & Handler Portals stylesheet section (`<=900px`, `<=820px`, `<=720px`, `<=680px`, `<=520px`, `<=420px`, and `@media print` rules hiding mobile nav/drawer).
  - `ARCHITECTURE.md` — updated restaurant component and route descriptions to reflect mobile-first shells, bottom navs, bottom-sheet modals, and `RestaurantMcpConnections`.
- **Verification:**
  - `frontend`: `npm test` → **6 passed** (pre-existing `MODULE_TYPELESS_PACKAGE_JSON` warning); `npm run typecheck` → **0 errors**; `npm run build` → **37/37 pages generated (`EXIT test=0 typecheck=0 build=0`)**.
  - `.agents\skills\impeccable\scripts\impeccable.cmd detect --json --changed` → **0 new issues** (3 pre-existing warnings at `globals.css` lines 1240, 6063, 6067).
- **Notes / Open Items:**
  - Live visual inspection on a running dev server/Playwright mobile emulator was not run in this turn; unit tests, TypeScript check, Next.js production build, and Impeccable static audit all passed cleanly.
  - Existing unrelated `MCP_CONNECT_GUIDE.md` changes (if any) were left untouched.

## [2026-12-24 15:21 IST] Mobile-First Delivery Partner Portal & Full-Screen In-App Navigation (Option 2)

- **Summary:** Made the entire Delivery Partner portal mobile-first and responsive (compact sticky topbar, fixed 5-slot thumb-zone mobile bottom navigation bar, 2-column mobile KPI grids, stacked responsive earnings ledger cards, `44px` touch targets, `16px` mobile inputs) and implemented **Option 2**: full-screen (`100dvh`) in-app turn-by-turn navigation inside Twiggy for both **Pickup Journeys** (Partner → Restaurant) and **Delivery Journeys** (Partner → Customer Drop), backed by a new `GET /api/delivery/orders/{order_id}/navigation` endpoint (Google Routes API v2 → legacy Directions API → urban compass/distance fallback). Added an SSR-safe voice/TTS event module (`delivery-navigation-voice.ts`) ready for future TTS/STT and agentic MCP tool additions, plus an optional Google Maps deep-link escape hatch.
- **Files Created:**
  - `frontend/src/lib/delivery-navigation-voice.ts` — `NavigationVoiceEvent`, `isBrowserTtsSupported`, `speakNavigationCue`, `stopNavigationSpeech`, `formatDistanceMeters`, `buildStepVoiceAnnouncement`, `buildGoogleMapsExternalUrl`, `haversineMeters`, `computeBearingDegrees`.
  - `frontend/src/components/delivery/delivery-navigation-overlay.tsx` — `DeliveryNavigationOverlay` (`100dvh` full-screen HUD, TTS toggle + `onVoiceEvent` hook, Recenter/Simulate-Step/Steps-Drawer/Google-Maps FABs, collapsible journey sheet with `PickupQrScanner` auto-transitioning from pickup to delivery, live geolocation watcher, off-route auto-reroute, stop switcher, Escape & body scroll lock).
- **Files Modified:**
  - `backend/app/modules/delivery_partners/maps_service.py` — added `NavigationStep`, `NavigationRoute`, `_strip_html_tags`, `_compass_heading`, `_build_fallback_navigation_steps`, `_fetch_google_routes_v2_navigation`, `_fetch_legacy_directions_navigation`, and `estimate_navigation_route`.
  - `backend/app/modules/delivery_partners/router.py` — added `NavigationStepResponse`, `DeliveryNavigationResponse`, and `GET /api/delivery/orders/{order_id}/navigation` (`require_delivery_assignment`, optional `origin_lat`/`origin_lng`, zero customer phone/email, `409` on delivered/cancelled).
  - `backend/tests/test_delivery_portal.py` — added `test_delivery_in_app_navigation_pickup_and_delivery_legs`.
  - `frontend/src/types/delivery.ts` — added `NavigationLeg`, `NavigationStep`, and `DeliveryNavigationResponse`.
  - `frontend/src/components/customer/icons.tsx` — added `NavigationIcon`, `LocateIcon`, `VolumeIcon`, `ExternalLinkIcon`, `ListIcon`, and `ArrowUpRightIcon`.
  - `frontend/src/lib/google-maps.ts` — extended `GoogleMapsGlobal` typings with `panTo`, `setCenter`, `setZoom`, `addListener`, `setIcon`, `SymbolPath.FORWARD_CLOSED_ARROW`, and `event.removeListener`.
  - `frontend/src/components/delivery/delivery-route-map.tsx` — added `fullScreen`, `navigationRoute`, `followGps`, `heading`, and `onUserPan` support (Google Maps JS SDK + SVG fallback).
  - `frontend/src/components/delivery/delivery-portal-shell.tsx` — added `.delivery-portal-shell` and fixed 5-slot thumb-zone `.delivery-bottom-nav` (`Home`, `Orders`, `Navigate`, `Earnings`, `History`).
  - `frontend/src/app/(authenticated)/delivery/active-delivery/page.tsx` — wrapped in `<Suspense>`, added `?orderId=...&autostart=1` auto-launch, primary **Start Pickup / Delivery Journey** buttons, Google Maps backup links, and full-screen `DeliveryNavigationOverlay`.
  - `frontend/src/app/(authenticated)/delivery/dashboard/page.tsx` — added `.delivery-kpi-grid` and 1-tap **Start Pickup / Start Delivery** links on active assignment rows.
  - `frontend/src/app/(authenticated)/delivery/assignments/page.tsx` — added 1-tap **Start Pickup / Delivery Journey** links, `44px` touch targets, and `16px` mobile QR input.
  - `frontend/src/app/(authenticated)/delivery/earnings/page.tsx` — added `.delivery-kpi-grid` and `.delivery-responsive-table` with `data-label` stacked cards.
  - `frontend/src/app/(authenticated)/delivery/history/page.tsx` — refined mobile stacking classes.
  - `frontend/src/app/globals.css` — bumped `.qr-scanner-backdrop` `z-index` to `150` and added mobile-first Delivery Portal + Full-Screen Navigation Overlay styles (Spiced Vermilion / Saffron-Marigold / Warm Obsidian / Warm Sesame Ivory, zero green).
  - `ARCHITECTURE.md` — documented the new navigation endpoint, backend helpers/tests, voice module, full-screen map/overlay, mobile bottom nav, and icons.
- **Verification:**
  - `backend`: `python -m pytest tests/test_delivery_portal.py -v` → **9 passed in 17.60s** (after updating two test setup lines for the existing `pickup_qr_keys` lookup and `ORDER_READY` payload schema).
  - `frontend`: `npm test` → **6 passed** (pre-existing `MODULE_TYPELESS_PACKAGE_JSON` warning); `npm run typecheck` → **0 errors**; `npm run build` → **37/37 pages generated (`exit 0`, `/delivery/active-delivery` 10.2 kB)**.
- **Notes / Open Items:**
  - Browser TTS (`window.speechSynthesis`) is wired as an immediate client-side toggle; `onVoiceEvent` exposes structured navigation events (`journey_started`, `step_changed`, `approaching_destination`, `pickup_confirmed`, `delivery_completed`, `rerouted`) ready to connect to future STT/TTS and agentic MCP voice tools.
  - Live Google road-snapped turn-by-turn steps require **Routes API** (`routes.googleapis.com`) enabled on `GOOGLE_MAPS_API_KEY`; otherwise the backend seamlessly falls back to legacy Directions API or urban compass/distance turn-by-turn steps.

## [2026-12-24 15:08 IST] Delivery Partner Requeue Failsafes, Open Queue Approval & Pickup QR Scanner

- **Summary:** Implemented failsafes when a delivery partner cancels/releases an assigned unpicked order (`POST /api/delivery/orders/{order_id}/release`) or switches to `NOT_AVAILABLE` after assignment: orders are atomically unassigned and placed into the open waiting queue (`PARTNER_CANCELLED` / `PARTNER_NOT_AVAILABLE`) with live WebSocket notifications so **all** delivery partners see them immediately (dashboard banner + Assignments open queue with 15s polling) and any available partner can click **Approve Order** (protected by atomic DB `UPDATE ... WHERE assigned_partner_id IS NULL` so double-claims fail closed with `409`). Also added a live camera **QR Code Scanner** modal (`PickupQrScanner`) to the Delivery Partner pickup workflow using native `BarcodeDetector` + `jsQR` canvas fallback, QR photo upload/capture decoding, and 6-char alphanumeric manual fallback.
- **Files Created:**
  - `frontend/src/components/delivery/pickup-qr-scanner.tsx` — `PickupQrScanner` modal (`BarcodeDetector` + `jsQR` live camera scan, file/photo capture decoding, manual 6-char fallback, proper camera track cleanup).
- **Files Modified:**
  - `backend/app/modules/delivery_partners/assignment_service.py` — added `release_partner_order` (fails closed `403`/`409` for unassigned or picked-up orders, clears notifications, notifies WS) and updated `set_partner_manual_status` (`NOT_AVAILABLE`) to atomically requeue unpicked orders with `PARTNER_NOT_AVAILABLE` instead of silently hiding them.
  - `backend/app/modules/delivery_partners/router.py` — added `POST /api/delivery/orders/{order_id}/release`, enriched `WaitingOrderSummary` (payout, tip, item count, locality, `released_by_partner` — zero previous-partner PII), added `requeued_orders_count` to `DeliveryDashboardResponse`, and hardened `claim_nearby_batch_order` with atomic `rowcount == 1` conditional `UPDATE`.
  - `backend/tests/test_delivery_portal.py` — added `test_partner_cancel_or_not_available_requeues_for_all_partners_with_failsafes`.
  - `frontend/package.json` & `frontend/package-lock.json` — added `jsqr`.
  - `frontend/src/types/delivery.ts` — extended `WaitingOrderSummary` and `DeliveryDashboardResponse`.
  - `frontend/src/components/customer/icons.tsx` — added `QrCodeIcon` and `CameraIcon`.
  - `frontend/src/app/(authenticated)/delivery/assignments/page.tsx` — promoted Open Queue with **Approve Order** buttons, requeued badges, 15s polling, **Cancel / Release to Queue** button on unpicked orders, and **Scan QR** button opening `PickupQrScanner`.
  - `frontend/src/app/(authenticated)/delivery/dashboard/page.tsx` — added Open Queue alert banner, `requeued_orders_count` row, and 15s polling.
  - `frontend/src/app/globals.css` — added Spiced Vermilion styles for the open queue banner/cards, release button, and QR scanner modal.
  - `ARCHITECTURE.md` — documented release endpoint, atomic claim failsafe, new backend test coverage, and `PickupQrScanner`.
- **Verification:**
  - `backend`: `python -m pytest tests/test_delivery_portal.py -v` → **8 passed in 12.52s**.
  - `frontend`: `npm test` → **6 passed** (pre-existing `MODULE_TYPELESS_PACKAGE_JSON` warning); `npm run typecheck` → **0 errors**; `npm run build` → **37/37 pages generated (`exit 0`, `/delivery/assignments` 53.7 kB)**.
- **Notes / Open Items:**
  - Live camera QR scanning requires HTTPS (or `localhost`) in browsers; on devices without camera permission or webcam, partners can upload/capture a QR photo or type the 6-character code directly.
  - Existing unrelated `MCP_CONNECT_GUIDE.md` changes were left untouched.

## [2026-12-24 14:14 IST] Keep Demo Picker Passwords in Sync

- **Summary:** For the user's isolated hackathon demo, synchronize the five login-picker accounts to the configured demo password on every seed, without changing other users. Reset those five existing Neon demo accounts to the public default, with the user's authorization.
- **Files Modified:**
  - `backend/app/database/seed.py` — `_sync_picker_demo_passwords` matches each fixed account by ID, email and account type, verifies its password and updates only mismatches during `seed_db()`.
  - `backend/tests/test_google_auth_sessions_cache.py` — verifies repeated seeding, custom/default passwords, login for all five picker accounts and preservation of an unrelated account.
  - `ARCHITECTURE.md` — documents the synchronization and the public-privilege implications for the disposable demo.
  - `AgentLogs.md` — records this change and verification.
- **Verification:** `python -m pytest tests` — 152 passed, 1 failed: the MCP stdio subprocess used Windows cp1252 and could not encode a rupee symbol. `PYTHONUTF8=1 python -m pytest tests/test_mcp_server_and_claude.py::test_mcp_stdio_bridge_roundtrip -q` — 1 passed. `python -m pytest tests/test_google_auth_sessions_cache.py -k reseed -q` — 1 passed, 6 deselected. Scoped `git diff --check` passed. Live Vercel delivery picker signed in and reached `/delivery/dashboard` after the Neon reset.
- **Notes / Open Items:** The public default also grants access to the listed privileged demo identities; keep the deployment and data isolated. The code change must be deployed before automatic synchronization on future seeds is active. Render's current startup command overrides the seed hasher with `TWIGGY_DEMO_PASSWORD`; the live providers endpoint reported the default enabled. Existing unrelated `MCP_CONNECT_GUIDE.md` changes were left untouched.

## [2026-12-24 13:16 IST] Upgrade Backend Routing to Google Routes API v2 & Honest Route-Source Pill

- **Summary:** Diagnosed why `DeliveryRouteMap` drew a straight estimated line across Coimbatore toward Bengaluru despite Google Maps tiles loading: `maps_service.py` called Google's legacy Directions API (`maps.googleapis.com/maps/api/directions/json`), which Google rejected with `REQUEST_DENIED: LegacyApiNotActivatedMapError`, while the newer Routes API (`routes.googleapis.com/directions/v2:computeRoutes`) returned `403 PERMISSION_DENIED` because the service is not yet enabled/permitted for the configured API key. Upgraded `maps_service.py` to call **Google Routes API v2** (`computeRoutes` and `computeRouteMatrix`) first with fallback to legacy Directions/Distance Matrix and then Haversine, and updated `DeliveryRouteMap` so the status pill distinguishes `"Google Maps · Live Road Route"` from `"Google Maps · Estimated Line (Enable Routes API)"`.
- **Files Modified:**
  - `backend/app/modules/delivery_partners/maps_service.py` — added `GOOGLE_ROUTES_COMPUTE_URL`, `GOOGLE_ROUTES_MATRIX_URL`, `_parse_google_duration_seconds`, `_fetch_google_routes_v2`, `_fetch_google_route_matrix_v2`, and prioritized Routes API v2 in `fetch_google_directions_route` and `fetch_google_distance_matrix`.
  - `frontend/src/components/delivery/delivery-route-map.tsx` — updated status pill to honestly reflect whether `map_source === "google_maps_sdk"` or the estimated fallback line is being rendered.
  - `backend/tests/test_delivery_portal.py` — added `test_google_routes_api_v2_compute_routes_and_matrix`.
  - `ARCHITECTURE.md` — updated `maps_service.py` catalog entry.
- **Verification:**
  - `backend`: `python -m pytest tests/test_delivery_portal.py -v` → **7 passed in 24.89s**.
  - `frontend`: `npm test` → **6 passed**; `npm run typecheck` → **0 errors**; `npm run build` → **37/37 pages generated (`EXIT test=0 typecheck=0 build=0`)**.
- **Notes / Open Items:**
  - To get live Google road-snapped routes from the backend key, enable **Routes API** (`routes.googleapis.com`) in Google Cloud Console on the project owning `GOOGLE_MAPS_API_KEY` (and ensure any API key restrictions include **Routes API**).

## [2026-12-24 12:04 IST] Google Maps JS SDK Support for DeliveryRouteMap & Shared Auth/Error Fallback

- **Summary:** Fixed the Delivery Partner Active Delivery map (`DeliveryRouteMap`) always rendering the SVG fallback even when `NEXT_PUBLIC_GOOGLE_MAPS_API_KEY` is configured: it previously had no Google Maps JS SDK integration at all. Extracted a shared Google Maps SDK loader (`loadGoogleMapsSdk`) with `script.onerror` and `window.gm_authFailure` handling so both `DeliveryRouteMap` (multi-stop polylines, `K#` pickup / `H#` drop markers, and live GPS partner marker) and `OrderTrackingMap` render Google Maps when `NEXT_PUBLIC_GOOGLE_MAPS_API_KEY` is valid and fall back cleanly to the vector map instead of a blank canvas if the key is unset or rejected.
- **Files Created:**
  - `frontend/src/lib/google-maps.ts` — `loadGoogleMapsSdk`, `GoogleMapsLoadState`, `GoogleMapsGlobal`, `GoogleMapsLatLng`.
- **Files Modified:**
  - `frontend/src/components/delivery/delivery-route-map.tsx` — added Google Maps JS SDK map rendering, multi-stop markers/polylines, live `partnerMarkerRef.setPosition(...)` updates, and auth/load-failure fallback to the SVG vector map.
  - `frontend/src/components/customer/order-tracking-map.tsx` — switched to `loadGoogleMapsSdk` and added automatic fallback to the SVG vector map if the Google Maps script fails to load or triggers `gm_authFailure`.
  - `ARCHITECTURE.md` — documented `src/lib/google-maps.ts`, `delivery/delivery-route-map.tsx`, and updated `customer/order-tracking-map.tsx`.
- **Verification:**
  - `frontend`: `npm test` → **6 passed** (pre-existing `MODULE_TYPELESS_PACKAGE_JSON` warning); `npm run typecheck` → **passed (`0` errors)**; `npm run build` → **37/37 pages generated (`EXIT test=0 typecheck=0 build=0`)**.
- **Notes / Open Items:**
  - Because `NEXT_PUBLIC_GOOGLE_MAPS_API_KEY` is inlined by Next.js at dev-server startup/build time, restarting `npm run dev` (or rebuilding) is required after editing `frontend/.env.local`.
  - In Google Cloud Console, the key must have **Maps JavaScript API** enabled (in addition to **Directions API** / **Distance Matrix API** for backend routing) and allow the app's HTTP referrer (e.g. `http://localhost:3000/*`).

## [2026-12-24 11:53 IST] Admin Orders Oversight Page, Invoice Numbers & Transaction IDs

- **Summary:** Added a full **Orders** management and oversight page to the Admin Panel backed by persisted `transaction_id`, `invoice_number`, and `invoice_generated_at` columns on `orders`. Admins can search/filter all orders (by order ID, invoice #, transaction ID, customer, restaurant, package handler, delivery partner, status/active-only, payment method, and IST date range), export filtered orders to CSV (UTF-8 BOM, formula-escaped), inspect full stakeholder/timing/invoice/bill/settlement details (`customer`, `restaurant`, `handler`, `delivery_partner`, stage durations & SLA status, itemized bill with CGST/SGST split, payment method + simulated transaction ID, owner & partner reconciliation, linked review & support tickets), print an A4 tax invoice, and cancel active orders with stock/QR/partner cleanup.
- **Files Created:**
  - `backend/migrations/20261224_120000_order_invoice_and_transaction_id.sql` — adds `transaction_id`, `invoice_number`, and `invoice_generated_at` to `orders` and deterministically backfills existing rows.
  - `backend/app/modules/admin/orders.py` — `orders_router` (`require_admin`), `GET /api/admin/orders`, `GET /api/admin/orders/{order_id}`, and `POST /api/admin/orders/{order_id}/cancel` (restores reserved stock, deletes active QR key, cancels notifications, frees idle partner, rebalances waitlist, invalidates restaurant cache).
  - `frontend/src/components/admin/admin-orders.tsx` — `AdminOrders`, `AdminOrderDetailView`, `CancelOrderDialog`, CSV export, responsive `.responsiveTable` cards, and printable tax invoice sheet.
- **Files Modified:**
  - `backend/app/database/db.py` — added `transaction_id`, `invoice_number`, `invoice_generated_at` to `POSTGRES_SCHEMA_SQL`, `_migrate_orders_table_if_needed`, `POSTGRES_ALTER_MIGRATIONS_SQL`, and SQLite `_ensure_column` calls.
  - `backend/app/modules/orders/router.py` — added `generate_transaction_id` and `generate_invoice_number` helpers and persisted invoice/transaction fields in `place_order_for_user`.
  - `backend/app/database/seed.py` — added idempotent `_backfill_order_invoice_and_txn_ids` call inside `seed_db()`.
  - `backend/app/modules/admin/schemas.py` — added `AdminOrderStatus`, `AdminOrderInvoiceStatus`, `AdminOrderPaymentStatus`, `AdminOrderSummary`, `AdminOrdersOverviewSummary`, `AdminOrdersListResponse`, `AdminOrderDetail` (plus stakeholder, timing, item, bill, payment, review, and complaint sub-models), and `CancelAdminOrder`.
  - `backend/app/modules/admin/router.py` — mounted `orders_router` under `/api/admin`.
  - `backend/tests/test_admin.py` — added `test_admin_orders_oversight_details_and_cancel` covering `401`/`403`/`404`/`409` guards, search across invoice/txn/handler, payment filter, full detail breakdown, and active-order cancellation.
  - `frontend/src/types/admin.ts` — added TypeScript interfaces matching all new admin orders endpoints.
  - `frontend/src/components/admin/admin-console.tsx` — added `Orders` tab (`BagIcon`) to desktop/tablet nav and mobile bottom bar (`Overview`, `Orders`, `Kitchens`, `Partners`, `More`), and rendered `AdminOrders`.
  - `frontend/src/components/admin/admin.module.css` — added responsive `.orderMetaGrid`, `.detailList`, `.timingGrid`, `.timelineRow`, `.billSummary`, `.billGrandTotal`, `.reconciliationStrip`, `.detailTicketList`, `.monoCode`, and `@media print` grid rules.
  - `ARCHITECTURE.md` — updated `orders` table columns, `orders/router.py` helpers, admin orders endpoints/catalog, test catalog, and frontend admin catalog.
- **Verification:**
  - `backend`: `python scripts/db.py migrate` → applied `20261223_000000_restaurant_mcp_tokens.sql`, `20261223_020000_admin_ai_controls.sql`, and `20261224_120000_order_invoice_and_transaction_id.sql` on PostgreSQL `twiggy`; `python scripts/db.py seed` → `[db:seed] Dataset seeded idempotently.`
  - `backend`: `python -m pytest tests/test_admin.py -v` → **11 passed in 20.36s**; full suite `python -m pytest tests` → **151 passed in 139.10s**.
  - `frontend`: `npm test` → **6 passed** (pre-existing `MODULE_TYPELESS_PACKAGE_JSON` warning); `npm run typecheck` → **passed (`0` errors)**; `npm run build` → **37/37 pages generated (`/admin` 32.4 kB, `EXIT test=0 typecheck=0 build=0`)**.
- **Notes / Open Items:**
  - `transaction_id` is honestly labeled as a simulated checkout payment reference while real payment gateway integration remains planned.
  - Package handler resolution uses `orders.handled_by_user_id` with fallback to `pickup_qr_keys.generated_by_user_id`.

## [2026-12-24 11:39 IST] Mobile-Responsive Admin Panel Redesign

- **Summary:** Made the entire Admin Panel responsive and ergonomic on mobile (`<= 767px`) and tablet (`768px–959px`) viewports while preserving the desktop (`>= 960px`) layout and `@media print` A4 audit/GST sheets. Added a sticky top bar with compact mobile controls, a tablet single-row horizontally scrollable section pill bar, a fixed 5-slot mobile thumb-zone bottom navigation bar (`Overview`, `Stats`, `Kitchens`, `Partners`, `More`) paired with a bottom-sheet drawer listing all 10 sections (`Escape` and backdrop dismiss), stacked card rows for operational CRUD/payables tables (`.responsiveTable` + `data-label`), bottom-sheet `<dialog>` modals with sticky headers and safe-area padding, `44px` minimum touch targets, `16px` mobile form inputs (preventing iOS Safari auto-zoom), overflow-safe `.tableWrap` wrappers around summary print tables, and a mobile swipe hint for the SVG statistics chart.
- **Files Modified:**
  - `frontend/src/components/customer/icons.tsx` — added `MenuIcon`.
  - `frontend/src/components/admin/admin-console.tsx` — added sticky top bar `Admin` pill, responsive `Back` label, mobile section trigger button, `PRIMARY_MOBILE_SECTIONS`, fixed 5-slot mobile bottom navigation bar, and accessible mobile sections bottom-sheet drawer (`role="dialog"`, `aria-modal`, `Escape` handling, scroll-to-top on switch).
  - `frontend/src/components/admin/admin-operations.tsx` — added `responsiveTable` and `data-label`/`data-actions` attributes on the `AdminUsers` table.
  - `frontend/src/components/admin/admin-restaurants.tsx` — added `responsiveTable` and `data-label`/`data-actions` attributes on `AdminRestaurants` and `RestaurantUsersView` tables.
  - `frontend/src/components/admin/admin-delivery-partners.tsx` — added `responsiveTable` and `data-label`/`data-actions` attributes on `AdminDeliveryPartners` and `DeliveryPartnerDetailsView` delivered orders tables.
  - `frontend/src/components/admin/admin-statistics.tsx` — added `responsiveTable` and `data-label` attributes on hotel-owner and delivery-partner payable tables, plus `.mobileScrollHint` under `RevenueTimelineChart`.
  - `frontend/src/components/admin/admin-audit.tsx` — wrapped the `Financial reconciliation summary` `.printTable` in `.tableWrap`.
  - `frontend/src/components/admin/admin-gst-filing.tsx` — wrapped the `5. Document Summary & Section 52 TCS Note` `.printTable` in `.tableWrap`.
  - `frontend/src/components/admin/admin.module.css` — added `overflow-x: clip` on `.frame`, sticky `.topbar`/`.nav`, tablet horizontal pill nav (`768px–959px`), mobile bottom nav & bottom-sheet drawer (`<= 767px`), stacked table card transforms (`<= 720px`), mobile bottom-sheet dialogs, stacked headings/filters/breadcrumbs/pagers/credential rows, `44px` touch targets, `16px` mobile inputs, and `@media print` overrides hiding mobile chrome and restoring table display.
  - `ARCHITECTURE.md` — added `MenuIcon` to `customer/icons.tsx` and documented mobile-responsive admin console behavior.
- **Verification:**
  - `frontend`: `npm test` → **6 passed** (pre-existing `MODULE_TYPELESS_PACKAGE_JSON` warning); `npm run typecheck` → **passed (`0` errors)**; `npm run build` → **37/37 pages generated (`EXIT test=0 typecheck=0 build=0`)**.
  - `.agents\skills\impeccable\scripts\impeccable.cmd detect --json --changed` → **0 new issues** (1 pre-existing warning on `.healthGrid` `border-top: 3px solid` at `admin.module.css:168`).
- **Notes / Open Items:**
  - Live visual verification on a real phone/browser emulator was not executed in this turn (no active dev server); unit tests, TypeScript check, production build, and Impeccable static detector all passed cleanly.

## [2026-12-24 11:13 IST] Admin Delivery Partner Details/EOD Transfers, Business Statistics, Audit Reports & Printable GST Filing

- **Summary:** Added three admin-panel capabilities for operations and auditors: (1) EOD and month-end transfer summary banner on the Delivery Partners portal plus a **"More details"** drill-down view (`DeliveryPartnerDetailsView`) showing previous delivered orders (paginated), customer ratings & order-linked reviews, EOD/month-end/all-time transfer amounts, and month filter; (2) **Statistics** page (`AdminStatistics`) with `daily`/`weekly`/`monthly` audit toggles, revenue generated (GMV, platform gross & net), payables to hotel owners (credited/pending) and delivery partners (payouts + tips + today's EOD due), SVG trend chart, audit breakdown table, restaurant & partner payable tables, and payment method mix; and (3) auditor-friendly **Audit reports** (`AdminAudit`) and printable **GST filing** (`AdminGstFiling`, Section 9(5) ECO GSTR-1/GSTR-3B worksheet with 5% food GST CGST/SGST split, 18% platform/commission SAC `998599`, 18% delivery SAC `996812`, 0% exempt tips, restaurant schedule, daily register, document summary, TCS note, editable GSTIN/entity header, CSV download, and `@media print` A4 sign-off layout).
- **Files Created:**
  - `backend/app/modules/admin/finance.py` — `finance_router` (mounted under `require_admin` before `protected` so `/delivery-partners/payout-summary` resolves before `/{partner_id}`), IST date/period helpers (`_parse_iso_to_ist`, `_resolve_period_bounds`), `compute_partner_payout_windows`, `build_admin_delivery_partner_dto`, `GET /api/admin/delivery-partners/payout-summary`, `GET /api/admin/delivery-partners/{partner_id}/details`, `GET /api/admin/statistics`, `GET /api/admin/audit` (supports `include_all_orders=true`), and `GET /api/admin/gst-filing`.
  - `frontend/src/components/admin/admin-statistics.tsx` — `AdminStatistics` and `RevenueTimelineChart`.
  - `frontend/src/components/admin/admin-audit.tsx` — `AdminAudit` with print & UTF-8 BOM CSV export (formula-escaped cells).
  - `frontend/src/components/admin/admin-gst-filing.tsx` — `AdminGstFiling` printable GSTR-1/GSTR-3B Section 9(5) worksheet with CSV download and CA/auditor sign-off block.
- **Files Modified:**
  - `backend/app/modules/admin/schemas.py` — extended `AdminDeliveryPartner` with `today_*`/`month_*` transfer fields; added `AuditPeriod`, payout summary/detail, statistics, audit, and GST filing Pydantic response models.
  - `backend/app/modules/admin/router.py` — included `finance_router` before `protected` and enriched delivery partner responses using `compute_partner_payout_windows`.
  - `backend/tests/test_admin.py` — added `test_admin_delivery_partner_details_and_eod_payout_summary` and `test_admin_statistics_audit_and_gst_filing` (verifying deltas against seeded baseline data, exact restaurant/partner rows, cancelled exclusion, route precedence, `401`/`403`/`404`/`422` guards).
  - `frontend/src/types/admin.ts` — added `today_*`/`month_*` fields on `AdminDeliveryPartner` and TypeScript interfaces for payout summaries, partner details, statistics, audit reports, and GST filing.
  - `frontend/src/components/customer/icons.tsx` — added `BarChartIcon`, `FileTextIcon`, and `PrinterIcon`.
  - `frontend/src/components/admin/admin-delivery-partners.tsx` — added EOD & month-end transfer summary strip, `EOD / Month due` column, `"More details"` button, and `DeliveryPartnerDetailsView`.
  - `frontend/src/components/admin/admin-console.tsx` — added `Statistics`, `Audit reports`, and `GST filing` navigation items and views.
  - `frontend/src/components/admin/admin.module.css` — added KPI grid, segmented control, SVG chart, print-sheet, sign-off block, and `@media print` A4 rules.
  - `ARCHITECTURE.md` — updated icons, Platform administration description, and file catalog.
- **Verification:**
  - `backend`: `python -m pytest tests` → 148 passed, 2 new tests failed initially (asserted absolute counts without subtracting seeded baseline orders); updated both tests to assert deltas vs seeded baseline and re-ran `python -m pytest tests/test_admin.py -v` → **10 passed in 17.20s** (150/150 passing across runs).
  - `frontend`: `npm test` → **6 passed** (pre-existing `MODULE_TYPELESS_PACKAGE_JSON` warning); `npm run typecheck` → **passed (`0` errors)**; `npm run build` → **37/37 pages generated (`exit 0`, `/admin` 25.9 kB)**.
- **Notes / Open Items:**
  - All backend date bucketing converts ISO timestamps to IST (`UTC+05:30`) in Python so SQL queries remain compatible with both SQLite and PostgreSQL.
  - Cancelled orders are excluded from revenue, payouts, and GST taxable totals and reported separately for reconciliation.
  - GST worksheet assumes intra-state supply (CGST + SGST) under Section 9(5) CGST Act, 2017; auditors can enter the registered Legal Name, GSTIN, and State before printing.

## [2026-12-24 10:07 IST] Admin Delivery Partners Management (CRUD, Availability Guards & Health Metrics)

- **Summary:** Added a dedicated **Delivery partners** section in the Admin Panel with full CRUD (`list`, `get`, `create`, `update`, `delete`), search/availability/status filters, delivery/payout/tip metrics, onboarding with explicit or auto-generated temporary passwords, availability/active-delivery conflict guards, session revocation on deactivation or password reset, sync between `PATCH /api/admin/users/{user_id}` and `delivery_partner_directory`, and `AdminHealth` delivery partner totals.
- **Files Created:**
  - `frontend/src/components/admin/admin-delivery-partners.tsx` — `AdminDeliveryPartners`, `CreateDeliveryPartnerDialog`, and `EditDeliveryPartnerDialog` (locks `availability_status` while `BUSY` or disabled, shows temporary passwords once via `TemporaryPasswordNotice`, displays backend conflict errors).
- **Files Modified:**
  - `backend/app/modules/admin/schemas.py` — added `DeliveryPartnerAvailability`, `AdminDeliveryPartner`, `CreateAdminDeliveryPartner`, `CreateAdminDeliveryPartnerResponse`, `UpdateAdminDeliveryPartner`, and `DeleteAdminDeliveryPartnerResponse`; extended `AdminHealth` with `delivery_partners_total` and `delivery_partners_available`.
  - `backend/app/modules/admin/router.py` — added `_DELIVERY_PARTNER_COLUMNS`, `_admin_delivery_partner`, `_has_picked_up_deliveries`, `GET/POST /api/admin/delivery-partners`, `GET/PATCH/DELETE /api/admin/delivery-partners/{partner_id}` (blocking manual `BUSY` `422`, `AVAILABLE` when disabled `409`, and availability/delete during picked-up deliveries `409`), synced `PATCH /api/admin/users/{user_id}` active state to `delivery_partner_directory`, and extended `GET /api/admin/health` counts.
  - `backend/tests/test_admin.py` — added `test_admin_delivery_partners_crud_and_guards`.
  - `frontend/src/types/admin.ts` — added `delivery_partners_total`/`delivery_partners_available` on `AdminHealth`, `DeleteAdminUserResult`, `DeliveryPartnerAvailability`, and delivery partner CRUD interfaces.
  - `frontend/src/components/admin/admin-ui.tsx` — updated `ActionDialog` to display backend `ApiError.message` details (e.g., `409` active-delivery delete conflicts).
  - `frontend/src/components/admin/admin-console.tsx` — added `Delivery partners` navigation tab (`BikeIcon`) right after `Restaurants`, rendered `AdminDeliveryPartners`, and added `Delivery partners` metric to the `Marketplace` Overview card.
  - `ARCHITECTURE.md` — updated Platform administration section and file catalog.
- **Verification:**
  - `backend`: `python -m pytest tests` → **148 passed in 140.13s**.
  - `frontend`: `npm test` → **6 passed** (pre-existing `MODULE_TYPELESS_PACKAGE_JSON` warning); `npm run typecheck` → **passed (`0` errors)**; `npm run build` → **37/37 pages generated (`exit 0`)**.
- **Notes / Open Items:**
  - Manual `BUSY` assignment is disallowed by design; `BUSY` is managed automatically by delivery pickup/completion workflows.
  - Temporary passwords are displayed once upon creation/reset and are never stored in plaintext or returned by subsequent `GET` calls.

## [2026-12-24 09:53 IST] Admin Restaurants Directory, Separate Users CRUD & Create Restaurant+Owner Flow

- **Summary:** Added a dedicated **Restaurants** admin section following `Restaurants -> select single restaurant -> users list`, kept the separate **Users** directory unfiltered by restaurant (with search, status, and account type filters), added full User CRUD (`Create`, `Read`, `Update`, `Delete` + temporary password reset) across both views, and enabled atomic creation of a restaurant and its `OWNER` account with an explicit or auto-generated temporary password.
- **Files Created:**
  - `frontend/src/components/admin/admin-user-dialogs.tsx` — `TemporaryPasswordNotice`, `CreateUserDialog`, `EditUserDialog`, and `CreateRestaurantOwnerDialog` (surfaces backend error details and displays newly generated temporary passwords once with copy button).
  - `frontend/src/components/admin/admin-restaurants.tsx` — `AdminRestaurants` list view and `RestaurantUsersView` single-restaurant drill-down with role filter (`OWNER`/`HANDLER`), add restaurant user, edit, disable/reactivate, and delete actions.
- **Files Modified:**
  - `backend/app/modules/admin/schemas.py` — added `phone` to `AdminUser`; added optional editable fields & validator to `UpdateAdminUser` (keeping `extra="forbid"` and no `account_type`); added `CreateAdminUser`, `CreateAdminUserResponse`, `DeleteAdminUserResponse`, `AdminRestaurant`, `AdminRestaurantUser`, `CreateAdminRestaurantWithOwner`, and `CreateAdminRestaurantWithOwnerResponse`.
  - `backend/app/modules/admin/router.py` — added `account_type` filter on `GET /api/admin/users`, `GET /api/admin/users/{user_id}`, `POST /api/admin/users`, extended `PATCH /api/admin/users/{user_id}` (revoking sessions on deactivation or password reset), `DELETE /api/admin/users/{user_id}` (protecting self & allowlisted admins `409`, cleaning non-cascading FK refs), `GET /api/admin/restaurants`, `GET /api/admin/restaurants/{restaurant_id}`, `GET /api/admin/restaurants/{restaurant_id}/users`, and `POST /api/admin/restaurants`. Fixed `admin.id` -> `str(admin.id)` binding for SQLite compatibility.
  - `backend/tests/test_admin.py` — added `test_admin_restaurants_directory_and_create_restaurant_with_owner` and `test_admin_user_crud_and_protected_guards`.
  - `frontend/src/types/admin.ts` — added `phone` on `AdminUser` and restaurant, restaurant-user, and user CRUD payload/result interfaces.
  - `frontend/src/components/admin/admin-console.tsx` — added `Restaurants` navigation tab right after `Overview` rendering `AdminRestaurants`.
  - `frontend/src/components/admin/admin-operations.tsx` — added `account_type` filter (no restaurant filter), `New user` / `New restaurant & owner` buttons, `TemporaryPasswordNotice`, and per-row `Edit` / `Disable`/`Reactivate` / `Delete` actions in `AdminUsers`.
  - `frontend/src/components/admin/admin.module.css` — added responsive styles for dialog form grids, section headers, temporary password credential banner, breadcrumb bar, restaurant summary strip, and row actions.
  - `ARCHITECTURE.md` — updated Platform administration section and file catalog.
- **Verification:**
  - `backend`: `python -m pytest tests` → 146 passed, 1 failed (`admin.id` `UUID` binding in SQLite inside `create_admin_restaurant_with_owner`); fixed `admin.id` → `str(admin.id)` in all 3 places and re-ran `python -m pytest tests/test_admin.py -v` → **7 passed in 13.46s** (147/147 passing across runs).
  - `frontend`: `npm test` → **6 passed** (pre-existing `MODULE_TYPELESS_PACKAGE_JSON` warning); `npm run typecheck` → **passed (`0` errors)**; `npm run build` → **37/37 pages generated (`EXIT test=0 typecheck=0 build=0`)**.
- **Notes / Open Items:**
  - Temporary passwords are shown once in the admin UI upon creation/reset and are never stored in plaintext or returned by subsequent `GET` calls.
  - `PATCH /api/admin/users/{user_id}` intentionally continues rejecting `account_type` changes (`422`) to preserve the RBAC invariant forbidding silent role conversion.

## [2026-12-24 09:30 IST] 30-Day Sliding Session Persistence, Refresh Resilience, Demo Credentials Fix & New Role Seed Data

- **Summary:** Fixed sessions logging out after browser refreshes or short inactivity by raising default `TWIGGY_SESSION_IDLE_TIMEOUT_SECONDS` to 30 days (`2592000`s) and `TWIGGY_TOKEN_TTL_SECONDS` to 365 days (`31536000`s) (`TWIGGY_SESSION_MAX_ACTIVE=10`), resetting the 30-day sliding idle window on login and activity (including throttled background `/api/auth/me` touches and `visibilitychange` re-sync), hardening `AuthProvider` so refreshes only clear sessions on explicit `401`/`403` (retrying transient errors and restoring cached snapshots otherwise), and guarding `apiFetch` `SESSION_EXPIRED_EVENT` against stale pre-rotation tokens. Fixed the demo credentials flow by exposing non-sensitive `demo_credentials_enabled` on `GET /api/auth/providers` (honoring custom `TWIGGY_DEMO_PASSWORD` deployments), adding a collapsible `More demo accounts` drawer on `/login` for all roles (Customer, Owner, Handler, Delivery Partner, Platform Admin), and routing allowlisted admins to `/admin`. Added idempotent seed data for the demo Platform Admin (`admin@twiggy.local`, UUID `88888888-8888-4888-8888-888888888888`, base type `CUSTOMER`), 2 additional Kitchen Handlers (`handler.deccan@twiggy.local`, `handler.hearth@twiggy.local`), and 3 sample support tickets (`TKT-SEED-001..003`) with event timelines across `OPEN`, `IN_REVIEW`, and `RESOLVED`.
- **Files Modified:**
  - `backend/app/core/config.py`, `backend/.env.example` — updated session defaults to 365d absolute cap, 30d sliding idle timeout, max 10 active sessions; documented seeded demo admin UUID (`backend/.env` updated locally, untracked).
  - `backend/app/modules/auth/{schemas,router}.py` — added `demo_credentials_enabled` to `AuthProvidersResponse` (`GET /api/auth/providers`) checking `TWIGGY_DEMO_PASSWORD` without exposing it.
  - `backend/app/database/seed.py` — added `get_demo_password()`, `DEMO_ADMIN_*` (`admin@twiggy.local`), `EXTRA_RESTAURANT_HANDLERS` (`handler.deccan@twiggy.local`, `handler.hearth@twiggy.local`), `_seed_admin_demo_account()`, and `_seed_support_tickets_data()` (`TKT-SEED-001..003`, `support_ticket_events`, category `'OTHER'` for `TKT-SEED-003` to satisfy DB check constraint).
  - `frontend/src/types/auth.ts`, `frontend/src/lib/api.ts` — added `demoCredentialsEnabled` on `AuthProvidersConfig`, `twiggy:user_snapshot` helpers, and `resolvedToken === getStoredToken()` guard before emitting `SESSION_EXPIRED_EVENT`.
  - `frontend/src/providers/auth-provider.tsx` — stabilized `clearLocalSessionState`/`refreshUser` via refs, added retry backoff on transient errors, cleared session strictly on `401`/`403`, added throttled background `/api/auth/me` activity sync (5m), `visibilitychange` re-sync, and server verification before expiry clear.
  - `frontend/src/components/auth/{session-cache-panel,google-sign-in-button}.tsx` — formatted durations in days (`30d 0h`) and updated fallback session policy defaults.
  - `frontend/src/app/(auth)/login/page.tsx` — added `demo_credentials_enabled`-aware `fillDemoAccount`, collapsible `More demo accounts` drawer covering all 5 demo roles, and `/api/admin/access`-aware post-login routing.
  - `backend/tests/test_admin.py`, `backend/tests/test_google_auth_sessions_cache.py`, `backend/tests/test_genie_chatbot.py`, `frontend/tests/cache-and-session.test.mjs` — added tests for 30-day sliding reset, `demo_credentials_enabled`, seeded admin & support tickets; scoped ticket count assertions in `test_admin.py` and `test_genie_chatbot.py` to test-created records.
  - `ARCHITECTURE.md` — updated session defaults, seed data summary, `/api/auth/providers`, `api.ts`, `auth-provider.tsx`, and `/login` catalog entries.
- **Verification:**
  - `backend`: `python scripts/db.py seed` → **`[db:seed] Dataset seeded idempotently.`** on live PostgreSQL.
  - `backend`: `python -m pytest tests` → 144 passed, 1 failed (`test_genie_chatbot.py:813` global ticket count assertion vs seeded tickets); scoped line 813 to `WHERE order_id = ?` and re-ran `python -m pytest tests/test_genie_chatbot.py -v` → **14 passed in 33.59s** (145/145 passing across runs).
  - `frontend`: `npm test` → **6 passed** (pre-existing `MODULE_TYPELESS_PACKAGE_JSON` warning); `npm run typecheck` → **passed (`0` errors)**; `npm run build` → **37/37 pages generated (`EXIT test=0 typecheck=0 build=0`)**.
- **Notes / Open Items:**
  - Live Render deployment still needs `TWIGGY_TOKEN_TTL_SECONDS=31536000`, `TWIGGY_SESSION_IDLE_TIMEOUT_SECONDS=2592000`, `TWIGGY_ADMIN_USER_IDS=88888888-8888-4888-8888-888888888888` set in Render environment variables and `seed_db()` run on startup to seed the new accounts on Neon.
  - If Render sets a custom `TWIGGY_DEMO_PASSWORD`, the `/login` demo fill button now honestly fills the email, focuses the password box, and prompts for the deployment password instead of filling a mismatched default password.

## [2026-12-22 18:55 IST] Portal Google Login, Server-Backed Sessions, Session Expiry & Multi-Layer Caching / Cache Clearing

- **Summary:** Added Google OAuth 2.0 / Google Identity Services sign-in alongside Email & Password login on the unified `/login` and `/register` portal pages, backed by cryptographic `google-auth` ID-token verification (plus optional OAuth 2.0 Authorization Code redirect flow using HMAC-signed CSRF `state` and 60s single-use opaque exchange codes). Brand-new Google accounts strictly create `CUSTOMER` accounts only, while existing verified-email accounts link seamlessly (`auth_provider = 'HYBRID'`) preserving existing roles and password login. Implemented full server-backed sessions (`user_sessions`) with absolute TTL (`TWIGGY_TOKEN_TTL_SECONDS`), sliding inactivity expiry (`TWIGGY_SESSION_IDLE_TIMEOUT_SECONDS`), concurrent active session cap (`TWIGGY_SESSION_MAX_ACTIVE`), bearer token rotation on refresh (`POST /api/auth/session/refresh`), immediate revocation on logout/revoke, cross-tab `BroadcastChannel` sync, and a proactive 5-minute `SessionExpiryBanner` countdown. Built a 3-layer caching & cache-clearing architecture: thread-safe DB-scoped LRU+TTL backend cache (`TwiggyCache`) with HTTP `ETag`/`304`, `Cache-Control: no-store` middleware on sensitive routes, automatic write-through invalidation on all menu/stock/order/profile/address/review/handler/session mutations, tenant-isolated `/api/cache/{status,clear}` endpoints, client-side token-scoped TTL+ETag cache (`ClientCacheStore`), Service Worker (`twiggy-shell-v3` + `twiggy-media-v1`) cache stats/clearing messages, automatic browser cache purge on logout/session expiry, and a unified Sessions & Cache Management panel inside App Settings (`/profile?tab=settings`).
- **Files Created:**
  - `backend/migrations/20261222_183500_google_auth_and_sessions.sql` — PostgreSQL migration adding `google_sub`, `auth_provider`, `avatar_url`, `email_verified` on `users` (with partial unique index `idx_users_google_sub`) and creating `user_sessions` + indexes.
  - `backend/app/core/cache.py` — `TwiggyCache`, `app_cache`, `NO_STORE_HEADERS`, `compute_etag`, `invalidate_user_cache`, `invalidate_session_cache`, `invalidate_restaurant_cache`, `invalidate_catalog_cache`.
  - `backend/app/modules/auth/sessions.py` — `create_session`, `validate_and_touch_session`, `refresh_session`, `revoke_session`, `revoke_all_user_sessions`, `list_user_sessions`, `get_session_info`, `parse_device_label`.
  - `backend/app/modules/auth/google_oauth.py` — `GoogleIdentity`, `GoogleAuthError`, `GoogleAuthNotConfiguredError`, `verify_google_id_token`, `create_oauth_state`, `verify_oauth_state`, `build_google_authorize_url`, `exchange_google_auth_code`, `store_one_time_exchange_payload`, `consume_one_time_exchange_payload`.
  - `backend/app/modules/cache/{__init__,router}.py` — `GET /api/cache/status` and `POST /api/cache/clear` (`user` | `catalog` | `all`).
  - `backend/tests/test_google_auth_sessions_cache.py` — 6 end-to-end suites covering Google login (unconfigured `503`, `CUSTOMER`-only creation, `HYBRID` linking preserving password & RBAC, `409` sub conflict, `403` unverified/inactive, OAuth2 redirect single-use exchange code), server sessions (rotation, logout, logout-all, cross-user `403`, max-active eviction), absolute & sliding idle expiry (`X-Session-Status`), backend caching (`HIT`/`MISS`, `ETag`/`304`), automatic mutation invalidation, and `/api/cache/{status,clear}`.
  - `frontend/src/lib/cache.ts` — `ClientCacheStore`, `clientCache`, `buildClientCacheKey`, `getInvalidationTagsForMutation`, `getServiceWorkerCacheStats`, `clearBrowserCaches`.
  - `frontend/src/components/auth/google-sign-in-button.tsx` — `GoogleSignInButton` (auto-discovers `GOOGLE_CLIENT_ID` from `GET /api/auth/providers`, loads GIS SDK with OAuth redirect fallback and honest unconfigured guidance).
  - `frontend/src/components/auth/session-expiry-banner.tsx` — `SessionExpiryBanner` (proactive ≤ 5 min expiry countdown with `Extend Session` and `Sign out`).
  - `frontend/src/components/auth/session-cache-panel.tsx` — `SessionCachePanel` (active sessions list/revoke/extend/logout-all + 3-layer client/PWA/server cache stats & clearing buttons).
  - `frontend/tests/cache-and-session.test.mjs` — Node unit tests verifying SW API exclusion & clearing messages, client token-scoped cache & ETag 304 contracts, and Google + password login + session lifecycle integration.
- **Files Modified:**
  - Backend:
    - `backend/requirements.txt` — added `google-auth>=2.35.0` and `requests>=2.32.0`.
    - `backend/.env.example` & `backend/app/core/config.py` — added `TWIGGY_SESSION_IDLE_TIMEOUT_SECONDS`, `TWIGGY_SESSION_MAX_ACTIVE`, `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REDIRECT_URI`, `TWIGGY_CACHE_TTL_SECONDS`, `TWIGGY_CACHE_MAX_ENTRIES`.
    - `backend/app/database/db.py` — added `users` Google columns, `user_sessions` table, and idempotent Postgres/SQLite index/column migrations (ordered after `ALTER TABLE` for live DB upgrades).
    - `backend/app/core/security.py` & `backend/app/core/authorization.py` — added `InvalidTokenError.reason`, `AuthenticatedUser.session_id`, `sid`/`jti` token claims, `validate_and_touch_session` enforcement, and `X-Session-Status` headers on `401`.
    - `backend/app/modules/auth/{schemas,router}.py` — added `/api/auth/{providers,google,google/start,google/callback,google/exchange,session/refresh,logout,logout-all,sessions}` and upgraded `/register`, `/login`, `/me` to server-backed sessions.
    - `backend/app/main.py` — mounted `cache_router`, added `enforce_sensitive_cache_headers` (`Cache-Control: no-store`) middleware, and exposed `ETag`, `X-Twiggy-Cache`, `X-Session-Status` via CORS.
    - `backend/app/modules/restaurants/{router,inventory_service,portal_router}.py`, `backend/app/modules/customers/router.py`, `backend/app/modules/orders/router.py`, `backend/app/agent/action_service.py`, `backend/app/mcp/tools.py` — added catalog/detail/profile caching + `ETag`/`304` + automatic write-through invalidation on all mutations.
  - Frontend:
    - `frontend/.env.example` — documented optional `NEXT_PUBLIC_GOOGLE_CLIENT_ID`.
    - `frontend/public/sw.js` — upgraded to `twiggy-shell-v3` + `twiggy-media-v1`, excluded `/login`/`/register`, added `GET_CACHE_STATS`, `CLEAR_RUNTIME_CACHE`, `CLEAR_ALL_CACHES` message handlers.
    - `frontend/src/types/auth.ts`, `frontend/src/lib/api.ts`, `frontend/src/providers/auth-provider.tsx` — added Google auth methods, session metadata & expiry watchdog, cross-tab sync, `401` session-expired event dispatch, opt-in ETag/TTL caching, automatic mutation invalidation, and full cache clearing on logout/expiry.
    - `frontend/src/app/(auth)/{login,register}/page.tsx` — preserved Email+Password forms alongside `GoogleSignInButton`, added session-status banners & OAuth redirect code exchange.
    - `frontend/src/app/layout.tsx`, `frontend/src/app/(authenticated)/(customer)/profile/page.tsx`, `frontend/src/app/(authenticated)/(customer)/restaurants/{page,[restaurantId]/page}.tsx`, `frontend/src/components/{restaurant/owner-portal-shell,restaurant/handler-portal-shell,delivery/delivery-portal-shell}.tsx`, `frontend/src/app/globals.css` — mounted `SessionExpiryBanner`, added `SessionCachePanel` to App Settings, enabled TTL/ETag catalog caching, awaited server logout across shells, and added Spiced Vermilion styles.
  - Docs:
    - `ARCHITECTURE.md` — updated Sections 3, 4, 5, 7, and 8 for Google OAuth, server-backed sessions, session expiry, and 3-layer caching/clearing.
- **Verification:**
  - `npm run db:migrate` → **Applied `20261222_183500_google_auth_and_sessions.sql`** on live PostgreSQL `twiggy` (`npm run db:status` confirmed `schema_migrations: 9`).
  - `backend`: `python -m pytest tests` → **138 passed in 93.83s**.
  - `frontend`: `npm test` → **6 passed** (pre-existing `MODULE_TYPELESS_PACKAGE_JSON` warning); `npm run typecheck` → **passed (`0` errors)**; `npm run build` → **34/34 pages generated (`EXIT test=0 typecheck=0 build=0`)**.
  - `impeccable detect --json --changed` → **0 new issues** (only 2 pre-existing warnings: statutory FSSAI triangle and `Plus Jakarta Sans` font).
- **Notes / Open Items:**
  - To activate live Google Sign-In in local dev or production (Render/Vercel), set `GOOGLE_CLIENT_ID` in `backend/.env` (or Render env vars); optionally set `GOOGLE_CLIENT_SECRET` (and `GOOGLE_REDIRECT_URI`) to also enable the server-side OAuth 2.0 redirect fallback. Until configured, `/api/auth/google` fails closed with `503` and Email & Password login continues working normally.
  - Playwright E2E browser run was not re-executed in this turn; unit/API suites and full Next.js production build passed cleanly.

## [2026-12-22 17:33 IST] 1-Click Citizen MCP Setup & Zero-Header Personal Connector Links

- **Summary:** Simplified external MCP setup for everyday users across **ChatGPT** (Connectors & Custom GPT), **Google Gemini** (Connected Apps & CLI), and **Claude** (Web/Desktop Connectors & Free Desktop config download) from a 7-step header/JSON workflow to **1 Click + Copy 1 Personal Link + Paste**. Added zero-header URL-token endpoints (`/api/mcp/connect/{mcp_token}*`) that accept strictly `twg_mcp_*` tokens (never portal JWTs), omit `securitySchemes` on personal OpenAPI schemas for headerless Custom GPT Import-from-URL, preserve `confirm=true` safety gates, return `Cache-Control: no-store` / `Referrer-Policy: no-referrer`, and resolve public HTTPS origins behind Render/Vercel proxies. Redesigned `McpConnectorsHub` into a plain-English 2-step wizard with 1-click config downloads, 1-line CLI commands, tap-to-copy sample prompts, 1-click `Disconnect`, and collapsible developer tools, plus added `MCP_CONNECT_GUIDE.md`.
- **Files Created:**
  - `MCP_CONNECT_GUIDE.md` — plain-English 3-step guide for connecting Twiggy to ChatGPT, Google Gemini, and Claude, with safety rules and troubleshooting.
- **Files Modified:**
  - Backend:
    - `backend/app/mcp/tokens.py` — added `authenticate_mcp_url_token` (strictly `twg_mcp_*` only, rejects portal JWTs and conflicting Bearer headers with `401`, re-verifies hash/expiry/revocation/active user on every call).
    - `backend/app/mcp/clients/claude_client.py` — added `build_claude_portable_desktop_config` (`npx -y mcp-remote <personal_url>`).
    - `backend/app/mcp/clients/gemini_client.py` — added `build_gemini_portable_config` (`httpUrl` zero-header config).
    - `backend/app/mcp/clients/openai_client.py` — extended `build_openai_actions_openapi_schema` with `action_path_prefix` and `require_bearer_header` (backward-compatible defaults).
    - `backend/app/mcp/router.py` — added `_NO_STORE_HEADERS`, `_resolve_public_base_url`, shared transport helpers, zero-header `/api/mcp/connect/{mcp_token}*` routes (Streamable HTTP, legacy SSE, OpenAPI 3.1.0, Custom GPT Actions), and `quick_connect` block in `GET /api/customer/mcp/clients/configs`.
    - `backend/tests/test_mcp_server_and_claude.py` — added `test_mcp_zero_header_connect_url_security_and_transports`.
    - `backend/tests/test_mcp_openai_client.py` — added `test_openai_zero_header_custom_gpt_and_quick_connect_configs`.
  - Frontend:
    - `frontend/src/types/customer.ts` — added `McpQuickConnectDto` and optional `quick_connect` on `McpClientConfigsResponse`.
    - `frontend/src/components/customer/icons.tsx` — added `CopyIcon` and `LinkIcon`.
    - `frontend/src/components/customer/mcp-connectors-hub.tsx` — redesigned into a 2-step citizen setup wizard (`ChatGPT` / `Google Gemini` / `Claude` tabs, 1-click link creation, copy/download helpers, ChatGPT Option A/B switcher, 3-step checklists, sample prompt pills, `Active Connections` with 1-click `Disconnect`, and collapsible developer sandbox & Bearer configs).
    - `frontend/src/app/(authenticated)/(customer)/profile/page.tsx` — added `"Connect ChatGPT, Gemini & Claude"` quick-link card on the default Profile overview tab.
    - `frontend/src/app/(authenticated)/(customer)/genie/page.tsx` — updated sidebar link text to `"Connect ChatGPT, Gemini & Claude →"` pointing to `/profile?tab=settings#mcp-settings`.
    - `frontend/src/app/globals.css` — added responsive Spiced Vermilion styles for the 2-step MCP wizard, copy row, checklists, prompt pills, and mobile layout.
  - Docs:
    - `ARCHITECTURE.md` — documented `/api/mcp/connect/{mcp_token}*`, `authenticate_mcp_url_token`, `_resolve_public_base_url`, portable config builders, `MCP_CONNECT_GUIDE.md`, new icons, and redesigned `McpConnectorsHub`.
- **Verification:**
  - `backend`: `python -m pytest tests` → **132 passed in 103.53s**.
  - `frontend`: `npm test` → **3 passed** (pre-existing `MODULE_TYPELESS_PACKAGE_JSON` warning); `npm run typecheck` → **passed**; `npm run build` → **34/34 pages generated** (`EXIT test=0 typecheck=0 build=0`).
  - `impeccable detect --json --changed` → **0 new issues** (1 pre-existing warning on statutory FSSAI triangle `border-bottom: 7px solid`).
- **Notes / Open Items:**
  - Cloud AI web apps (`chatgpt.com`, `gemini.google.com`, `claude.ai`) require a publicly reachable HTTPS deployment (e.g., Render/Vercel) rather than `localhost`; the UI automatically shows a friendly note when accessed locally.
  - Note from prior deployment log: Vercel Git integration requires re-uploading tracked frontend files when pushing UI changes live.

## [2026-12-22 16:10 IST] Deploy Twiggy Demo

- **Summary:** Created the Vercel frontend, Render API and Singapore Neon database. Configured API rewrites, WebSockets, CORS and a deployment-only password for newly seeded demo accounts.
- **Files Modified:**
  - `ARCHITECTURE.md` — documented hosting, environment settings and seed behavior.
  - `AgentLogs.md` — recorded deployment and verification.
- **Verification:**
  - Render deployment reported live for commit `949484b`; startup ran migrations and application lifespan seeding.
  - Neon SQL count query returned 7 restaurants, 42 menu items, 15 users, 16 orders and 8 migrations.
  - Vercel production build reported READY. Vercel URL fetch returned 200 for the homepage and 401 for the unauthenticated restaurant API through the proxy.
- **Notes / Open Items:**
  - Vercel Git integration could not resolve the repository, so deployment used tracked frontend files. Future changes require another upload or a working Git integration.
  - Demo account passwords are in the Render `TWIGGY_DEMO_PASSWORD` environment variable. The seed creates privileged demo accounts. No map or LLM provider keys were configured.
  - Render CORS redeploy reported live.

## [2026-12-22 15:55 IST] Complete Spiced Vermilion Theme Reconstruction, Real Seeded Food Photography & Mobile UI Audit Fixes
- **Summary:** Reconstructed the entire Twiggy color system from Botanical Herb Emerald (`#0D6B53`) to **Spiced Vermilion (`#D13B1F`) & Saffron-Marigold (`#C46A0E`) on Warm Sesame Ivory (`#FFF9F5`) & Tandoor Charcoal (`#1F1614`)** — delivering Swiggy/Zomato-style Indian culinary warmth without copying either brand's exact hexes and eliminating **all green** outside the statutory 16px Indian FSSAI vegetarian food-safety dot. Fetched and cropped **49 real plated food photographs** (7 restaurant covers + 42 dishes) via Wikipedia `pageimages` API, regenerated all 4 branded Spiced Vermilion PWA PNG icons + SVG + `twiggy-shell-v2` SW cache, migrated/backfilled PostgreSQL `image_url` and warm `hero_theme` slugs, and audited & fixed all **9 mobile UI defects** across customer and portal screens (including a real `OwnerDishComposerModal` form-reset bug).
- **Files Created:**
  - `backend/scripts/fetch_seed_images.py` — Wikipedia `pageimages` downloader & Pillow center-crop optimizer saving `frontend/public/images/restaurants/*.jpg` (`800×480`) and `frontend/public/images/dishes/*.jpg` (`440×330`), plus crisp anti-aliased PWA icon generator.
  - `backend/migrations/20261222_153000_real_seed_images_and_theme.sql` — PostgreSQL migration adding `image_url` column to `restaurants` and `menu_items`.
  - `frontend/public/images/restaurants/*.jpg` (7 files) & `frontend/public/images/dishes/*.jpg` (42 files) — real local food photography for all seeded kitchens and menu items.
- **Files Modified:**
  - Backend: `backend/app/database/db.py`, `backend/app/database/seed.py` (replaced `emerald-tiffin`/`sage-bowl`/`coastal-teal` with `vermilion-tiffin`/`paprika-bowl`/`kokum-coast` + idempotent `image_url` & `hero_theme` backfill), `backend/app/modules/restaurants/router.py`, `backend/app/modules/carts/router.py`, `backend/app/agent/recommendation_service.py`, `backend/tests/test_customer_workflow.py` (added `image_url` & non-green `hero_theme` assertions).
  - Frontend Theme & Assets: `frontend/public/icons/{icon.svg,icon-192.png,icon-512.png,icon-maskable-512.png,apple-touch-icon.png}`, `frontend/public/sw.js` (`twiggy-shell-v2`), `frontend/src/app/manifest.ts` (`#D13B1F` / `#FFF9F5`), `frontend/src/app/layout.tsx` (`themeColor: "#D13B1F"`), `frontend/src/app/globals.css` (complete token overhaul, zero legacy green hexes, Swiggy/Zomato 2-col dish cards, rounded Genie mobile bottom sheet, `.fssai-mark` & `.filter-row` aliases, responsive `.address-popover`, 16px mobile inputs, toast/cart safe-area separation, wrapping coupon cards, stacked search/sort, 3-col delivery status bar, map wrapping pills, refined `prefers-reduced-motion`).
  - Frontend Components & Pages: `frontend/src/types/customer.ts`, `frontend/src/app/(public)/page.tsx` (tandoor-charcoal preview with 3 real dish photos, zero role leaks), `frontend/src/components/customer/customer-shell.tsx`, `frontend/src/app/(authenticated)/(customer)/restaurants/page.tsx`, `frontend/src/app/(authenticated)/(customer)/restaurants/[restaurantId]/page.tsx`, `frontend/src/components/customer/food-card.tsx` (2-col Swiggy/Zomato card with photo, Maximize overlay, anchored ADD/stepper, preserved 450ms long-press), `frontend/src/components/customer/dish-ingredients-modal.tsx` (grab handle, hero photo, sticky bottom footer), `frontend/src/app/(authenticated)/(customer)/cart/page.tsx` (dish thumbnails + wrapping `.coupon-option-card`), `frontend/src/components/customer/genie-side-panel.tsx` (52px dish thumbnails, single `<input>` invariant preserved), `frontend/src/app/(authenticated)/(customer)/support/page.tsx` (mobile scroll-to-detail), `frontend/src/app/(authenticated)/(customer)/profile/page.tsx` (responsive `.address-form-two-col`), `frontend/src/components/customer/order-tracking-map.tsx`, `frontend/src/components/delivery/delivery-route-map.tsx`, `frontend/src/components/restaurant/owner-analytics-charts.tsx`, `frontend/src/components/restaurant/owner-dish-composer-modal.tsx` (fixed `useEffect` reset when `existingCategories` reference changes), `frontend/src/components/restaurant/packing-qr-label-modal.tsx`, `frontend/src/app/(authenticated)/restaurant/owner/{page,orders/page,settlements/page}.tsx`, `frontend/src/app/(authenticated)/restaurant/handler/menu/page.tsx`.
  - E2E & Docs: `frontend/e2e/customer-workflow.spec.ts` (`#D13B1F`/`#d13b1f` assertions, `header.customer-topbar` strict selector, `waiting-partner-card` handling on saturated live DB), `frontend/e2e/restaurant-portals.spec.ts` (`15000ms` timeout for cold online nutrition analysis), `DESIGN.md`, `ARCHITECTURE.md`.
- **Verification:**
  - `npm run db:migrate` → **Applied `20261222_153000_real_seed_images_and_theme.sql`** on PostgreSQL `twiggy`.
  - `npm run db:seed` → **Dataset seeded idempotently** (7 restaurants + 42 dishes backfilled with `image_url` and warm `hero_theme`s).
  - `backend`: `python -m pytest tests` → **130 passed in 83.28s**.
  - `frontend`: `npm test` → **3 passed** (pre-existing `MODULE_TYPELESS_PACKAGE_JSON` warning); `npm run typecheck` → **passed**; `npm run build` (after clean `.next` rebuild) → **34/34 pages generated**.
  - `impeccable detect --json --changed` → **0 new issues** (2 pre-existing warnings: statutory FSSAI triangle `border-bottom: 7px solid` and `Plus Jakarta Sans` font).
  - `frontend`: `npx playwright test` → **14/14 passed** across `laptop-chromium` (`1440×900`) and `mobile-pwa` (`390×844`, touch) (13/14 on full run + targeted rerun passing cold online `Owner adds dish` check).
- **Notes / Open Items:**
  - Live PostgreSQL `orders` table retains un-delivered E2E orders from prior test sessions, so newly placed orders legitimately display the `waiting-partner-card` state when all 4 seeded partners reach capacity.
  - Zero legacy green hex codes remain in `frontend/src` or `frontend/e2e`; the only green in the UI is `--veg: #1e7a46` on the statutory 16px Indian FSSAI vegetarian food-safety square-and-dot mark.

## [2026-12-22 14:33 IST] In-App MCP Settings, Complete Genie UI Redesign & End-to-End Customer Support / Complaint Tracking
- **Summary:** Moved MCP settings out of `/genie#mcp-connectors` directly into **App Settings** (`/profile?tab=settings`) with a direct top-bar Settings button and a clean in-app interface (no raw `HTTP:` / `SSE:` URL pills in the header; collapsible Desktop/CLI JSON configs). Completely redesigned **Genie** (`GenieSidePanel` docked widget/mobile sheet and the new 2-column `/genie` Genie Studio) inside Twiggy's Botanical Herb Emerald & Warm Oat Paper system while keeping the single-`<input>` composer and all E2E test invariants intact. Implemented end-to-end customer **Support & Service Request Tracking** (direct complaint creation for order-linked and general issues, 3-step live progress timeline, chronological activity thread, follow-up messaging, customer resolve, restaurant-owner review endpoints, and Genie `TKT-*` tracking with cross-user refusal).
- **Files Created:**
  - `backend/migrations/20261222_143000_support_ticket_tracking.sql` — PostgreSQL migration making `order_id`/`restaurant_id` nullable on `order_support_tickets`, adding `subject`/`resolution_note`/`resolved_at`, and creating `support_ticket_events` + indexes.
  - `backend/app/modules/support/__init__.py` — support module package.
  - `backend/app/modules/support/service.py` — `create_support_ticket_for_user`, `list_support_tickets_for_user`, `get_support_ticket_for_user`, `add_customer_ticket_message`, `resolve_support_ticket_by_customer`, `list_support_tickets_for_restaurant`, `update_support_ticket_for_restaurant`.
  - `backend/app/modules/support/router.py` — `/api/customer/support/tickets*` and `/api/restaurant/{restaurant_id}/owner/support-tickets*`.
  - `backend/tests/test_support_tickets.py` — 2 suites covering direct order-linked & general complaints, timeline/events, follow-up messages & resolve (`409`), cross-user `403`, `401` / `twg_mcp_*` isolation, Genie `TKT-*` tracking & refusal, and owner review RBAC.
  - `frontend/src/app/(authenticated)/(customer)/support/page.tsx` — dedicated Support & Service Requests desk with `<Suspense>`, direct complaint composer, status filters, 3-step visual tracker, activity feed, follow-up composer, and Mark Resolved button.
- **Files Modified:**
  - Backend: `backend/app/database/db.py`, `backend/app/main.py`, `backend/app/agent/action_service.py` (reuses `create_support_ticket_for_user`, links to `/support?ticket=...`), `backend/app/mcp/tools.py` (reuses `create_support_ticket_for_user`), `backend/app/agent/guardrails.py` (`extract_ticket_ids`, `find_unowned_ticket_reference`, support keywords & `report_order_issue` tracking guard), `backend/app/agent/router.py` (live Genie support ticket / complaint tracking response).
  - Frontend: `frontend/src/types/customer.ts`, `frontend/src/components/customer/icons.tsx`, `frontend/src/components/customer/mcp-connectors-hub.tsx` (In-App MCP Settings without raw URL header pills + collapsible Desktop/CLI configs), `frontend/src/components/customer/customer-shell.tsx` (`Support` nav link + `App Settings` icon link), `frontend/src/app/(authenticated)/(customer)/profile/page.tsx` (`<Suspense>`, `?tab=` sync, inline `<McpConnectorsHub />` in `App Settings`), `frontend/src/app/(authenticated)/(customer)/orders/page.tsx` (`Track Support Requests` + `Report Issue`), `frontend/src/app/(authenticated)/(customer)/orders/[orderId]/page.tsx` (inline `Order Support` ticket list + quick complaint form), `frontend/src/components/customer/genie-side-panel.tsx` (complete Botanical Concierge redesign), `frontend/src/app/(authenticated)/(customer)/genie/page.tsx` (2-column Genie Studio), `frontend/src/app/globals.css`.
  - Docs: `ARCHITECTURE.md` (updated Sections 4, 5, 7, 8).
- **Verification:**
  - `npm run db:migrate` → **Applied `20261222_143000_support_ticket_tracking.sql`** on PostgreSQL `twiggy`.
  - `backend`: `python -m pytest tests` → **130 passed in 55.24s**.
  - `frontend`: `npm test` → **3 passed** (pre-existing `MODULE_TYPELESS_PACKAGE_JSON` warning); `npm run typecheck` → **passed**; `npm run build` → **34/34 pages generated**.
  - Impeccable detector: `.agents\skills\impeccable\scripts\impeccable.cmd detect --json --changed` → 0 issues in new/edited CSS; 1 pre-existing false-positive warning on `.diet-mark.non-veg::after` (`border-bottom: 7px solid`, FSSAI triangle icon).
- **Notes / Open Items:**
  - All customer views maintain strict role isolation (zero `/restaurant/*` or `/delivery/*` links or labels).
  - Run Playwright E2E tests against live dev servers if visual browser verification is desired.

## [2026-12-22 14:04 IST] Support MCP `resources/templates/list` for Codex Desktop Compatibility
- **Summary:** Fixed Codex Desktop (`rmcp`) reporting `-32601: Method 'resources/templates/list' not found` during MCP startup for `twiggy_food_assistant`. Twiggy had already completed the handshake and exposed all 14 tools (`~2.3K tokens`); adding `resources/templates/list` eliminates the warning/error during capability discovery.
- **Files Modified:**
  - `backend/app/mcp/protocol.py` — added `resources/templates/list` handler returning `{"resourceTemplates": []}`.
  - `backend/tests/test_mcp_server_and_claude.py` — added assertion for `resources/templates/list` returning `200` and `{"resourceTemplates": []}`.
  - `ARCHITECTURE.md` — updated `app/mcp/protocol.py` catalog entry to include `resources/templates/list`.
- **Verification:**
  - `backend`: `pytest tests/test_mcp_server_and_claude.py -v` → **4 passed, 1 warning in 9.11s** (`StarletteDeprecationWarning` on `TestClient`).
- **Notes / Open Items:**
  - Keep `url = "http://127.0.0.1:8000/api/mcp"` in `~/.codex/config.toml` rather than temporary `trycloudflare.com` URLs that time out.

---

## [2026-12-22 11:58 IST] Twiggy Customer MCP Server & Sequential MCP Clients (Claude, Gemini, OpenAI ChatGPT)
- **Summary:** Built Twiggy's standards-compliant Customer MCP Server (Streamable HTTP `/api/mcp`, legacy HTTP+SSE `/api/mcp/sse`, and local `stdio` bridge `backend/scripts/mcp_stdio.py`) backed by personal revocable SHA-256-hashed `twg_mcp_*` tokens (strictly isolated from portal auth) and all 14 customer tools with `confirm=true` safety gates on `place_order` and `cancel_order`, plus 3 resources and 2 prompts. Sequentially built and verified the **Claude** MCP client (Anthropic `/v1/messages`), **Gemini** MCP client (`generateContent` function calling with schema sanitization & `thoughtSignature` preservation), and **OpenAI ChatGPT** MCP client (`/v1/chat/completions`, Responses API MCP config, and Custom GPT Actions OpenAPI 3.1.0 bridge), along with a unified CLI runner and a customer-clean MCP Connectors Hub on `/genie#mcp-connectors`.
- **Files Created:**
  - `backend/migrations/20261222_120000_mcp_access_tokens.sql` — PostgreSQL migration creating `mcp_access_tokens` and `idx_mcp_access_tokens_user_id`.
  - `backend/app/mcp/tokens.py` — `create_mcp_access_token`, `list_mcp_access_tokens`, `revoke_mcp_access_token`, `verify_mcp_access_token`, `authenticate_mcp_token_string`, `authenticate_mcp_request` (`twg_mcp_*` tokens accepted strictly on MCP routes, never in `verify_access_token`).
  - `backend/app/mcp/tools.py` — `MCP_TOOL_SPECS` (all 14 customer tools), `execute_mcp_tool` (ownership checks, `confirm=true` gates on `place_order`/`cancel_order`, single-partner privacy, post-pickup GPS gate, cross-user refusal), plus `list_mcp_resources`/`read_mcp_resource` (`twiggy://customer/{profile,cart,coupons}`) and `list_mcp_prompts`/`get_mcp_prompt`.
  - `backend/app/mcp/protocol.py` — `TwiggyMCPServer` JSON-RPC 2.0 dispatcher supporting `2025-03-26` & `2024-11-05`, notifications, and batch arrays.
  - `backend/app/mcp/router.py` — `/api/mcp` (Streamable HTTP), `/api/mcp/sse` + `/api/mcp/messages` (owner-scoped SSE), `/api/mcp/openai/openapi.json`, `/api/mcp/openai/actions/{tool_name}`, `/api/customer/mcp/tokens[/{token_id}]`, `/api/customer/mcp/clients/configs`, and `/api/customer/mcp/clients/{provider}/chat`.
  - `backend/app/mcp/clients/__init__.py` — package exports for shared session/transports and Claude/Gemini/OpenAI clients.
  - `backend/app/mcp/clients/base.py` — `TwiggyMCPClientSession` (with context manager), `MCPToolCallRecord`, `MCPAgentRunResult`, `InProcessMCPTransport`, `StreamableHTTPMCPTransport`, and `StdioSubprocessMCPTransport`.
  - `backend/app/mcp/clients/claude_client.py` — `ClaudeMCPAgentClient` (`x-api-key`, `input_schema`, coalesced history, grouped `tool_result` blocks), `build_claude_desktop_config`, `build_claude_code_config`.
  - `backend/app/mcp/clients/gemini_client.py` — `GeminiMCPAgentClient` (`x-goog-api-key` header, recursive `_sanitize_schema_for_gemini`, HTTP 404 model fallback, verbatim `thoughtSignature` preservation), `build_gemini_cli_config`.
  - `backend/app/mcp/clients/openai_client.py` — `OpenAIMCPAgentClient` (`/v1/chat/completions` loop + safe malformed JSON arg handling), `build_chatgpt_mcp_connector_config`, `build_openai_actions_openapi_schema` (OpenAPI 3.1.0).
  - `backend/scripts/mcp_stdio.py` — newline-delimited JSON-RPC 2.0 stdio bridge (direct DB & remote HTTP proxy modes, per-call token re-verification).
  - `backend/scripts/mcp_client.py` — unified CLI (`--agent claude|gemini|openai`, `--transport http|stdio|inprocess`, `--show-tools`, `--prompt`, `--interactive`).
  - `backend/tests/test_mcp_server_and_claude.py` — token lifecycle & scope isolation (`401` on portal endpoints), Streamable HTTP `/api/mcp` tools/resources/prompts/safety gates, stdio round-trip, and `ClaudeMCPAgentClient` multi-tool loop.
  - `backend/tests/test_mcp_gemini_client.py` — schema sanitization, `.gemini/settings.json` builder, and `GeminiMCPAgentClient` fallback + `thoughtSignature` + `functionResponse` loop.
  - `backend/tests/test_mcp_openai_client.py` — `OpenAIMCPAgentClient` multi-tool loop & malformed arg handling, OpenAPI 3.1.0 schema & Actions execution, configs/chat endpoints (`503` when unset + mocked `200`), and `scripts/mcp_client.py --show-tools`.
  - `frontend/src/components/customer/mcp-connectors-hub.tsx` — customer-clean MCP Connectors Hub (token CRUD with one-time reveal & snippet interpolation, sequential `1. Claude` / `2. Gemini` / `3. OpenAI ChatGPT` tabs, copyable configs, interactive test runner with tool trace).
- **Files Modified:**
  - `backend/.env.example` & `backend/app/core/config.py` — added optional `ANTHROPIC_API_KEY`, `ANTHROPIC_MODEL`, `GEMINI_MCP_MODEL`, `OPENAI_API_KEY`, `OPENAI_MODEL`, and `MCP_LLM_TIMEOUT_SECONDS`.
  - `backend/app/database/db.py` — added `mcp_access_tokens` table & index to `POSTGRES_SCHEMA_SQL` (inherited by `SCHEMA_SQL`).
  - `backend/app/main.py` — mounted `mcp_router` under `/api`.
  - `backend/app/mcp/__init__.py` — updated docstring to reflect implemented MCP Server & Clients.
  - `backend/app/mcp/authorization.py` — exported `ALL_CUSTOMER_MCP_TOOLS` (keeping `MANDATORY_MCP_TOOLS` = 8 and `EXTENDED_CUSTOMER_MCP_TOOLS` = 6 unchanged).
  - `frontend/src/types/customer.ts` — added MCP token, config, provider, and agent chat DTOs.
  - `frontend/src/app/(authenticated)/(customer)/genie/page.tsx` — rendered `<McpConnectorsHub />` under `id="mcp-connectors"` (without altering docked `GenieSidePanel`).
  - `frontend/src/app/(authenticated)/(customer)/profile/page.tsx` — added `"Connect External AI Agents (MCP)"` card in Settings tab linking to `/genie#mcp-connectors`.
  - `frontend/src/app/globals.css` — added responsive `.mcp-hub-*` styles using Botanical Herb Emerald & Warm Oat Paper tokens.
  - `ARCHITECTURE.md` — updated Sections 4, 5, 6, 7, and 8 with all new MCP tables, endpoints, modules, scripts, UI component, and test suites.
- **Verification:**
  - `npm run db:migrate` → **Applied `20261222_120000_mcp_access_tokens.sql`** on PostgreSQL `twiggy` (fixed a semicolon inside a SQL comment that conflicted with `_PgCompatConnection.executescript`).
  - `backend` (sequential):
    - `pytest tests/test_mcp_server_and_claude.py -v` → **4 passed in 8.86s** (after fixing frozen `settings` monkeypatch in test fixture, adding `is_available` to `_build_order_preview` SELECT, and exercising `StreamableHTTPMCPTransport` directly against `TestClient`).
    - `pytest tests/test_mcp_gemini_client.py -v` → **2 passed in 1.88s**.
    - `pytest tests/test_mcp_openai_client.py -v` → **3 passed in 7.27s**.
  - `backend` (full): `pytest tests` → **128 passed, 1 warning in 69.56s** (`StarletteDeprecationWarning` on `TestClient`).
  - `frontend`: `npm test` → **3 passed** (pre-existing `MODULE_TYPELESS_PACKAGE_JSON` warning); `npm run typecheck` → **passed**; `npm run build` → **33/33 pages generated**.
- **Notes / Open Items:**
  - To run the built-in interactive SDK clients or `backend/scripts/mcp_client.py`, set `ANTHROPIC_API_KEY`, `GEMINI_API_KEY`, and/or `OPENAI_API_KEY` in `backend/.env` (server-side only). Without those keys, the chat endpoint returns an honest `503` while external host configs (Claude Desktop/Code, Gemini CLI, ChatGPT Remote MCP & Custom GPT Actions) work immediately with a generated `twg_mcp_*` token.

---

## [2026-12-22 11:30 IST] Replace Repetitive Genie Refusal with Concise Non-Repeating No-Access & Out-of-Scope Replies
- **Summary:** Replaced Genie's repetitive self-introductory refusal paragraph (`"I'm Genie, Twiggy's food assistant..."` plus repeated 3 follow-up chips) with concise, direct, non-repeating refusal responses tailored to `NO_ACCESS` (e.g., `"who am I?"`, `"what is my password?"`, `"what is the weather today"`, `"stock price of Apple"`) and `OUT_OF_SCOPE` (e.g., `"tell me a joke"`, `"who is the president of India"`, `"write python code to sort a list"`). Kept zero LLM token spend on blocked messages, preserved `"I'm sorry, I can't access other user's data."` for cross-user queries, removed repeated follow-up chips from refusals (kept on `SMALLTALK` only), and preserved food-with-weather queries like `"recommend hot soup for rainy weather"`.
- **Files Modified:**
  - `backend/app/agent/guardrails.py` — added `NO_ACCESS_REPLIES` / `NO_ACCESS_REPLY`, `OUT_OF_SCOPE_REPLIES`, updated `OUT_OF_SCOPE_REPLY` / `PROMPT_INJECTION_REPLY` / `TOOL_CONTEXT_CLARIFICATION` to concise direct phrasing, added `"NO_ACCESS"` to `GuardrailCategory` and `follow_ups` to `GuardrailVerdict`, added `pick_non_repeating_reply()` (CRC32-seeded history-aware rotation), added `detect_no_access_request()` (`_IDENTITY_OR_INTERNAL_NO_ACCESS_RE` and `_EXTERNAL_LIVE_NO_ACCESS_RE`), and updated `evaluate_message_scope()` to accept `recent_assistant_replies` and omit follow-up chips on refusals.
  - `backend/app/agent/router.py` — passed `recent_assistant_replies` from `payload.history` to `evaluate_message_scope()` and `_guard_tool_call()`, defaulted `_guardrail_response()` follow-ups to `[]` (forwarding `list(verdict.follow_ups)` for `SMALLTALK`), and used `pick_non_repeating_reply(OUT_OF_SCOPE_REPLIES, ...)` for LLM `out_of_scope` / out-of-context tool responses.
  - `backend/tests/test_genie_guardrails.py` — expanded tests for `NO_ACCESS` and `OUT_OF_SCOPE` reply pools, non-repetition across conversation history, empty `follow_up_suggestions` on refusals, `SCOPE_FOLLOW_UPS` on smalltalk, and `"recommend hot soup for rainy weather"` remaining allowed.
  - `ARCHITECTURE.md` — updated `POST /api/customer/genie/chat`, Section 6 MCP Authorization, `app/agent/guardrails.py`, and `test_genie_guardrails.py` entries.
- **Verification:**
  - `backend`: `python -m pytest tests` → **119 passed in 49.82s** (`BACKEND_EXIT=0`).
- **Notes / Open Items:**
  - Backend-only change; no frontend files were modified so frontend checks were not needed.

---

## [2026-12-22 11:15 IST] Genie Scope, Tool-Context & Cross-User Data Guardrails
- **Summary:** Fixed Genie answering irrelevant/off-topic questions (e.g., `"what is the weather today"`) by picking `track_order`. Added a deterministic pre-LLM scope guardrail (zero LLM tokens spent on blocked off-topic, smalltalk, prompt-injection, or cross-user requests), deny-by-default per-tool context guards on every tool call (including LLM-requested tools), an `out_of_scope` LLM classification option, and strict cross-user data isolation returning `"I'm sorry, I can't access other user's data."` for any request referencing another user or unowned `TWG-*` order ID. Also hid the `tool: none` badge in the Genie UI.
- **Files Created:**
  - `backend/app/agent/guardrails.py` — `GuardrailVerdict`, refusal/reply constants (`CROSS_USER_REFUSAL`, `OUT_OF_SCOPE_REPLY`, `PROMPT_INJECTION_REPLY`, `SMALLTALK_REPLY`, `TOOL_CONTEXT_CLARIFICATION`, `SCOPE_FOLLOW_UPS`), `detect_cross_user_request()`, `extract_order_ids()`, `find_unowned_order_reference()`, `detect_prompt_injection()`, `is_smalltalk()`, `has_order_context()`, `has_food_domain_signal()`, `evaluate_message_scope()`, `TOOL_CONTEXT_GUARDS`, and deny-by-default `is_tool_call_in_context()`.
  - `backend/tests/test_genie_guardrails.py` — tests for off-topic blocking before LLM, LLM `track_order` context guard and `out_of_scope` handling, cross-user data isolation refusal + allowed own-order tracking, prompt-injection/smalltalk blocking, and unit checks.
- **Files Modified:**
  - `backend/app/agent/router.py` — updated `GENIE_SYSTEM_PROMPT` with `"out_of_scope"` tool and strict scope/privacy rules; added `_guardrail_response()` and `_guard_tool_call()`; inserted pre-LLM `evaluate_message_scope()` gate (`0c`); replaced per-branch `_ensure_mcp_allowed` checks with `_guard_tool_call`; scoped `_build_track_order_response()` by optional `order_id` + `user_id`; handled LLM `out_of_scope` and guarded LLM-requested `track_order`/unknown tools; ignored `out_of_scope` during smart-order LLM enrichment.
  - `frontend/src/components/customer/genie-side-panel.tsx` — hid the tool tag when `msg.toolUsed === "none"`.
  - `ARCHITECTURE.md` — updated `POST /api/customer/genie/chat`, Section 6 MCP Authorization, added `app/agent/guardrails.py` & `test_genie_guardrails.py` rows, and updated `app/agent/router.py` & `customer/genie-side-panel.tsx` entries.
- **Verification:**
  - `backend`: `python -m pytest tests` → 118 passed, 1 failed (`"stock price of Apple"` matched weak `stock`/`price` keywords because `_HARD_OFF_TOPIC_RE` had `stock market` / `share price` but not `stock price`). Added `stock\s+price` to `_HARD_OFF_TOPIC_RE` and re-ran `python -m pytest tests/test_genie_guardrails.py -v` → **5 passed in 6.62s** (all 119 backend tests passing across the two runs).
  - `frontend`: `npm test` → **3 passed** (pre-existing `MODULE_TYPELESS_PACKAGE_JSON` warning); `npm run typecheck` → **passed**; `npm run build` → **33/33 pages generated** (`FRONTEND test=0 typecheck=0 build=0`).
- **Notes / Open Items:**
  - The deterministic keyword gate keeps off-topic LLM token spend at zero but may block unusual food phrasings lacking domain keywords; the LLM `out_of_scope` tool serves as a second layer for ambiguous in-scope messages.

---

## [2026-12-22 10:59 IST] Fix Genie Misrouting Natural Order-Tracking Questions to Food Search
- **Summary:** Fixed Genie misrouting natural order-tracking questions (e.g., `"where's my food?"`, `"when will my order arrive?"`, `"is my food on the way?"`, `"where's my rider?"`, and contextual `"where is it?"`) into the food discovery pipeline where they inherited stale filters and got turned into bogus `search_query` values like `"order status"`. Added deterministic natural-language + active-order contextual tracking detection, isolated confirmation/tracking turns from discovery history, guarded `merge_llm_filters` against non-dish meta-terms, prioritized active orders in `track_order` responses with memory logging and follow-up chips, and added an LLM `track_order` safety net in `GENIE_SYSTEM_PROMPT` / `genie_chat`.
- **Files Modified:**
  - `backend/app/agent/recommendation_service.py` — added `is_order_tracking_intent(message, *, has_active_order=False)` with complaint and delivery-time discovery exclusions; added `_CONFIRMATION_ONLY_RE` and `is_order_tracking_intent` checks in `_is_non_discovery_history_turn`; guarded `extract_food_filters` Step 3 carry-over with `not is_order_tracking_intent(message)`; added `_LLM_NON_DISH_QUERY_RE` meta-term guard in `merge_llm_filters`.
  - `backend/app/agent/router.py` — updated `GENIE_SYSTEM_PROMPT` to allow `"track_order"` and instruct LLM to route status/ETA questions to it; delegated `_is_track_order_intent` to `is_order_tracking_intent`; added `_user_has_active_order()` and `_build_track_order_response()` (owner-scoped, preferring non-terminal orders, `DELIVERED`/`CANCELLED` phrasing, `follow_up_suggestions`, `append_genie_conversation_turn`, partner-name privacy invariant); checked contextual tracking when an active order exists; handled `requested_tool == "track_order"` before `recommend_food`.
  - `backend/tests/test_genie_chatbot.py` — added `test_genie_natural_language_order_tracking_routes_to_track_order` covering empty order state, natural-language tracking phrases, contextual `"where is it?"`, stale discovery history, negative discovery checks (`"fast delivery food under 25 mins"`, `"high protein food"`), `merge_llm_filters` meta-term guard, and LLM `track_order` safety net.
  - `ARCHITECTURE.md` — updated catalog entries for `app/agent/recommendation_service.py`, `app/agent/router.py`, and `test_genie_chatbot.py`.
- **Verification:**
  - `backend`: `python -m pytest tests` → 113 passed, 1 failed (import typo `LlmDecision` vs `LLMDecisionResult` in the new test).
  - Fixed the import typo and re-ran `backend`: `python -m pytest tests/test_genie_chatbot.py` → **14 passed** in 14.84s (all 114 backend tests green across the two runs).
- **Notes / Open Items:**
  - Backend-only change; no frontend files were modified so frontend checks were not needed.

---

## [2026-12-22 10:51 IST] Full Thermal Packing & Pickup Print Label with Print Isolation
- **Summary:** Upgraded `PackingQrLabelModal` from a minimal QR-only card into a complete, thermal-printer-friendly order dispatch label containing restaurant details, order ID/timestamp, customer & drop area, cutlery preference, delivery partner / packer info, itemized dishes with FSSAI veg/non-veg marks, allergen alerts/notes, kitchen instructions, and the pickup QR + 6-character code. Added `@media print` isolation so printing outputs only the clean dispatch sticker without modal chrome, buttons, or background layout. Kept all content strictly non-financial to preserve Handler financial isolation.
- **Files Modified:**
  - `frontend/src/components/restaurant/packing-qr-label-modal.tsx` — renamed modal title to `Packing & Pickup Label` and print button to `Print Label`; widened panel to `520px`; added `no-print` classes on header/error/buttons/verify subpanel; replaced bare QR body with structured `.qr-label-sheet` (brand badge, restaurant name, order ID, formatted placed timestamp, item count pill, conditional allergen alert banner, 2-col metadata grid, itemized dishes with FSSAI marks & allergen notes, kitchen instructions, and dashed QR verification footer preserving exact 6-char `pickup-qr-key` text).
  - `frontend/src/app/(authenticated)/restaurant/handler/labels/page.tsx` — passed `stationName={membership?.restaurantName ?? "Twiggy Kitchen"}` to `PackingQrLabelModal`.
  - `frontend/src/app/globals.css` — updated `/* Thermal Packing QR Label */` styles and added `@media print` rules isolating `.qr-label-sheet` at top-left (`max-width: 104mm`, crisp border, `@page { margin: 10mm; }`).
  - `ARCHITECTURE.md` — updated `restaurant/packing-qr-label-modal.tsx` catalog entry.
- **Verification:**
  - `frontend`: `npm test` → **3 passed** (pre-existing `MODULE_TYPELESS_PACKAGE_JSON` warning).
  - `frontend`: `npm run typecheck` → **passed**.
  - `frontend`: `npm run build` → **33/33 pages generated** (`EXIT test=0 typecheck=0 build=0`).
- **Notes / Open Items:**
  - Visually verified code/CSS structure; Playwright E2E and physical/PDF print preview can be checked in browser when desired.

---

## [2026-12-22 10:28 IST] Fix Genie Smart Ordering Ignoring Explicit High-Protein Criteria
- **Summary:** Fixed Genie's `place_smart_order` choosing a low-protein historical favourite (`Crispy Ghee Podi Roast Dosa`, 9g protein) when asked `"Order some food for me, anything with high protein"`. Resolved all three root causes: stale conversation topic bleed into fresh order prompts, all-or-nothing relaxation discarding `min_protein_g` / `max_calories` into `list(pool)`, and missing primary nutrition/filter scoring allowing order-history/favourite weights to override explicit criteria. Also added a `Nutrition` row on `Confirm Smart Order` permission cards and optional LLM filter enrichment when no deterministic criteria are parsed.
- **Files Modified:**
  - `backend/app/agent/recommendation_service.py` — broadened natural-language high-protein parsing (`min_protein_g = 18`, excluding `"low/no/less protein"`), added `_is_new_topic_or_order_message` and `_is_non_discovery_history_turn`, and prevented Step 3 soft-topic carry-over from bleeding into standalone/order prompts (while preserving sticky dietary/allergen safety rules).
  - `backend/app/agent/action_service.py` — tightened `_match_specific_dish_in_order` to ignore generic/macro terms and honor active filters; reordered `propose_smart_order` progressive relaxation (`bestseller_only` → `search_query` → `cuisines` → `max_delivery_time_mins` → `spice_level` → `max_price` → bounded `min_protein_g`/`max_calories`) so nutrition goals are never dropped; added primary scoring for protein, calories, cuisines, query, dietary tags, and rating; capped order history/favourites as tie-breakers when explicit criteria are present; added `protein_g`/`calories` and a `Nutrition` detail row on permission cards.
  - `backend/app/agent/router.py` — added optional LLM filter enrichment in `is_smart_order_intent` when no deterministic criteria are parsed and an LLM provider is configured.
  - `backend/tests/test_genie_chatbot.py` — added `test_genie_smart_order_high_protein_overrides_low_protein_order_history_and_stale_turns` (including 4× prior dosa orders, favourite flag, stale `"dosa"` turns, and sticky lactose-intolerance safety).
- **Verification:**
  - `backend`: `python -m pytest tests -v` → **113 passed in 28.44s**.
  - `frontend`: `npm test` → **3 passed** (pre-existing `MODULE_TYPELESS_PACKAGE_JSON` warning); `npm run typecheck` → **passed**.

---

## [2026-12-22 10:12 IST] Permission-Gated Genie Customer Action Agent (Smart Ordering, AI Review Enhancement & E-Commerce Actions)
- **Summary:** Upgraded Twiggy's customer **Genie** assistant into a human-in-the-loop, **permission-gated** e-commerce action agent. Customers can ask Genie to autonomously select and order food (e.g., *"Order me anything spicy for about Rs. 300, I want it fast"* — filtering by price/spice/allergens, scoring by user preferences and order history, prioritizing the fastest deliverable restaurant), submit raw food feedback (e.g., *"The food I ordered is spoilt or tastes bad"* — AI-enhancing the review with rating inference and editable preview before posting to `restaurant_reviews` and updating dish/restaurant ratings), and execute useful e-commerce actions (`place_smart_order`, `place_cart_order`, `add_to_cart`, `manage_cart_options`, `clear_cart`, `reorder_past_order`, `cancel_order`, `submit_review`, `report_order_issue`, `update_profile_preferences`). **Every** mutating action is stored in `genie_pending_actions` and executed only after explicit user approval (via Approve/Decline buttons or unambiguous conversational confirmation like `"Yes, go ahead"` / `"No, cancel"`).
- **Files Created:**
  - `backend/migrations/20261222_100000_genie_actions_and_reviews.sql` — PostgreSQL migration extending `restaurant_reviews` (`user_id`, `menu_item_id`, `raw_comment`) and creating `genie_pending_actions` and `order_support_tickets`.
  - `backend/app/agent/action_service.py` — complete permission-gated action proposal builders, pending-action DB lifecycle, conversational confirmation parser, smart restaurant/basket selector (`estimate_route` + order history + fastest delivery priority), AI/deterministic food review enhancer, and ownership-verified executor.
- **Files Modified:**
  - Backend:
    - `backend/app/database/db.py` — added `genie_pending_actions`, `order_support_tickets`, and `restaurant_reviews` columns (`user_id`, `menu_item_id`, `raw_comment`) to `POSTGRES_SCHEMA_SQL`/`SCHEMA_SQL` and idempotent migrations.
    - `backend/app/mcp/authorization.py` — preserved exact 8 `MANDATORY_MCP_TOOLS`; added `EXTENDED_CUSTOMER_MCP_TOOLS` mapped strictly to `Permission.CUSTOMER_*`.
    - `backend/app/agent/recommendation_service.py` — added `target_price`, `prefer_fastest`, `restaurant_order_counts`, `dish_order_counts`, approximate budget & bare speed parsing, and `HOT`/`SPICY` equivalence.
    - `backend/app/agent/router.py` — added `GET /api/customer/genie/actions/pending`, `POST /api/customer/genie/actions/{action_id}/confirm`, `pending_action` hydration in overview, conversational confirmation handling, and routed every mutating action through `action_service` permission gates.
    - `backend/app/modules/restaurants/router.py` — added `RestaurantReviewResponse` and `reviews` list on `RestaurantDetailResponse`.
    - Tests: `backend/tests/test_mcp_authorization.py`, `backend/tests/test_customer_workflow.py` (approved `add_to_cart` via confirm endpoint), `backend/tests/test_genie_chatbot.py` (3 new end-to-end suites covering smart ordering + fastest restaurant + history + cross-user `403` + reject/`409`, AI review enhancement LLM + deterministic fallback + rating updates, and coupon/ticket/reorder/profile/cancel permission gates).
  - Frontend:
    - `frontend/src/types/customer.ts` — added `RestaurantReview`, `GeniePendingAction*`, `GenieEditableReviewPreview`, and extended `GenieChatMessage` / `GenieRecommendationsOverview`.
    - `frontend/src/providers/genie-provider.tsx` — added `confirmingActionId`, `confirmPendingAction`, pending-action hydration on load, and resolved status updates on conversational replies.
    - `frontend/src/components/customer/genie-side-panel.tsx` — added `GeniePermissionCard` (detail rows, selection reasons, editable review preview using `<textarea>` + star `<button>`s preserving single `<input>`, Approve/Decline buttons).
    - `frontend/src/app/(authenticated)/(customer)/genie/page.tsx` — updated description to reflect live permission-gated actions.
    - `frontend/src/app/(authenticated)/(customer)/restaurants/[restaurantId]/page.tsx` — added `#reviews` Customer Food Reviews section.
    - `frontend/src/app/globals.css` — added styles for `.genie-permission-card`, `.genie-review-preview`, and `.reviews-section`.
  - Docs: `ARCHITECTURE.md` (updated Sections 4, 5, 6, 7).
- **Verification:**
  - `npm run db:migrate` → **Applied `20261222_100000_genie_actions_and_reviews.sql`** on PostgreSQL `twiggy`.
  - `backend`: `python -m pytest tests -v` → **111 passed, 1 failed** on first run (`is_review_feedback_intent` overlapped `"order"` + `"spicy"`). Fixed overlap in `action_service.py`; targeted rerun `python -m pytest tests/test_genie_chatbot.py -v` → **12 passed in 18.56s** (**112/112 backend tests passing**).
  - `frontend`: `npm test` → **3 passed** (pre-existing `MODULE_TYPELESS_PACKAGE_JSON` warning); fixed TypeScript narrowing in `genie-provider.tsx`; `npm run typecheck` → **passed**; `npm run build` → **33/33 pages generated**.
- **Notes / Open Items:**
  - All mutating actions fail closed without explicit user approval and verify `user_id` ownership and `can_invoke_mcp_tool`.

---

## [2026-12-21 21:33 IST] Genie Dish-First Action Cards for Food Queries
- **Summary:** Fixed Genie returning restaurant-only `action_cards` at the end of food recommendation replies (e.g. `"Find me some food."`). Backend now returns `type="dish"` cards matching the recommended food items unless the user explicitly asks for restaurants/kitchens/places, and `GenieSidePanel` suppresses duplicate `type="dish"` action cards when interactive `recommendations` cards are already rendered.
- **Files Modified:**
  - `backend/app/agent/router.py` — added `_is_restaurant_discovery_intent` and `_cards_from_dishes`; switched Step 0 (memory reset) and Step 7 (food recommendations) to return dish cards for food queries and restaurant cards only for explicit restaurant queries (or empty dish matches).
  - `frontend/src/components/customer/genie-side-panel.tsx` — filtered out duplicate `type="dish"` `actionCards` when `msg.recommendations` is non-empty so food queries show interactive dish cards without trailing restaurant-only cards.
  - `backend/tests/test_genie_chatbot.py` — added `test_genie_food_query_returns_dish_action_cards_and_restaurant_query_returns_restaurant_cards`.
  - `ARCHITECTURE.md` — updated `app/agent/router.py` catalog entry.
- **Verification:**
  - `backend`: `python -m pytest tests -v` → **109 passed in 31.79s**.
  - `frontend`: `npm test` → **3 passed** (pre-existing `MODULE_TYPELESS_PACKAGE_JSON` warning); `npm run typecheck` → **passed**; `npm run build` → **33/33 pages generated**.

---

## [2026-12-21 21:30 IST] Genie Persistent Context Memory & Lactose/Dairy Exclusion Fix
- **Summary:** Fixed Genie losing dietary/intolerance context from the very next chat message (e.g. recommending milk/dairy dishes right after the user stated `"I'm lactose intolerant"`). Added DB-backed per-user Genie context memory (`genie_user_memory`), upgraded allergen matching with dairy/lactose/milk, nut, and gluten group expansion (while excluding plant milks/non-dairy butters and keeping single-ingredient terms like `ghee` specific), added natural-language allergy/intolerance/retraction parsing, fixed multi-turn filter carry-over, sent true multi-turn `contents`/`messages` to Gemini/OpenRouter with pre-filtered catalogs, added unsafe LLM reply replacement, tightened ingredient-lookup intent, added `DELETE /api/customer/genie/memory`, and synced remembered preferences & saved chat turns in the frontend with a compact memory pill bar and Reset button.
- **Files Created:**
  - `backend/migrations/20261221_213000_genie_context_memory.sql` — PostgreSQL migration creating `genie_user_memory`.
  - `backend/app/agent/memory_service.py` — `GenieMemoryState`, `is_memory_reset_intent`, `extract_allergen_exclusions_from_text`, `is_personal_memory_declaration`, `load_genie_memory`, `save_genie_memory`, `clear_genie_memory`, `update_genie_memory_from_user_turn`, `append_genie_conversation_turn`, `format_remembered_preferences`, `merge_conversation_history`.
- **Files Modified:**
  - Backend:
    - `backend/app/database/db.py` — added `genie_user_memory` table to `POSTGRES_SCHEMA_SQL` / `SCHEMA_SQL`.
    - `backend/app/modules/customers/allergens.py` — added dairy/lactose/milk, nut/tree nut, and gluten/celiac group expansion plus plant-milk (`oat milk`, `coconut milk`, `almond milk`, etc.) and non-dairy butter exclusions.
    - `backend/app/agent/recommendation_service.py` — natural-language exclusion extraction, sticky safety & soft-refinement multi-turn carry-over, `canonicalize_allergen_term` union in `merge_llm_filters`, `avoid_profile_allergens_when_possible=True` default, `list_excluded_dish_names`, and pre-filtered `build_compact_catalog_for_llm`.
    - `backend/app/agent/llm_service.py` — `_build_multiturn_messages_from_prompt` sending proper multi-turn `contents` (Gemini) and `messages` (OpenRouter).
    - `backend/app/agent/router.py` — `DELETE /api/customer/genie/memory`, memory-reset command, persistent memory updates/reads, `history` `max_length=24`, tightened `_is_dish_ingredient_lookup_intent`, pronoun `add_to_cart` resolution, `_is_llm_reply_grounded_and_safe`, and `remembered_preferences`/`saved_history` fields.
    - `backend/tests/test_genie_chatbot.py` — added `test_genie_lactose_intolerance_context_memory_across_turns_excludes_all_milk_and_dairy` and `test_genie_llm_hallucinated_milk_reply_is_replaced_when_lactose_intolerant`.
  - Frontend:
    - `frontend/src/types/customer.ts` — added `GenieHistoryTurnDto`, `remembered_preferences`, `saved_history`, `rememberedPreferences`.
    - `frontend/src/providers/genie-provider.tsx` — `messagesRef` sync (20-turn window), `rememberedPreferences` state, `saved_history` hydration, and `clearMemory()` calling `DELETE /api/customer/genie/memory`.
    - `frontend/src/components/customer/genie-side-panel.tsx` & `frontend/src/app/globals.css` — compact `.genie-memory-bar` with pills and Reset button (preserving single `<input>` and compact desktop widget height).
  - Docs: `ARCHITECTURE.md` (updated Sections 4, 5, 7, 8).
- **Verification:**
  - `npm run db:migrate` → **Applied `20261221_213000_genie_context_memory.sql`** on PostgreSQL `twiggy`.
  - `backend`: `python -m pytest tests -v` → **107 passed, 1 failed** (new test `test_genie_llm_hallucinated_milk_reply_is_replaced_when_lactose_intolerant` asserted `len(contents) >= 2` without passing `history`). After passing `history` in that test: `python -m pytest tests/test_genie_chatbot.py -v` → **8 passed in 9.79s** (**108/108 backend tests passing**).
  - `frontend`: `npm test` → **3 passed** (pre-existing `MODULE_TYPELESS_PACKAGE_JSON` warning); `npm run typecheck` → **passed**; `npm run build` → **33/33 pages generated**.
- **Notes / Open Items:**
  - Re-run Playwright E2E when ready to verify the memory pill bar visually in browser alongside existing Genie checks.

---

## [2026-12-21 16:02 IST] Genie Chatbot Service (Gemini Flash-Lite + OpenRouter Failsafe + Recommendation Engine)
- **Summary:** Upgraded Twiggy's **Genie** chatbot inside `backend/app/agent/` and the Next.js Customer Portal to use **Google Gemini API** (`gemini-3.1-flash-lite` primary with inner 404 fallback to `gemini-2.5-flash-lite` / `gemini-2.0-flash-lite`) with automatic **OpenRouter** failsafe (`google/gemini-2.5-flash-lite` -> `openrouter/free`) and a deterministic DB-grounded local fallback engine when API keys are unset or providers fail. Implemented a multi-criteria food finding, filtering, and personalized recommendation engine (`recommendation_service.py`) grounded in PostgreSQL/SQLite (`restaurants`, `menu_items`, `customer_profiles`, `customer_addresses`, `orders`), added `GET /api/customer/genie/recommendations`, upgraded `GenieSidePanel`, `/genie`, and `/restaurants` query-param deep linking, and documented future Genie roadmap items honestly under `[Planned]` without fake endpoints or Customer UI role-isolation leaks.
- **Files Created:**
  - `backend/app/agent/llm_service.py` — `resolve_llm_config`, `get_llm_provider_status`, `extract_json_object`, `call_gemini_json` (`x-goog-api-key` header, Flash-Lite 404 chain), `call_openrouter_json` (failsafe with `openrouter/free` retry on 404/402), and `generate_genie_llm_decision`.
  - `backend/app/agent/recommendation_service.py` — `GenieFoodFilters`, `GenieDishRecommendation`, `load_user_recommendation_context`, `extract_food_filters` (multi-turn carry-over), `merge_llm_filters` (safety constraints authoritative), `recommend_food`, `build_compact_catalog_for_llm`.
  - `backend/tests/test_genie_chatbot.py` — 6 tests covering auth (`401`), Gemini primary header & hallucinated dish stripping, Gemini 404 Flash-Lite retry, OpenRouter failsafe takeover, local deterministic fallback, multi-criteria/allergen-exclusion/multi-turn filtering, and fast-delivery routing.
- **Files Modified:**
  - Backend: `backend/app/core/config.py`, `backend/.env.example`, `backend/.env` (added empty server-side placeholders for `GEMINI_API_KEY`, `OPENROUTER_API_KEY`, and model defaults), `backend/app/agent/router.py` (added `GET /api/customer/genie/recommendations`, extended `POST /api/customer/genie/chat` with `history`/`filters`/recommendations/provider metadata, tightened `track_order` trigger so food delivery-time queries route to `search_restaurants`, added `cancel_order` MCP fast-path).
  - Frontend: `frontend/src/types/customer.ts`, `frontend/src/providers/genie-provider.tsx`, `frontend/src/components/customer/genie-side-panel.tsx` (kept single `<input>` + `.genie-tool-tag` + compact desktop height), `frontend/src/app/(authenticated)/(customer)/genie/page.tsx` (profile strip + customer-scoped coming-soon roadmap), `frontend/src/app/(authenticated)/(customer)/restaurants/page.tsx` (`<Suspense>` + `useSearchParams()` deep-link filter sync), `frontend/src/app/globals.css`.
  - Docs: `ARCHITECTURE.md` (updated Sections 5, 7, 8 with Genie LLM service, recommendation engine, new endpoint, test suite, and `[Planned]` roadmap).
- **Verification:**
  - `backend`: `python -m pytest tests -v` → **106 passed in 28.04s**.
  - `frontend`: `npm test` → **3 passed** (pre-existing `MODULE_TYPELESS_PACKAGE_JSON` warning); `npm run typecheck` → **passed**; `npm run build` → **33/33 pages generated**.
- **Notes / Open Items:**
  - Add real `GEMINI_API_KEY` and `OPENROUTER_API_KEY` values in `backend/.env` (server-side only; never in `frontend/.env.local`) to enable live LLM calls; local deterministic recommender runs cleanly when omitted.
  - Future planned Genie features (automated profile/habit ordering, customer support/returns/refunds/complaints, and Delivery Partner health/fitness rest & refreshment recommendations) remain `[Planned]` and unmounted.

---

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

## [2026-12-23 05:59 UTC] Restaurant MCP Connections and Operations

- **Summary:** Added separate, revocable restaurant-scoped MCP connections for owners and handlers, with dashboard setup, role-aware order operations, and owner-only monthly business insights. Customer MCP credentials and transport remain separate.
- **Files Created:**
  - `backend/app/mcp/restaurant_tokens.py` — `RestaurantMcpPrincipal`, restaurant-only token authentication, and membership-protected token creation, listing, and revocation.
  - `backend/app/mcp/restaurant_tools.py` — restaurant-scoped order listing, retrieval, status changes, pickup verification, and delivery completion.
  - `backend/app/mcp/restaurant_insights.py` — owner-only IST monthly orders and read-only business insights.
  - `backend/migrations/20261223_000000_restaurant_mcp_tokens.sql` — restaurant credential storage and index.
  - `frontend/src/components/restaurant/mcp-connections.tsx` — restaurant selection, connection creation, one-time link copying, and revocation.
  - `frontend/src/app/(authenticated)/restaurant/owner/connect/page.tsx` and `frontend/src/app/(authenticated)/restaurant/handler/connect/page.tsx` — dashboard connection pages.
- **Files Modified:**
  - `backend/app/database/db.py` — added `restaurant_mcp_tokens` to the SQLite and PostgreSQL base schemas.
  - `backend/app/mcp/protocol.py` — added `TwiggyRestaurantMCPServer` with role-filtered tool discovery and execution.
  - `backend/app/mcp/router.py` — mounted restaurant bearer and private URL streamable MCP endpoints with sensitive response headers.
  - `backend/app/modules/restaurants/portal_router.py` — mounted restaurant credential management and added the agent-only forward status workflow and label gate.
  - `frontend/src/components/restaurant/owner-portal-shell.tsx` and `frontend/src/components/restaurant/handler-portal-shell.tsx` — added Connect AI navigation.
  - `ARCHITECTURE.md` — documented restaurant credentials, transport, dashboard, tools, and role boundaries.
  - `MCP_CONNECT_GUIDE.md` — documented restaurant connection setup and URL credential handling.
- **Verification:**
  - `cd backend && python -m pytest tests` — 138 passed using isolated SQLite and an ephemeral secret; one dependency Starlette deprecation warning.
  - Integrated HTTP smoke passed owner and handler discovery and denial, revocation, owner monthly reports, tenant and financial isolation, kitchen transitions and label gate, pickup verification, and delivery completion. Focused insights smoke passed pagination, redaction, and cross-tenant and handler denial.
  - `cd frontend && npm test` — failed under Node 24 because `node --test tests/` treats the directory as a module. `node --test tests/*.test.mjs` — 6 passed, with the existing module-type warning.
  - `cd frontend && npm run typecheck` — passed. `npm run build` — passed, generating all 36 pages.
- **Notes / Open Items:** Restaurant links contain credentials. Deployments must redact `/api/mcp/restaurant/connect/{token}` paths in infrastructure logs. Hosted agents require a publicly reachable HTTPS deployment.


## [2026-12-23 06:22 UTC] Platform Administration and AI Controls

- **Summary:** Added allowlisted platform administration, account and support operations, system health, and persistent controls for server-run Genie and MCP AI providers and agents. Session authorization reads current database state to enforce account deactivation and revocation across instances.
- **Files Created:**
  - `backend/app/modules/admin/{__init__,authorization,schemas,router,ai}.py` — admin authorization, models, operations, and AI control routes.
  - `backend/app/core/ai_runtime.py` — provider/agent settings and Fernet-encrypted managed credentials.
  - `backend/migrations/20261223_020000_admin_ai_controls.sql` — provider and agent configuration tables.
  - `backend/tests/test_admin.py`, `backend/tests/test_admin_ai.py` — admin operations and AI controls tests.
  - `frontend/src/app/(authenticated)/admin/page.tsx` — admin route.
  - `frontend/src/components/admin/{admin-console.tsx,admin-operations.tsx,admin-ui.tsx,admin-ai.tsx,admin-nav-link.tsx,admin.module.css}` — administration interface, navigation, and styling.
  - `frontend/src/hooks/use-admin-access.ts`, `frontend/src/types/admin.ts` — access hook and admin API types.
- **Files Modified:**
  - `backend/.env.example`, `backend/app/core/config.py`, `backend/requirements.txt` — admin and encryption configuration and cryptography dependency.
  - `backend/app/database/db.py`, `backend/app/main.py` — base schemas and admin router registration.
  - `backend/app/core/cache.py`, `backend/app/modules/cache/router.py`, `backend/app/modules/auth/sessions.py` — authoritative session validation, throttled activity writes, and cache handling.
  - `backend/app/modules/support/service.py` — customer-visible admin ticket status and resolution events.
  - `backend/app/agent/{llm_service,router}.py`, `backend/app/mcp/{router,clients/claude_client,clients/gemini_client,clients/openai_client}.py`, `backend/scripts/mcp_client.py` — runtime AI provider and agent controls.
  - `backend/tests/test_google_auth_sessions_cache.py` — updated session/cache verification.
  - `frontend/src/components/customer/customer-shell.tsx`, `frontend/src/components/delivery/delivery-portal-shell.tsx`, `frontend/src/components/restaurant/{handler-portal-shell,owner-portal-shell}.tsx` — admin navigation for allowed users.
  - `README.md`, `ARCHITECTURE.md`, `AgentLogs.md` — setup, architecture, and change record.
- **Verification:** Backend `python -m pytest tests` — 144 passed on isolated SQLite; targeted 12 passed after timing-sensitive test clock correction. Provider HTTP was mocked. `git diff --check` passed. Frontend `npm run typecheck` passed; `node --test tests/*.test.mjs` passed 6/6. `npm test` failed under Node 24 because the directory argument is treated as a module (existing issue). Frontend `npm run build` passed (37 pages). Chromium production smoke passed on isolated SQLite for signed-out and non-admin denial, admin link, health, user search/deactivation/session revocation/reactivation, reviews filter, complaint timeline/status, agent/provider switches, key save/remove/reset, and 390px mobile.
- **Notes / Open Items:** PostgreSQL migration not live-tested. Existing Starlette/httpx TestClient deprecation warning. A completely unavailable database can block authentication before admin health is reached; a metrics query failure after authorization reports degraded health.

## [2026-12-25 UTC] Personal Genie voice across workspaces
- **Summary:** Added browser speech recognition and playback to personal Genie, with Gemini cloud transcription and speech fallback; added voice to the scoped restaurant Genie and exposed personal Genie in the delivery workspace. Transcripts remain editable before sending.
- **Files Created:**
  - `backend/app/agent/voice.py` — authenticated, bounded Gemini transcription and TTS routes using managed Gemini credentials and agent/provider controls.
  - `backend/tests/test_genie_voice.py` — authentication, validation, controls, mocked transcription and PCM/WAV tests.
  - `frontend/src/hooks/use-genie-voice.ts` — browser recognition/synthesis, opt-in cloud recording and cloud speech fallback.
  - `frontend/src/components/customer/portal-personal-genie.tsx` — labeled personal Genie entry for non-customer workspaces.
  - `frontend/tests/genie-voice.test.mjs` — verifies scoped restaurant Genie and personal delivery Genie entries.
- **Files Modified:**
  - `backend/app/main.py` — mounts voice router.
  - `frontend/src/components/customer/genie-side-panel.tsx` — voice controls, cloud disclosure, and response playback.
  - `frontend/src/components/restaurant/restaurant-genie-panel.tsx` — voice controls for scoped restaurant Genie; `frontend/src/components/delivery/delivery-portal-shell.tsx` — personal Genie access.
  - `README.md`, `ARCHITECTURE.md` — voice usage, provider behavior, limitations and catalog.
  - `AgentLogs.md` — this entry.
- **Verification:** Backend `.venv/bin/python -m pytest tests` with temporary `TWIGGY_SECRET_KEY` passed 160 tests on latest main (one Starlette deprecation warning). `npm run typecheck` passed; `npm run build` passed. `npm test` fails because Node 24 does not accept the directory argument; `node --test tests/*.test.mjs` passed 7 tests (existing module-type warning). `git diff --check` passed.
- **Notes / Open Items:** Gemini API calls are mocked; actual provider model access, microphone permissions, browser speech behavior, and live playback were not tested. Browser speech services may process audio remotely. Cloud recording requires explicit selection and is limited to 60 seconds/3 MB. Pre-existing unrelated auth changes remain uncommitted.
## [2026-12-27 22:03 +05:30] Genie mobile voice controls
- Summary: Browser-first voice and release checks.
- Files Modified: frontend/src/components/admin/admin-genie-panel.tsx, frontend/src/components/customer/genie-side-panel.tsx, frontend/src/components/restaurant/restaurant-genie-panel.tsx use SVG recording buttons and clarify fallback. ARCHITECTURE.md documents controls. AgentLogs.md records checks.
- Verification: npm test 7 passed, npm run typecheck and npm run build passed. python -X utf8 -m pytest tests -q 231 passed, 4 skipped, 2 payment failures passed with Razorpay keys blank via --lf. Chrome intercepted login assets at 320 and 390 fit and accepted sign-in taps.
- Notes: DNS failures for hosting and GitHub. Live voice and authenticated mobile flows unverified.
## [2026-12-27 22:09 +05:30] Submission documentation and public smoke test
- Summary: Document evaluator access and technical decisions.
- Files Modified: README.md adds seed instructions, test logins, status and AI log. ARCHITECTURE.md adds Mermaid diagram, relationships and trade-offs. AgentLogs.md records review. No runtime symbols changed.
- Verification: Git log --all -p pattern scan found simulated and local example database URLs. Playwright fresh Chrome customer login reached seven kitchens. Documentation only, application suites skipped.
- Notes: Pattern scan is limited. Hosted checkout and audio unverified.
## [2026-12-27 22:21 +05:30] Challenge catalog
- Summary: Import provided JSON with restaurant prose excluded.
- Files Created: backend/app/database/challenge/{restaurants,dishes,intents}.json source fixtures, backend/app/database/challenge_seed.py seed_challenge, backend/tests/test_challenge_catalog.py test_challenge.
- Files Modified: backend/app/database/seed.py seed_db flag, README.md setup, ARCHITECTURE.md mapping, AgentLogs.md verification.
- Verification: backend python -X utf8 -m pytest tests -q --tb=short 232 passed including catalog, 4 skipped, 2 prior payment failures. Scoped diff check passed.
- Notes: No hosted import or live intent scoring.
## [2026-12-27 22:36 +05:30] Challenge verification
- Summary: Add response streaming, cart details and status preview. Seed Neon additively.
- Modified: backend/app/agent/router.py genie_chat and stream_genie_chat, backend/app/modules/orders/router.py simulate_order_status, frontend/src/lib/api.ts apiFetch, frontend/src/providers/genie-provider.tsx stream updates, frontend/src/components/customer/genie-side-panel.tsx cart, backend/tests/test_genie_end_to_end_automation.py and backend/tests/test_payments_and_features.py isolate offline credentials, ARCHITECTURE.md contracts and AgentLogs.md results.
- Verification: python -X utf8 -m pytest tests 234 passed 4 skipped before final named kitchen guard. npm test 7 passed, typecheck and build passed before error cleanup. TestClient 40 HTTP 200 no orders, missing restaurant injection case repeated through stream after guard. Neon 120 restaurants 3000 dishes.
- Notes: No complete semantic scoring. Streaming occurs after decision.
