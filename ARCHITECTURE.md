# Twiggy Architecture & Codebase Reference (`ARCHITECTURE.md`)

> **Legend:** **[Implemented]** = present and tested in code; **[Planned]** = documented only, not implemented.
>
> **For agents:** Read this file and [`AgentLogs.md`](AgentLogs.md) before scanning the repository, and keep both updated per [`Agents.md`](AGENTS.md).

---

## Hosting

The deployed demo uses Vercel for the Next.js frontend, Render for the FastAPI service, and Neon PostgreSQL in Singapore.

- Frontend: https://twiggy-virid.vercel.app. Vercel builds from the tracked `frontend/` files. Set `BACKEND_ORIGIN` to the Render HTTPS origin and `NEXT_PUBLIC_BACKEND_WS_URL` to its WSS origin before building. The Next.js rewrite proxies HTTP requests to the API. Source uploads require a new deployment after changes.
- API: https://twiggy-api-0ho2.onrender.com. Render builds `backend/` with `pip install -r requirements.txt`, runs `python scripts/db.py migrate`, and starts Uvicorn on `PORT`. The health check is `/health`. Set `TWIGGY_CORS_ORIGINS` to the allowed frontend origins.
- Database: Neon project `twiggy`, database `twiggy`. Render stores `DATABASE_URL` and `TWIGGY_SECRET_KEY` as environment variables. The startup command replaces the seed module's password hasher with one using the deployment-only `TWIGGY_DEMO_PASSWORD` before the application lifespan calls `seed_db()`. This applies to newly created demo accounts. Existing account passwords are unchanged. Keep these values private in Render.
- The demo seed includes restaurant and delivery accounts with privileged access. Restrict access to the demo password. Render's free service may spin down between requests.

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
| `require_restaurant_membership(...)` | DB-backed lookup in `restaurant_memberships`: `403` for non-`RESTAURANT` accounts, missing/inactive membership, or disallowed role; attaches `request.state.restaurant_membership_role` |
| `require_restaurant_owner(...)` | Delegates to `require_restaurant_membership` restricted to `OWNER` (`HANDLER` -> `403`) |
| `require_delivery_assignment(...)` | DB-backed lookup verifying `orders.assigned_partner_id` belongs to the signed-in `DELIVERY_PARTNER` in `delivery_partner_directory`; `403` otherwise |
| `require_resource_ownership(...)` | Enforces `owner_id == user.id` when a resolver is injected; **`501` fail-closed** without one |

## 4. Database Schema

### PostgreSQL Runtime Schema (`backend/app/database/db.py` & `seed.py`) **[Implemented]**
Primary runtime database is **PostgreSQL** (`psycopg` 3 + `dict_row`) configured strictly via `DATABASE_URL` in `backend/.env` (template: `backend/.env.example`, loaded by `python-dotenv` in `backend/app/core/config.py`). When `TWIGGY_DB_PATH` is explicitly set (e.g., isolated pytest `tmp_path` fixtures), `db.py` uses a short-lived SQLite connection (`WAL`, `foreign_keys=ON`) so automated tests never touch the live Postgres DB.
- `users`: `id PK`, `email UNIQUE`, `full_name`, `phone`, `password_hash`, `account_type CHECK('CUSTOMER','RESTAURANT','DELIVERY_PARTNER')`, `is_active`, `created_at`, `updated_at`
- `customer_profiles`: `user_id PK FK`, `diet_preference`, `allergens_json`, `allergen_ingredients_json`, `spice_level`, `default_budget`, `favourite_restaurant_ids_json`, `updated_at`
- `customer_addresses`: `id PK`, `user_id FK`, `label`, `line1`, `landmark`, `area`, `city`, `pincode`, `lat`, `lng`, `is_default`, `created_at`
- `restaurants`: `id PK`, `name`, `slug UNIQUE`, `cuisine_tags_json`, `rating`, `rating_count`, `delivery_time_mins`, `cost_for_two`, `distance_base_km`, `lat`, `lng`, `locality`, `offer_text`, `is_pure_veg`, `fssai_license`, `hero_theme`, `image_url`, `is_open`, `credited_balance`, `commission_rate_pct`, `prep_sla_mins`
- `menu_items`: `id PK`, `restaurant_id FK`, `category`, `name`, `description`, `price`, `is_veg`, `is_bestseller`, `spice_level`, `calories`, `protein_g`, `carbs_g`, `fat_g`, `fiber_g`, `serving_weight_g`, `rating`, `rating_count`, `ingredients_json` (complete ingredient objects `{ name, quantity, note, is_allergen }`), `allergens_json`, `dietary_tags_json`, `nutrition_source`, `image_url`, `is_available`, `food_cost_pct`, `stock_quantity`, `reserved_quantity`, `opening_stock_quantity`, `picked_up_count`, `manual_out_of_stock`, `last_stocked_at`
- `carts` & `cart_items`: personal cart state (`restaurant_id`, `coupon_code`, `tip_amount`, `opt_out_cutlery`, `cooking_instructions`) and per-dish quantities + `allergen_note` (for group ordering)
- `delivery_partner_directory`: `id PK`, `user_id UNIQUE FK`, `display_name`, `vehicle_label`, `rating`, `rating_count`, `availability_status CHECK('AVAILABLE','BUSY','NOT_AVAILABLE')`, `current_lat`, `current_lng`, `location_updated_at`, `is_active` (customer endpoints never expose IDs/directory lists)
- `delivery_location_logs`: `id PK`, `partner_id FK`, `lat`, `lng`, `heading`, `recorded_at`
- `orders`: `id PK`, `user_id FK`, `restaurant_id FK`, `address_snapshot_json`, `items_snapshot_json`, itemized bill columns, `coupon_code`, `payment_method`, `cooking_instructions`, `opt_out_cutlery`, `status CHECK('CONFIRMED','PREPARING','PACKED','ORDER_READY','PICKED_UP','ON_THE_WAY','DELIVERED','CANCELLED')`, `assigned_partner_id FK NULL`, `handled_by_user_id FK NULL`, `packed_at`, `ready_at`, `picked_up_at`, `delivered_at`, `settlement_status`, `stock_state`, `dispatch_status`, `waitlist_reason`, `assigned_at`, `partner_payout_amount`, `estimated_delivery_mins`, `placed_at`, `updated_at`
- `restaurant_memberships`: `id PK`, `user_id FK`, `restaurant_id FK`, `membership_role CHECK('OWNER','HANDLER')`, `station_label`, `is_active`, `created_by_user_id FK`, `created_at`, `updated_at`, `UNIQUE(user_id, restaurant_id)`
- `pickup_qr_keys`: `qr_key PK CHECK(length=6)`, `order_id UNIQUE FK`, `restaurant_id FK`, `qr_payload` (strictly the 6-char code), `qr_svg`, `label_pasted`, `generated_by_user_id FK`, `generated_at` (**deactivated/deleted on delivery or cancellation; system randomly generates new codes avoiding only currently active keys**)
- `qr_key_recycle_pool`: legacy table retained in schema for migration compatibility (unused — manual key reuse removed)
- `delivery_partner_notifications`: `id PK`, `order_id FK`, `restaurant_id FK`, `assigned_partner_id FK`, `status CHECK('NOTIFIED','PICKED_UP','CANCELLED')`, `pickup_locality`, `drop_area`, `notified_at`, `picked_up_at`
- `restaurant_business_days`: `id PK`, `restaurant_id FK`, `business_date`, `early_claims_used CHECK(0..2)`, `auto_credited_at`, `closed_at`, `opening_stock_recorded_at`, `opening_stock_by_user_id FK`, `UNIQUE(restaurant_id, business_date)`
- `restaurant_settlement_batches`: `id PK`, `restaurant_id FK`, `business_date`, `trigger_type CHECK('EARLY_CLAIM','KITCHEN_CLOSED','END_OF_DAY')`, `claim_number`, `order_count`, `gross_total`, `commission_total`, `net_credited_amount`, `initiated_by_user_id FK`, `created_at`
- `restaurant_payment_cache`: `id PK`, `restaurant_id FK`, `business_date`, `order_id UNIQUE FK`, `gross_amount`, `commission_amount`, `food_cost_amount`, `net_amount`, `profit_amount`, `status CHECK('CACHED','CREDITED')`, `settlement_batch_id FK`, `cached_at`, `credited_at`
- `restaurant_reviews`: `id PK`, `restaurant_id FK`, `order_id`, `user_id FK NULL`, `menu_item_id FK NULL`, `customer_name`, `rating CHECK(1..5)`, `dish_highlight`, `comment`, `raw_comment`, `created_at`
- `genie_pending_actions`: `id PK`, `user_id FK`, `action_type`, `tool_name`, `title`, `summary`, `payload_json`, `preview_json`, `status CHECK('PENDING','APPROVED','REJECTED','EXPIRED','SUPERSEDED')`, `result_json`, `created_at`, `expires_at`, `resolved_at` (**human-in-the-loop permission gate for every mutating Genie action**)
- `order_support_tickets`: `id PK`, `order_id FK NULL`, `user_id FK`, `restaurant_id FK NULL`, `subject`, `issue_category CHECK(...)`, `requested_resolution CHECK('REFUND','REPLACEMENT','QUALITY_AUDIT')`, `description`, `raw_message`, `status CHECK('OPEN','IN_REVIEW','RESOLVED')`, `resolution_note`, `created_at`, `updated_at`, `resolved_at` (+ indexes on `user_id`, `order_id`)
- `support_ticket_events`: `id PK`, `ticket_id FK`, `actor_type CHECK('CUSTOMER','RESTAURANT','SYSTEM')`, `actor_label`, `event_type CHECK('CREATED','STATUS_CHANGED','MESSAGE','RESOLVED')`, `message`, `created_at` + index `idx_support_ticket_events_ticket_id` (**chronological customer/restaurant/system timeline for direct complaints and service requests**)
- `genie_user_memory`: `user_id PK FK`, `exclude_allergens_json`, `dietary_tags_json`, `veg_only`, `pure_veg_kitchen_only`, `spice_level`, `recent_turns_json` (up to 20 turns), `last_recommended_dish_ids_json`, `updated_at` (**persistent multi-turn Genie dietary/intolerance context memory**)
- `mcp_access_tokens`: `id PK`, `user_id FK`, `name`, `client_target CHECK('ANY','CLAUDE','GEMINI','OPENAI')`, `token_prefix`, `token_hash UNIQUE` (SHA-256 only; raw `twg_mcp_*` shown once at creation), `created_at`, `expires_at`, `last_used_at`, `revoked_at` + index `idx_mcp_access_tokens_user_id` (**personal revocable MCP tokens strictly scoped to MCP endpoints — never accepted by `get_current_user` / portal routes**)

Seed data (`seed_db()`, idempotent): 7 Bengaluru restaurants, 42+ dishes (each with 7–10 ingredients, macros, and allergen flags), 4 internal delivery partners, 1 demo `CUSTOMER` (`arjun@twiggy.local` / `TwiggyPass123!`), **7 restaurant `OWNER` accounts** (one per restaurant: `owner.{dakshin,deccan,hearth,botanical,copper,malabar,saffron}@twiggy.local` / `TwiggyPass123!`), 2 `HANDLER`s for `rest-vidyarthi-tiffin` (`handler.kiran@twiggy.local`, `handler.divya@twiggy.local`), separate seed customer `kavya.seed@twiggy.local` with 12 historical `CREDITED` orders, 2 today `CACHED` delivered orders, 2 live kitchen tickets (including allergen warning/note), and 8 verified customer reviews.

### Planned Production Postgres Schema (`backend/app/database/schema_spec.py`) **[Planned]**
Tracks future `restaurant_memberships`, `delivery_partner_profiles`, `delivery_assignments`, and `workspace_preferences` tables with composite-FK mutual exclusion.

## 5. Mounted API & WebSocket Endpoints

### Implemented (`backend/app/main.py` under `/api`, plus `GET /health`)
| Method / Protocol | Path | Auth / Permission | Purpose |
|---|---|---|---|
| `GET` | `/health` | Public | Health check (`phase: "delivery-partner-portal"`) |
| `POST` | `/api/auth/register` | Public | Creates `CUSTOMER` account only (`PublicRegisterRequest`, `extra="forbid"`) |
| `POST` | `/api/auth/login` | Public | Verifies credentials, returns bearer token + user |
| `GET` | `/api/auth/me` | `get_current_user` | Returns server-derived identity & allowed workspaces |
| `GET` | `/api/customer/restaurants` | `customer:browse_restaurants` | Haversine distance calculation, sort (`relevance`, `distance`, `rating`, `price_low`, `price_high`, `delivery_time`), filters (`veg_only`, `cuisine`, `min_rating`, `max_cost_for_two`, `max_delivery_time`, `search`) |
| `GET` | `/api/customer/restaurants/{restaurant_id}` | `customer:view_menu` | Restaurant metadata + categorized menu items with full `ingredients` & `allergens` + recent customer `reviews` |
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
| `GET` / `POST` | `/api/customer/support/tickets` | `customer:view_order_history` | List/filter own support tickets (`order_id`, `status=ACTIVE\|OPEN\|IN_REVIEW\|RESOLVED`) or create an order-linked or general complaint/service request with chronological event timeline |
| `GET` | `/api/customer/support/tickets/{ticket_id}` | `customer:view_order_history` + ownership | Fetch single own ticket, 3-step timeline, resolution note, and activity log (`403` for non-owners) |
| `POST` | `/api/customer/support/tickets/{ticket_id}/messages` | `customer:view_order_history` + ownership | Append a follow-up customer message (`409` if already `RESOLVED`) |
| `POST` | `/api/customer/support/tickets/{ticket_id}/resolve` | `customer:view_order_history` + ownership | Mark own support ticket `RESOLVED` with optional note |
| `GET` | `/api/restaurant/{restaurant_id}/owner/support-tickets` | `require_restaurant_owner` | List restaurant-scoped customer complaints (`HANDLER` -> `403`, zero customer email/phone) |
| `PATCH` | `/api/restaurant/{restaurant_id}/owner/support-tickets/{ticket_id}` | `require_restaurant_owner` | Move ticket to `IN_REVIEW` or `RESOLVED` with `resolution_note` recorded in `support_ticket_events` |
| `POST` | `/api/customer/genie/chat` | `customer:use_genie` + `can_invoke_mcp_tool` + scope/tool-context guardrails | Personal customer Genie MCP router with pre-LLM deterministic scope, prompt-injection, smalltalk, no-access & cross-user data guardrails (`CROSS_USER_REFUSAL` for unowned `TWG-*` & `TKT-*` IDs, non-repeating `NO_ACCESS_REPLIES` / `OUT_OF_SCOPE_REPLIES`, zero LLM tokens & empty follow-up chips on refusals), per-tool context guards (`TOOL_CONTEXT_GUARDS`), read-only discovery/explanations/support-ticket tracking (`search_restaurants`, `get_menu`, `view_cart`, `preview_order`, `track_order`, `report_order_issue` status lookup) and **permission-gated mutating actions** (`place_smart_order`, `place_cart_order`, `add_to_cart`, `manage_cart_options`, `clear_cart`, `reorder_past_order`, `cancel_order`, `submit_review`, `report_order_issue`, `update_profile_preferences`) backed by `genie_pending_actions`, conversational confirmation/rejection, persistent `genie_user_memory`, **Gemini Flash-Lite** primary (with `out_of_scope` tool), **OpenRouter** failsafe, and deterministic fallback |
| `GET` | `/api/customer/genie/recommendations` | `customer:use_genie` + `get_menu` | Personalized initial dish recommendations (honoring `genie_user_memory`), customer taste-profile summary, `remembered_preferences`, `saved_history`, active `pending_action`, quick filter chips, and non-sensitive LLM provider status |
| `GET` | `/api/customer/genie/actions/pending` | `customer:use_genie` | Returns the authenticated customer's active non-expired `PENDING` Genie action, if any |
| `POST` | `/api/customer/genie/actions/{action_id}/confirm` | `customer:use_genie` + ownership + `can_invoke_mcp_tool` | Approves or declines a pending Genie action (`403` for non-owners, `409` if already resolved/expired); accepts optional `edited_comment` / `edited_rating` overrides for `submit_review` |
| `DELETE` | `/api/customer/genie/memory` | `customer:use_genie` + `get_menu` | Clears the authenticated customer's persisted Genie context memory & saved chat turns and supersedes pending actions |
| `POST` / `GET` / `DELETE` | `/api/mcp` | `authenticate_mcp_request` (`twg_mcp_*` or JWT) | Streamable HTTP MCP JSON-RPC 2.0 endpoint (`2025-03-26` / `2024-11-05`) with `Mcp-Session-Id` owner scoping, exposing all 14 customer tools, 3 resources, and 2 prompts |
| `GET` / `POST` | `/api/mcp/sse`, `/api/mcp/messages` | `authenticate_mcp_request` + session owner check | Legacy HTTP+SSE MCP transport scoped to authenticated user ID |
| `GET` | `/api/mcp/openai/openapi.json` | Public schema | OpenAPI 3.1.0 schema exposing all 14 customer MCP tools for ChatGPT Custom GPT Actions (`BearerAuth`) |
| `POST` | `/api/mcp/openai/actions/{tool_name}` | `authenticate_mcp_request` + `can_invoke_mcp_tool` | ChatGPT Custom GPT Actions execution bridge backed by `execute_mcp_tool` (preserves `confirm=true` gates) |
| `POST` / `GET` / `DELETE` | `/api/mcp/connect/{mcp_token}` | `authenticate_mcp_url_token` (`twg_mcp_*` only) | Zero-header personal Streamable HTTP MCP link (`Cache-Control: no-store`, `Referrer-Policy: no-referrer`); portal JWTs rejected (`401`) |
| `GET` / `POST` | `/api/mcp/connect/{mcp_token}/sse`, `/api/mcp/connect/{mcp_token}/messages` | `authenticate_mcp_url_token` + session owner check | Zero-header personal legacy HTTP+SSE MCP link |
| `GET` / `POST` | `/api/mcp/connect/{mcp_token}/openai/openapi.json`, `/api/mcp/connect/{mcp_token}/openai/actions/{tool_name}` | `authenticate_mcp_url_token` + `can_invoke_mcp_tool` | Zero-header personal OpenAPI 3.1.0 schema & Custom GPT Actions execution bridge (omits `securitySchemes` so ChatGPT **Import from URL** works with Authentication = None) |
| `GET` / `POST` / `DELETE` | `/api/customer/mcp/tokens[/{token_id}]` | `customer:use_genie` + ownership | Create (one-time plaintext `twg_mcp_*`), list metadata, and revoke personal MCP tokens (`403` cross-user) |
| `GET` | `/api/customer/mcp/clients/configs` | `customer:use_genie` | Provider readiness (non-sensitive), `quick_connect` zero-header personal URL templates / portable configs / 1-line CLI commands, and ready-to-copy Bearer configs for Claude, Gemini, and OpenAI |
| `POST` | `/api/customer/mcp/clients/{provider}/chat` | `customer:use_genie` | Runs `claude`, `gemini`, or `openai` MCP client over `InProcessMCPTransport` (`503` if provider API key is unset in `backend/.env`) |

| `GET` | `/api/restaurant/memberships` | `require_account_type(RESTAURANT)` | Lists active restaurant memberships for the signed-in restaurant user |
| `GET` | `/api/restaurant/{restaurant_id}/handler/overview` | `require_restaurant_membership` | Non-financial kitchen station overview & queue counts |
| `GET` | `/api/restaurant/{restaurant_id}/handler/orders` | `require_restaurant_membership` | Non-financial incoming/active/delivered order queue (zero price/margin keys) |
| `GET` | `/api/restaurant/{restaurant_id}/handler/menu` | `require_restaurant_membership` | Non-financial menu stock & AI dietary info list (no price/food cost) |
| `GET` | `/api/restaurant/{restaurant_id}/menu/stock-summary` | `require_restaurant_membership` | Non-financial daily morning stock status & inventory KPIs |
| `POST` | `/api/restaurant/{restaurant_id}/menu/opening-stock` | `require_restaurant_membership` | Record morning opening stock counts for all dishes (owner may also pass `open_kitchen: true`) |
| `POST` | `/api/restaurant/{restaurant_id}/menu/{menu_item_id}/stock` | `require_restaurant_membership` | Add (`ADD`) or set (`SET`) stock servings anytime |
| `PATCH` | `/api/restaurant/{restaurant_id}/menu/{menu_item_id}/availability` | `require_restaurant_membership` | Manual Out-of-Stock / Resume In-Stock toggle (`restock_quantity` supported; `409` if stock is `0`) |
| `POST` | `/api/restaurant/{restaurant_id}/orders/{order_id}/status` | `require_restaurant_membership` | Transition order (`PREPARING`, `PACKED` [generates QR], `ORDER_READY` [marks pasted + notifies delivery partners]) |
| `POST` | `/api/restaurant/{restaurant_id}/orders/{order_id}/qr-label` | `require_restaurant_membership` | Return or generate a random unique 6-char alphanumeric QR code & SVG (encodes ONLY the 6-char code; manual reuse flags rejected with `422`) |
| `GET` | `/api/restaurant/{restaurant_id}/orders/{order_id}/label.svg` | `require_restaurant_membership` | Returns backend-generated `image/svg+xml` QR code (`404` once delivered/deactivated) |
| `POST` | `/api/restaurant/{restaurant_id}/orders/{order_id}/verify-pickup-qr` | `require_restaurant_membership` | Verifies scanned 6-char code (`400` mismatch/invalid, `200` -> `PICKED_UP`) |
| `POST` | `/api/restaurant/{restaurant_id}/qr/lookup` | `require_restaurant_membership` | Matches scanned 6-char code against active DB keys to fetch non-financial order details (`404` if inactive/unknown) |
| `POST` | `/api/restaurant/{restaurant_id}/qr/pickup` | `require_restaurant_membership` | Matches scanned 6-char code in DB and confirms handover (`PICKED_UP`) |
| `POST` | `/api/restaurant/{restaurant_id}/orders/{order_id}/complete-delivery-handoff` | `require_restaurant_membership` | Marks order `DELIVERED`, **deletes active QR key**, adds net payout to cached ledger |
| `GET` | `/api/restaurant/{restaurant_id}/owner/dashboard?range_key=today|7d|30d` | `require_restaurant_owner` | Owner-only KPIs, trend series, handler breakdown, top dishes, and reviews (`HANDLER` -> `403`) |
| `GET` | `/api/restaurant/{restaurant_id}/owner/orders` | `require_restaurant_owner` | Full order audit with handler filter, turnover, commission, profit, margin %, and settlement status |
| `GET` / `POST` / `PATCH` | `/api/restaurant/{restaurant_id}/owner/handlers[/{handler_user_id}]` | `require_restaurant_owner` | List, create multiple `HANDLER` accounts, or toggle `is_active` / `station_label` |
| `GET` | `/api/restaurant/{restaurant_id}/owner/settlements` | `require_restaurant_owner` | Credited balance, cached payments list, early claim meter (`0..2`), and batch history (sweeps due EOD) |
| `POST` | `/api/restaurant/{restaurant_id}/owner/settlements/claim` | `require_restaurant_owner` | Early credit claim before kitchen closes (`409` on 3rd attempt in same business day) |
| `POST` | `/api/restaurant/{restaurant_id}/owner/settlements/run-eod` | `require_restaurant_owner` | Explicit End-of-Day auto-settlement for current IST business day |
| `PATCH` | `/api/restaurant/{restaurant_id}/owner/kitchen-status` | `require_restaurant_owner` | Open/close kitchen; closing auto-settles all `CACHED` payments into `KITCHEN_CLOSED` batch |
| `GET` / `POST` / `PATCH` | `/api/restaurant/{restaurant_id}/owner/menu[/{menu_item_id}]` | `require_restaurant_owner` | Full menu, pricing, food cost %, margin estimates, ingredients, AI dietary tags, and live stock lifecycle |
| `POST` | `/api/restaurant/{restaurant_id}/owner/menu/analyze-nutrition` | `require_restaurant_owner` | AI nutrition & dietary agent analyzing measured ingredient quantities via online DBs + IFCT/USDA culinary reference |

| `GET` | `/api/delivery/dashboard` | `delivery:view_dashboard` | Partner profile, status, deliveries done, amount received, separate customer tips count/amount, active & batchable counts |
| `PATCH` | `/api/delivery/status` | `delivery:manage_availability` | Toggle strictly `AVAILABLE` ↔ `NOT_AVAILABLE` (`BUSY` rejected `422`; locked `409` while carrying picked-up order) |
| `GET` | `/api/delivery/assignments` | `delivery:view_assignments` | Active assigned stops, 2–3 km SLA-safe multi-order batch add-ons, and waiting queue summary |
| `POST` | `/api/delivery/orders/{order_id}/claim-batch` | `delivery:accept_assignment` | Claims unassigned order into batch if within 3 km and SLA safe (`409` otherwise) |
| `POST` | `/api/delivery/orders/{order_id}/pickup` | `require_delivery_assignment` + `delivery:confirm_pickup` | Verifies 6-char QR code when active, transitions `PICKED_UP`, auto-switches partner to `BUSY`, unlocks customer live tracking |
| `POST` | `/api/delivery/orders/{order_id}/on-the-way` | `require_delivery_assignment` + `delivery:update_status` | Marks picked-up order `ON_THE_WAY` |
| `POST` | `/api/delivery/orders/{order_id}/deliver` | `require_delivery_assignment` + `delivery:complete_delivery` | Marks `DELIVERED`, deletes QR, records payout/tip, frees partner from `BUSY` -> `AVAILABLE` when batch completes |
| `GET` | `/api/delivery/history` | `delivery:view_history` | Completed deliveries history |
| `GET` | `/api/delivery/earnings` | `delivery:view_earnings` | Earnings, payout total, and separate customer tips count/ledger |
| `WS` | `/api/delivery/location/ws?token=...` | Bearer token + `DELIVERY_PARTNER` | Live GPS location tracking stream ONLY (logs to DB & pushes to customer WS for picked-up orders) |

### Planned / Unmounted (No Fake `200 OK` Placeholders)
- `GET /api/workspaces`, `GET /api/workspaces/active`, `PATCH /api/workspaces/active`
- Real payment gateway integration (currently simulated in checkout UI and labeled clearly)
- **[Planned] Advanced Genie Capabilities:** profile-based automated order creation & daily meal habit scheduling, customer query/support handling, returns/refunds processing, complaint management, and Delivery Partner portal health/fitness device data recommendations (rest & refreshments on route).

## 6. MCP Authorization

Policy implemented in `backend/app/mcp/authorization.py::can_invoke_mcp_tool`. Mandatory 8 customer tools (`MANDATORY_MCP_TOOLS`): `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`. Extended customer action tools (`EXTENDED_CUSTOMER_MCP_TOOLS`): `manage_cart_options`, `clear_cart`, `reorder_past_order`, `submit_review`, `report_order_issue`, `update_profile_preferences` (all mapped strictly to `Permission.CUSTOMER_*`). Every account type may invoke them strictly inside its own personal customer context. External MCP clients (`Claude`, `Gemini`, `OpenAI ChatGPT`) connect via Streamable HTTP (`/api/mcp`), legacy SSE (`/api/mcp/sse`), `scripts/mcp_stdio.py`, or ChatGPT Custom GPT Actions (`/api/mcp/openai/actions/{tool_name}`) using revocable SHA-256-hashed `twg_mcp_*` tokens isolated from portal auth; `place_order` and `cancel_order` enforce `confirm=true` safety gates, while mutating Genie chat actions require explicit approval via `genie_pending_actions`. In Genie, `backend/app/agent/guardrails.py` adds a deny-by-default pre-LLM scope gate, `NO_ACCESS` detection (personal-identity, internal-portal, and external live-data queries) with non-repeating concise refusal pools (`NO_ACCESS_REPLIES`, `OUT_OF_SCOPE_REPLIES`), per-tool message-context guards (`is_tool_call_in_context`), and uniform cross-user data refusal (`I'm sorry, I can't access other user's data.`) for third-party or unowned `TWG-*` order references.

## 7. Backend Codebase Catalog (`backend/`)

| File | Key Exports / Use |
|---|---|
| `app/main.py` | `create_app()`, `app`, lifespan DB init/seed, CORS middleware, mounts `/api/auth`, `/api/customer/*`, and `GET /health`. |
| `app/core/config.py` | Loads `backend/.env` via `python-dotenv` (`override=False`); exposes `Settings` (`environment`, `secret_key`, `access_token_ttl_seconds`, `database_url`, `database_path`, `google_maps_api_key`, `gemini_api_key`, `gemini_model`, `gemini_mcp_model`, `anthropic_api_key`, `anthropic_model`, `openai_api_key`, `openai_model`, `openrouter_api_key`, `openrouter_model`, `genie_llm_timeout_seconds`, `mcp_llm_timeout_seconds`, `cors_origins`, `is_postgres`) with no hardcoded secret defaults. |
| `app/core/permissions.py` | Enums (`AccountType`, `WorkspaceType`, `RestaurantMembershipRole`, `Permission`), permission sets, `WORKSPACE_ACCESS_MATRIX`, pure policy helpers. |
| `app/core/security.py` | `InvalidTokenError`, `AuthenticatedUser`, `hash_password`, `verify_password`, `_require_secret_key`, `create_access_token`, `extract_bearer_token`, `verify_access_token`. |
| `app/core/authorization.py` | `get_current_user` (`401`/`501`), `require_account_type`, `require_workspace_access`, `require_permission`, `require_restaurant_membership` (`501`), `require_restaurant_owner` (`501`), `require_delivery_assignment` (`501`), `require_resource_ownership`. |
| `app/database/db.py` | PostgreSQL (`psycopg` 3 + `_PgCompatConnection` SQL translator) primary runtime adapter via `DATABASE_URL`; isolated SQLite override via `TWIGGY_DB_PATH` for pytest; `POSTGRES_SCHEMA_SQL`, `SCHEMA_SQL`, `get_connection()`, `init_db()`. |
| `scripts/db.py` | Database CLI (`init`, `generate`, `migrate`, `seed`, `status`) tracked via `schema_migrations`, invoked by root `package.json` npm scripts (`db:init`, `db:generate`, `db:migrate`, `db:seed`, `db:status`, `db:setup`). |
| `scripts/fetch_seed_images.py` | Fetches real plated food photographs via Wikipedia `pageimages` API, crops/optimizes to `frontend/public/images/{restaurants,dishes}/*.jpg` (`800×480` / `440×330`), and regenerates Spiced Vermilion PWA PNG icons (`192`, `512`, `maskable`, `apple-touch-icon`). |
| `app/database/seed.py` | `seed_db()`, 7 restaurants, 42+ dishes with full ingredients, internal delivery partners, optional demo customer account. |
| `app/database/schema_spec.py` | `PROPOSED_SCHEMA` (planned Postgres schema spec). |
| `app/modules/auth/{schemas,router}.py` | `PublicRegisterRequest`, `LoginRequest`, `CurrentUserResponse`, `AuthTokenResponse`, `/api/auth/{register,login,me}`. |
| `app/modules/restaurants/router.py` | `IngredientSchema`, `MenuItemResponse` (with `matched_allergens`, `has_allergen_warning`), `RestaurantSummaryResponse`, `RestaurantDetailResponse`, `_haversine_km`, `/api/customer/restaurants[/{id}]`. |
| `app/modules/restaurants/qr.py` | Pure-Python ISO/IEC 18004 QR Code SVG generator (Byte mode, V1–V4 ECC-M) + `build_qr_payload` (code-only 6-char payload), `allocate_qr_for_order`, `release_order_qr_key` (deactivates active key for random system reuse), `lookup_order_by_qr_key`, `verify_pickup_qr_scan`. |
| `app/modules/restaurants/nutrition_agent.py` | `parse_quantity_to_grams`, `classify_ingredient_safety`, `fetch_online_nutrition_per_100g` (USDA FDC / OpenFoodFacts with timeout + cache), `analyze_dish_ingredients`, `derive_dietary_tags_for_existing_dish` — calculates macros, FSSAI veg/non-veg/eggetarian, dietary tags, and allergens from measured ingredient quantities. |
| `app/modules/restaurants/inventory_service.py` | `compute_effective_availability`, `compute_sellable_stock`, `reserve_stock_on_order_placed`, `finalize_stock_on_partner_pickup`, `release_stock_on_order_cancelled`, `record_morning_opening_stock`, `adjust_menu_item_stock`, `set_manual_dish_availability`. |
| `app/modules/restaurants/portal_service.py` | `get_ist_business_date`, `compute_order_financials`, `ensure_business_day`, `settle_cached_payments`, `sweep_due_eod_settlements`, `record_order_delivered` (`MAX_EARLY_CLAIMS_PER_DAY = 2`). |
| `app/modules/restaurants/portal_router.py` | Separated `/api/restaurant/*` Handler (strict non-financial Pydantic schemas) and Owner (`require_restaurant_owner`) portal endpoints. |
| `app/modules/customers/allergens.py` | `normalize_string_list()`, `_stem_token()`, `match_dish_allergens()` (with dairy/lactose/milk, nut, and gluten group expansion plus plant-milk/non-dairy-butter exclusions), `get_user_allergen_profile()`. |
| `app/modules/customers/router.py` | Profile (including `allergen_ingredients`) & saved address schemas + CRUD endpoints with strict ownership checks. |
| `app/modules/carts/router.py` | `COUPONS`, `compute_bill`, `get_cart_state` (with allergen warnings & `allergen_note`), `set_cart_item_for_user`, `/api/customer/cart*` including `PATCH /items/{menu_item_id}/allergen`. |
| `app/modules/orders/router.py` | `TRACKING_STAGES`, `CustomerOrderResponse` (single `delivery_partner_name` privacy invariant + snapshotted item allergen warnings/notes), `place_order_for_user` (with optional `item_allergen_notes` flush), HTTP order endpoints + `WS /api/customer/orders/{order_id}/ws`. |
| `app/modules/support/{__init__,service,router}.py` | Unified customer complaint creation & service request tracking (`create_support_ticket_for_user`, `list_support_tickets_for_user`, `get_support_ticket_for_user`, `add_customer_ticket_message`, `resolve_support_ticket_by_customer`, plus restaurant-owner `list_support_tickets_for_restaurant` & `update_support_ticket_for_restaurant`), shared by REST routes, Genie actions, and MCP `report_order_issue`. |
| `app/agent/memory_service.py` | Persistent Genie context memory service (`genie_user_memory`): `GenieMemoryState`, `is_memory_reset_intent()`, `extract_allergen_exclusions_from_text()` (natural-language allergy/intolerance/avoidance & explicit retraction parsing), `is_personal_memory_declaration()`, `load_genie_memory()`, `save_genie_memory()`, `clear_genie_memory()`, `update_genie_memory_from_user_turn()`, `append_genie_conversation_turn()`, `format_remembered_preferences()`, `merge_conversation_history()`. |
| `app/agent/llm_service.py` | Genie LLM provider orchestrator: `resolve_llm_config()`, `get_llm_provider_status()`, `extract_json_object()`, `_build_multiturn_messages_from_prompt()`, `call_gemini_json()` (multi-turn `contents`, Flash-Lite chain on 404, `x-goog-api-key` header), `call_openrouter_json()` failsafe (multi-turn `messages`, `openrouter/free` on 404/402), and `generate_genie_llm_decision()`. |
| `app/agent/action_service.py` | Human-in-the-loop permission-gated action engine (`genie_pending_actions` lifecycle, `parse_conversational_confirmation`, `propose_smart_order` [authoritative nutrition/macro/price/spice/safety/fastest-delivery scoring with history & favourites as tie-breakers + `Nutrition` preview row], `propose_submit_review` [Gemini/OpenRouter/deterministic AI review enhancement], `propose_place_cart_order`, `propose_add_to_cart`, `propose_manage_cart_options`, `propose_clear_cart`, `propose_reorder_past_order`, `propose_cancel_order`, `propose_report_order_issue`, `propose_update_profile_preferences`, `resolve_pending_action`). |
| `app/agent/recommendation_service.py` | Personalized DB-grounded food discovery, filtering & scoring engine: `GenieFoodFilters` (with `target_price` & `prefer_fastest`), `GenieDishRecommendation`, `load_user_recommendation_context()` (with `restaurant_order_counts` & `dish_order_counts`), `is_order_tracking_intent()` (natural-language + active-order contextual tracking matcher excluding complaints & delivery-time discovery), `extract_food_filters()` (broadened `min_protein_g=18` high-protein parsing, approximate budgets, bare speed terms, sticky safety memory, `_is_new_topic_or_order_message`, `_is_non_discovery_history_turn` excluding confirmations/tracking turns, and skipping topic carry-over on tracking queries), `merge_llm_filters()` (with `_LLM_NON_DISH_QUERY_RE` meta-term guard on `search_query`), `recommend_food()` (`HOT`/`SPICY` equivalence), `list_excluded_dish_names()`, `build_compact_catalog_for_llm()`. |
| `app/agent/guardrails.py` | Pre-LLM deterministic guardrails for Genie: `GuardrailVerdict` (with `follow_ups` populated only for `SMALLTALK`), `CROSS_USER_REFUSAL`, `NO_ACCESS_REPLIES` / `NO_ACCESS_REPLY`, `OUT_OF_SCOPE_REPLIES` / `OUT_OF_SCOPE_REPLY`, `PROMPT_INJECTION_REPLY`, `SMALLTALK_REPLY`, `TOOL_CONTEXT_CLARIFICATION`, `SCOPE_FOLLOW_UPS`, `pick_non_repeating_reply()`, `detect_no_access_request()`, `detect_cross_user_request()`, `extract_order_ids()`, `find_unowned_order_reference()`, `extract_ticket_ids()`, `find_unowned_ticket_reference()`, `detect_prompt_injection()`, `is_smalltalk()`, `has_order_context()`, `has_food_domain_signal()`, `evaluate_message_scope()`, `TOOL_CONTEXT_GUARDS` (all 14 customer tools, including ticket/support lookup), `is_tool_call_in_context()` (deny-by-default). |
| `app/agent/router.py` | `genie_chat`, `genie_recommendations`, `genie_get_pending_action`, `genie_confirm_action`, & `genie_clear_memory` with pre-LLM scope/cross-user/prompt-injection/smalltalk gate (`_guardrail_response`), per-tool context enforcement (`_guard_tool_call`), owned-order `track_order` lookup (`order_id` scoped by `user_id`), LLM `out_of_scope` tool handling & `track_order` context verification, read-only discovery, and permission-gated mutating actions via `genie_pending_actions`. |
| `app/mcp/authorization.py` | `MANDATORY_MCP_TOOLS` (8), `EXTENDED_CUSTOMER_MCP_TOOLS` (6), `ALL_CUSTOMER_MCP_TOOLS` (14), `MCP_TOOL_PERMISSIONS`, `can_invoke_mcp_tool`. |
| `app/mcp/tokens.py` | Revocable personal `twg_mcp_*` tokens (SHA-256 hashed), `create_mcp_access_token`, `list_mcp_access_tokens`, `revoke_mcp_access_token`, `verify_mcp_access_token`, `authenticate_mcp_token_string`, `authenticate_mcp_request`, `authenticate_mcp_url_token` (accepts `twg_mcp_*` only, rejects portal JWTs and conflicting Bearer headers with `401`; isolated from `verify_access_token` / `get_current_user`). |
| `app/mcp/tools.py` | `MCP_TOOL_SPECS` (all 14 customer tools), `execute_mcp_tool` (strict ownership, single-partner privacy, `confirm=true` gates on `place_order`/`cancel_order`), `list_mcp_resources`/`read_mcp_resource` (`twiggy://customer/{profile,cart,coupons}`), `list_mcp_prompts`/`get_mcp_prompt`. |
| `app/mcp/protocol.py` | `TwiggyMCPServer` JSON-RPC 2.0 dispatcher (`initialize`, `notifications/*`, `ping`, `tools/{list,call}`, `resources/{list,read,templates/list}`, `prompts/{list,get}`) supporting `2025-03-26` & `2024-11-05` and batch arrays. |
| `app/mcp/router.py` | Mounted MCP router with `_resolve_public_base_url` and `_NO_STORE_HEADERS`: `/api/mcp` (Streamable HTTP), `/api/mcp/sse` + `/api/mcp/messages`, `/api/mcp/openai/openapi.json`, `/api/mcp/openai/actions/{tool_name}`, zero-header `/api/mcp/connect/{mcp_token}*` endpoints (Streamable HTTP, SSE, OpenAPI 3.1.0, Custom GPT Actions), `/api/customer/mcp/tokens`, `/api/customer/mcp/clients/configs` (with `quick_connect`), `/api/customer/mcp/clients/{provider}/chat`. |
| `app/mcp/clients/base.py` | `TwiggyMCPClientSession`, `MCPToolCallRecord`, `MCPAgentRunResult`, `InProcessMCPTransport`, `StreamableHTTPMCPTransport`, `StdioSubprocessMCPTransport`. |
| `app/mcp/clients/claude_client.py` | `ClaudeMCPAgentClient` (Anthropic `/v1/messages`, `input_schema` conversion, coalesced history, grouped `tool_result` blocks), `build_claude_desktop_config`, `build_claude_code_config`, `build_claude_portable_desktop_config` (`npx -y mcp-remote`). |
| `app/mcp/clients/gemini_client.py` | `GeminiMCPAgentClient` (`x-goog-api-key` header, recursive `_sanitize_schema_for_gemini`, HTTP 404 model fallback, verbatim `thoughtSignature` preservation), `build_gemini_cli_config`, `build_gemini_portable_config`. |
| `app/mcp/clients/openai_client.py` | `OpenAIMCPAgentClient` (`/v1/chat/completions` tool loop + safe JSON arg error handling), `build_chatgpt_mcp_connector_config`, `build_openai_actions_openapi_schema` (OpenAPI 3.1.0; supports `action_path_prefix` & `require_bearer_header`). |
| `scripts/mcp_stdio.py` | Newline-delimited JSON-RPC 2.0 stdio MCP bridge supporting direct DB mode and remote HTTP proxy (`TWIGGY_API_URL`) with per-call token re-verification. |
| `scripts/mcp_client.py` | Unified CLI runner (`--agent claude|gemini|openai`, `--transport http|stdio|inprocess`, `--show-tools`, `--prompt`, `--interactive`). |
| `app/modules/delivery_partners/maps_service.py` | Google Maps Directions & Distance Matrix SDK client (`decode_google_polyline`, `estimate_route`, `rank_partner_distances_to_restaurant`, `evaluate_multi_order_batch`) with Haversine urban road fallback. |
| `app/modules/delivery_partners/location_hub.py` | Thread-safe `DeliveryLocationHub` connecting `WS /api/delivery/location/ws` updates to customer `WS /api/customer/orders/{id}/ws`. |
| `app/modules/delivery_partners/assignment_service.py` | Equal-opportunity dispatch (`lowest today_order_count`, then `rating DESC`), `rebalance_ready_orders_waitlist` (lowest price / last created waits), `set_partner_manual_status`, `confirm_order_pickup` (auto `BUSY`), `complete_order_delivery` (auto `AVAILABLE`). |
| `app/modules/delivery_partners/router.py` | `/api/delivery/*` REST endpoints + `WS /api/delivery/location/ws` live GPS tracking stream. |
| `app/modules/{rbac,workspaces,users,restaurant_memberships}/` | RBAC services & DTOs from initial scaffolding phase. |

### Backend Tests (`backend/tests/`)
| File | What It Verifies |
|---|---|
| `test_workspace_access.py` | Enum values, 9-cell matrix, mutual exclusion, switch validation. |
| `test_permissions.py` | Inheritance, `HANDLER` vs `OWNER`, cross-role isolation, registration schema forbids `account_type`. |
| `test_authorization_dependencies.py` | `401` missing/invalid token, `200` valid server-issued token, workspace/permission/membership/assignment/ownership dependencies. |
| `test_mcp_authorization.py` | Exact 8 mandatory tools allowed; admin/delivery/unknown tools denied. |
| `test_customer_workflow.py` | End-to-end API & WebSocket tests on isolated temp SQLite DB: registration (`CUSTOMER` only), sorting, full ingredients, cart/coupon/bill, privacy (no partner ID/list), cross-user denial (`403`), WebSocket auth + live packets, Genie MCP routing. |
| `test_restaurant_portals.py` | Strict handler financial isolation (zero forbidden keys + `403` on `/owner/*`), QR SVG generation, 6-char key verification/deletion/re-allocation, multiple handler creation & deactivation, max-2 early claims (`409` on 3rd), kitchen-close auto-credit, and EOD sweep tests. |
| `test_delivery_portal.py` | Google Maps polyline decoder & fallback, equal-priority dispatch (lowest daily count -> rating), waitlist lowest-price/last-created policy, 2–3 km SLA-safe multi-order batching, `AVAILABLE`/`NOT_AVAILABLE`/auto-`BUSY` lifecycle, WebSocket-only post-pickup tracking gate, dashboard deliveries/payout/separate tips count, and RBAC (`403`). |
| `test_genie_chatbot.py` | Gemini primary (`x-goog-api-key` header + hallucinated dish stripping), Gemini 404 Flash-Lite retry, OpenRouter failsafe takeover on Gemini failure, local deterministic fallback, veg/price/protein/spice/allergen-exclusion filters, multi-turn history carry-over, fast-delivery routing, natural-language & contextual order-tracking routing (`track_order`, stale-history isolation, LLM `search_query` meta-term guard, LLM `track_order` safety net), persistent lactose-intolerance context memory (excluding all milk/dairy across turns & empty history while allowing plant milks), `DELETE /api/customer/genie/memory`, unsafe LLM reply replacement, and `401` auth checks. |
| `test_genie_guardrails.py` | Pre-LLM `NO_ACCESS` (`"who am I?"`, `"what is my password?"`, `"what is the weather today"`, `"stock price of Apple"`) and `OUT_OF_SCOPE` blocking with zero LLM calls, non-repeating refusal rotation across history, empty follow-up chips on refusals (while keeping chips on smalltalk), `"recommend hot soup for rainy weather"` allowed, LLM tool-context guard rejecting forced `track_order` & handling `out_of_scope`, cross-user data isolation (`"I'm sorry, I can't access other user's data."` for third-party names/users/unowned `TWG-*` IDs + allowed own-order tracking), prompt-injection & smalltalk blocking before LLM, and `is_tool_call_in_context` / `evaluate_message_scope` unit checks. |
| `test_mcp_server_and_claude.py` | Personal `twg_mcp_*` lifecycle & strict scope isolation (`401` on portal endpoints, `403` cross-user revoke, `401` after revoke), Streamable HTTP `/api/mcp` (`202` notifications, 14 tools, 3 resources, 2 prompts, `confirm=true` gates, cross-user refusal), `scripts/mcp_stdio.py` round-trip, and `ClaudeMCPAgentClient` multi-tool loop (`input_schema`, grouped `tool_result`, config builders). |
| `test_mcp_gemini_client.py` | `_sanitize_schema_for_gemini` across all 14 tools + nullable unions, `.gemini/settings.json` builder, `GeminiMCPAgentClient` (`x-goog-api-key` header, 404 fallback, verbatim `thoughtSignature`, multi-tool `functionResponse` loop). |
| `test_mcp_openai_client.py` | `OpenAIMCPAgentClient` multi-tool loop + malformed JSON arg handling, OpenAPI 3.1.0 schema (`GET /api/mcp/openai/openapi.json`), Custom GPT Actions execution (`401`/`403`/`confirm` gate), `/api/customer/mcp/clients/{configs,{provider}/chat}` (`503` when unset + `200` mocked), and `scripts/mcp_client.py --show-tools`. |
| `test_support_tickets.py` | Direct order-linked and general complaint creation, event timeline tracking, customer follow-up messages & resolve (`409` after resolve), cross-user `403` / unauth `401` / `twg_mcp_*` `401` isolation, Genie `TKT-*` tracking & cross-user refusal, and restaurant-owner `IN_REVIEW` -> `RESOLVED` review with `HANDLER`/non-member `403`. |

## 8. Frontend Codebase Catalog (`frontend/`)

Next.js 15 App Router + React 19 + TypeScript + PWA + Playwright E2E.

### Design & Product Docs (Root)
- `PRODUCT.md` — customer workflow scope, role isolation invariants, honest integration status.
- `DESIGN.md` — Spiced Vermilion (`#D13B1F`) & Saffron-Marigold (`#C46A0E`) on Warm Sesame Ivory (`#FFF9F5`) tokens (zero green except statutory FSSAI veg dot), real food photography specs, typography (`Plus Jakarta Sans` + `JetBrains Mono` tabular numerals), and responsive mobile PWA architecture.
- `MCP_CONNECT_GUIDE.md` — plain-English, 3-step citizen guide to connect Twiggy to ChatGPT (Connectors & Custom GPT), Google Gemini (Web/Mobile & CLI), and Claude (Web/Desktop Connectors & downloadable Free Desktop config).

### Config, PWA & Root (`frontend/`)
| File | Purpose |
|---|---|
| `next.config.ts` | Proxies `/api/:path*` to `BACKEND_ORIGIN` (defaults to `http://127.0.0.1:8000`). |
| `playwright.config.ts` | `testDir: "./e2e"`, two projects: `laptop-chromium` (`1440×900`) and `mobile-pwa` (`390×844`, touch), auto-starts backend & frontend `webServer`s. |
| `src/app/manifest.ts` | Web App Manifest (`display: "standalone"`, `theme_color: "#D13B1F"`, `background_color: "#FFF9F5"`, icons, shortcuts). |
| `public/sw.js` | Service worker (`twiggy-shell-v2`) caching static shell assets and `/offline` fallback (never caches `/api/*`). |
| `public/icons/*` | Spiced Vermilion `icon-192.png`, `icon-512.png`, `icon-maskable-512.png`, `apple-touch-icon.png`, `icon.svg`. |
| `public/images/*` | 7 real restaurant cover JPEGs (`restaurants/*.jpg`, `800×480`) and 42 real dish JPEGs (`dishes/*.jpg`, `440×330`). |
| `src/app/offline/page.tsx` | Offline fallback screen. |
| `src/app/layout.tsx` | Root metadata, viewport (`themeColor: "#D13B1F"`), build-safe Google Fonts `<link>`, wraps `AuthProvider`, `WorkspaceProvider`, `CartProvider`, `GenieProvider`, `PwaProvider`. |
| `src/app/globals.css` | Complete Spiced Vermilion & Saffron-Marigold on Warm Sesame Ivory design system (zero green outside statutory FSSAI veg mark), Swiggy/Zomato 2-col dish cards, rounded mobile Genie bottom sheet, responsive portal tabs/controls, and safe-area toast/cart clearance. |

### Types, Lib & Providers
| File | Key Exports / Use |
|---|---|
| `src/types/customer.ts` | TypeScript DTOs for restaurants, menu items (with `matched_allergens`, `has_allergen_warning`), ingredients, addresses, profile (with `allergen_ingredients`), cart (with per-item `allergen_note`), bill, orders, tracking packets, Genie chat, MCP Connectors (`McpAccessToken*`, `McpClientConfigsResponse`, `McpAgentChatResponse`), and Support (`SupportTicket*`, `CreateSupportTicketInput`). |
| `src/types/auth.ts`, `workspace.ts`, `permissions.ts` | Identity, workspace metadata (`CUSTOMER` defaultRoute: `"/restaurants"`), UX-only permission helpers. |
| `src/lib/api.ts` | `apiFetch`, token storage helpers (`twiggy:access_token`), `getOrderWebSocketUrl`. |
| `src/providers/auth-provider.tsx` | Real server-verified auth (`login`, `register`, `logout`, `refreshUser`); fails closed; no client role-mutation API. |
| `src/providers/cart-provider.tsx` | Syncs personal cart & saved addresses with backend; exposes quantity steppers (with optional `allergenNote`), `setItemAllergenNote`, metadata updates, toast banner. |
| `src/providers/genie-provider.tsx` | Genie chat state, `GET /api/customer/genie/recommendations` loader (hydrating `rememberedPreferences` & `saved_history`), `DELETE /api/customer/genie/memory` (`clearMemory`), interactive filter chip state, `messagesRef`-backed multi-turn `history` (up to 20 turns) & `filters` submission, 1-tap `addRecommendedDishToCart`, + `isPanelOpen` (**docked open on `>= 1024px`, closed drawer by default on `< 1024px`**). |
| `src/providers/pwa-provider.tsx` | Registers `/sw.js`, handles `beforeinstallprompt`, tracks online/offline banner. |
| `src/providers/workspace-provider.tsx` | UI-only workspace preference context. |

### Components (`frontend/src/components/`)
| File | Key Exports / Use |
|---|---|
| `customer/icons.tsx` | Consistent-stroke SVG icons (`SearchIcon`, `MapPinIcon`, `StarIcon`, `MaximizeIcon`, `SparkleIcon`, `CartIcon`, `UserIcon`, `BagIcon`, `HomeIcon`, `HeartIcon`, `CloseIcon`, `SendIcon`, `DownloadIcon`, `ArrowLeftIcon`, `ClockIcon`, `BikeIcon`, `SettingsIcon`, `SupportIcon`, `RotateCcwIcon`, `ChevronDownIcon`, `CheckIcon`, `ShieldCheckIcon`, `PlusIcon`, `FlameIcon`, `WalletIcon`, `BoltIcon`, `MessageSquareIcon`, `CopyIcon`, `LinkIcon`). |
| `customer/customer-shell.tsx` | Sticky topbar (logo, address selector popover, nav links including `Support`, cart badge, `App Settings` icon button linking to `/profile?tab=settings`, PWA install CTA, Genie toggle), persistent floating desktop `GenieSidePanel` widget (mobile drawer) with reserved desktop right gutter, mobile floating cart bar, fixed mobile bottom nav. |
| `customer/genie-side-panel.tsx` | Completely redesigned Botanical Concierge UI (floating desktop widget, mobile sheet, or full-page Studio canvas): crisp header with emerald avatar, model pill, Full View expand link & reset/close buttons; unified slim filter chip rail & conditional memory strip; categorized welcome intent cards + personalized recommendation shelf; redesigned dish cards (with live cart count), Human-in-the-Loop approval receipt cards, 3-dot pulse thinking state, toggleable quick-prompt tray, and single-`<input>` capsule composer. |
| `customer/mcp-connectors-hub.tsx` | 1-click citizen MCP setup wizard rendered inside `/profile?tab=settings`: service picker (`ChatGPT`, `Google Gemini`, `Claude`), 1-click personal zero-header link generator & copy buttons (plus ChatGPT Custom GPT import link, Claude Free Desktop config download, and 1-line CLI commands), plain-English 3-step checklists & tap-to-copy sample prompts, `Active Connections` with 1-click `Disconnect` and collapsible custom-label form, plus collapsible developer sandbox & Bearer JSON configs. |
| `customer/food-card.tsx` | Swiggy/Zomato 2-column horizontal dish card with FSSAI mark, price, rating, calories, real dish photo thumbnail, allergen-greyed state + badge (still orderable), anchored `ADD`/stepper, **Maximize button** (top-right of photo), and **`450ms` long-press gesture** (mobile touch/pointer with move cancellation and hold bar). |
| `customer/dish-ingredients-modal.tsx` | Centered modal (laptop) / rounded bottom sheet (mobile) with grab handle, real dish hero banner photo, complete ingredients list, quantities, culinary notes, allergen chips, user allergen match banner/highlighting, nutrition macros, and sticky bottom cart stepper footer. |
| `customer/order-tracking-map.tsx` | Google Maps JS SDK loader (`NEXT_PUBLIC_GOOGLE_MAPS_API_KEY`) with live polyline/markers + interactive live coordinate vector map fallback when unset. |
| `restaurant/packing-qr-label-modal.tsx` | Full thermal-style packing & pickup label (restaurant name, order ID/timestamp, customer & drop area, cutlery, itemized dishes with FSSAI veg/non-veg marks & allergen notes, kitchen instructions, backend SVG QR + 6-char code) with `@media print` isolation, `Mark Order Ready`, and 6-char pickup code verification (strictly non-financial). |
| `restaurant/handler-portal-shell.tsx` | Kitchen Handler portal shell (zero financial metrics/links) with station chip, mobile tabs, and `<WorkspaceSwitcher />`. |
| `restaurant/owner-portal-shell.tsx` | Restaurant Owner business console shell with live `Kitchen Open/Closed` auto-settlement toggle (prompts `MorningStockModal` when opening the store), strict `HANDLER` block, and `<WorkspaceSwitcher />`. |
| `restaurant/owner-dish-composer-modal.tsx` | Pop-up modal for adding/editing dishes with dynamic ingredient & quantity rows and live AI Dietary & Nutrition preview (no manual vegetarian guesswork checkbox). |
| `restaurant/morning-stock-modal.tsx` | Shared non-financial Morning Opening Stock modal for Owners & Handlers with batch quick-fill controls and per-dish Hold Out-of-Stock toggles. |
| `restaurant/owner-analytics-charts.tsx` | Interactive SVG trend chart (Turnover / Profit / Margin % / Orders across Today / 7d / 30d with hover/click inspector), handler throughput comparison bars, star rating & reviews breakdown, and top dishes table. |
| `workspace/workspace-switcher.tsx` | Role-aware workspace toggle rendered in `CustomerShell`, `OwnerPortalShell`, `HandlerPortalShell`, and `DeliveryLayout`. Returns `null` for `CUSTOMER` accounts; displays `Customer` ↔ `Owner Portal` / `Handler Portal` / `Delivery Partner` for non-customer roles on both portal and Customer pages. |
| `workspace/workspace-guard.tsx` | UX-only auth/workspace guard with customer-clean sign-in prompt. |

### App Router Pages (`frontend/src/app/`)
- Public & Auth: `/` (customer landing, zero other-role links), `/login` (single unified login page that auto-routes `OWNER` → `/restaurant/owner`, `HANDLER` → `/restaurant/handler`, `DELIVERY_PARTNER` → `/delivery/dashboard`, `CUSTOMER` → `/restaurants`), `/restaurant-login` (server redirect to `/login`), `/register` (customer signup only), `/offline`.
- Customer `(authenticated)/(customer)/`: `/restaurants`, `/restaurants/[restaurantId]`, `/cart`, `/orders`, `/orders/[orderId]` (with inline `Order Support` ticket tracker & quick complaint form), `/support` (direct complaint composer, status filters, 3-step live ticket timeline, follow-up messages & resolve), `/profile` (with `<Suspense>` `?tab=` sync and inline MCP Settings in `App Settings`), `/genie` (2-column Genie Studio with Taste & Safety Profile, active memory & 1-tap playbooks).
- Restaurant Handler `(authenticated)/restaurant/handler/`: `/restaurant/handler` (queue), `/restaurant/handler/labels` (QR counter dispatch), `/restaurant/handler/menu` (dish stock toggle).
- Restaurant Owner `(authenticated)/restaurant/owner/`: `/restaurant/owner` (analytics dashboard), `/restaurant/owner/orders` (audit + owner kitchen handling), `/restaurant/owner/handlers` (create/manage handlers), `/restaurant/owner/settlements` (cached credits, 2-claim meter, close/EOD auto-settlement), `/restaurant/owner/menu` (pricing & margins).
- Legacy `/restaurant/{dashboard,orders,menu,analytics,staff,settings}` redirect to the corresponding Owner/Handler portal routes.
- Delivery Portal `(authenticated)/delivery/`: `/delivery/dashboard`, `/delivery/assignments`, `/delivery/active-delivery`, `/delivery/earnings`, `/delivery/history` (using `DeliveryPortalShell`, `DeliveryRouteMap`, `types/delivery.ts`).

### Frontend Tests (`frontend/tests/` & `frontend/e2e/`)
| File | Runner | What It Verifies |
|---|---|---|
| `tests/workspace-access.test.mjs` | `node --test` | Workspace access matrix, mutual exclusion, UX permission checks. |
| `e2e/customer-workflow.spec.ts` | `npx playwright test` | Runs across `laptop-chromium` (`1440×900`) and `mobile-pwa` (`390×844`, touch): PWA manifest/icons/sw, role isolation & overflow/palette audit, ARIA snapshot, sorting (`distance`, `rating`, `price_low`), food-card Maximize click (laptop) & long-press (mobile) -> complete ingredients modal, cart + coupon bill, live WebSocket order tracking + single delivery partner privacy, Genie side panel `track_order`, profile tabs, and isolated-user allergen workflow (profile `allergen_ingredients` -> greyed-out menu card -> cart warning banner & badge -> per-dish checkout allergen details -> order tracking summary). |
| `restaurant-portals.spec.ts` | `npx playwright test` | Verifies Handler strict financial isolation, `OWNER` page denial for `HANDLER`, full kitchen order lifecycle (`CONFIRMED` -> `PREPARING` -> backend QR 6-char label -> `ORDER_READY` -> pickup QR scan -> `DELIVERED` & QR deletion), Owner interactive charts, handler creation, settlements 2-claim meter, and Owner popup dish composer with AI dietary calculation, anytime restocking, manual Out-of-Stock toggle, and Morning Opening Stock modal across `laptop-chromium` and `mobile-pwa`. |
