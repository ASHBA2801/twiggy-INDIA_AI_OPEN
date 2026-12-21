# Twiggy Architecture & Codebase Reference (`ARCHITECTURE.md`)

> **Legend:** **[Implemented]** = present in code (scaffolding phase); **[Planned]** = documented only, not implemented.
>
> **For agents:** Read this file and [`AgentLogs.md`](AgentLogs.md) before scanning the repository, and keep both updated per [`Agents.md`](Agents.md).

---

## 1. Account Types & Invariants

Three mutually exclusive account types — every user has exactly one **[Implemented: enums]**:

- `CUSTOMER`
- `RESTAURANT`
- `DELIVERY_PARTNER`

Invariants:
- All account types inherit **customer** capabilities (browsing, ordering, cart, Genie, personal order tracking/history).
- `RESTAURANT` and `DELIVERY_PARTNER` privileges can **never** coexist (`rbac.service.ensure_mutually_exclusive_roles` **[Implemented]**; DB constraints **[Planned]**).
- Public registration creates `CUSTOMER` accounts only. Privileged account types require controlled onboarding/invitation.
- Account-type conversion is a separate administrative operation — never a workspace switch.

## 2. Workspaces & Access Matrix

Three workspaces: `CUSTOMER`, `RESTAURANT`, `DELIVERY` **[Implemented]**.
Authoritative matrix: `backend/app/core/permissions.py::WORKSPACE_ACCESS_MATRIX` (mirrored for UX only in `frontend/src/types/permissions.ts`).

| Account Type | Customer | Restaurant | Delivery |
|---|---|---|---|
| `CUSTOMER` | Allowed | Denied | Denied |
| `RESTAURANT` | Allowed | Allowed | Denied |
| `DELIVERY_PARTNER` | Allowed | Denied | Allowed |

Workspace switching:
- Changes UI context only; never changes identity, session, account type, cart, conversation history, or personal order history.
- Grants no additional permissions; backend re-validates every request independently.
- `last_active_workspace` is a UI preference, not a credential. Frontend stores it in `localStorage` under `twiggy:last_workspace:${userId}` (revalidated against allowed workspaces on restore). Server persistence in `workspace_preferences` is **[Planned]**.

## 3. Authentication vs. Authorization

- **Authentication** (`backend/app/core/security.py`): establishes identity only. `verify_access_token` raises `NotImplementedError` — no bypass, no mock user.
- **Authorization** (`backend/app/core/authorization.py`): combines RBAC (account type), permission checks (operations), and resource-level checks (ownership, restaurant membership, delivery assignment). **Deny by default.**

| Dependency | Current Behavior (Scaffolding) |
|---|---|
| `get_current_user` | `401` without Bearer credentials; `501` with any token (verification not built) |
| `require_account_type(*types)` | `403` on inactive user or account-type mismatch |
| `require_workspace_access(workspace)` | Enforces `WORKSPACE_ACCESS_MATRIX`; `403` if denied |
| `require_permission(permission)` | Enforces account-level permissions; restaurant-scoped permissions are **always denied** here |
| `require_restaurant_membership(...)` | `403` for non-`RESTAURANT` accounts; **`501` fail-closed** for `RESTAURANT` until DB lookup exists |
| `require_restaurant_owner(...)` | Delegates to `require_restaurant_membership` restricted to `OWNER` |
| `require_delivery_assignment(...)` | `403` for non-`DELIVERY_PARTNER` accounts; **`501` fail-closed** otherwise |
| `require_resource_ownership(...)` | Enforces `owner_id == user.id` when a resolver is injected; **`501` fail-closed** without one |

Client-supplied account types, roles, permissions, restaurant IDs, and workspace selections are never trusted.

## 4. Restaurant Roles (`OWNER` vs. `HANDLER`)

| Permission Group | `HANDLER` | `OWNER` |
|---|---|---|
| `view_dashboard`, `view_orders`, `manage_orders`, `update_order_status`, `toggle_dish_availability` | Allowed | Allowed |
| `manage_profile`, `manage_menu`, `manage_pricing`, `manage_hours`, `view_analytics`, `manage_staff`, `manage_settings` | Denied | Allowed |

All restaurant permissions are scoped to restaurants where the authenticated user holds an active membership. Delivery partners cannot modify restaurant menus, pricing, or settings, and can only access their own assignments (customer contact info is hidden from unrelated partners).

## 5. Proposed Database Schema [Planned]

Documented in `backend/app/database/schema_spec.py::PROPOSED_SCHEMA` (no models/migrations yet):

- `users`: `id PK`, `email UNIQUE`, `password_hash`, `account_type CHECK('CUSTOMER','RESTAURANT','DELIVERY_PARTNER')`, `is_active`, `created_at`, `updated_at`
- `customer_profiles`: `id PK`, `user_id FK UNIQUE`, `diet`, `default_budget`, `created_at`, `updated_at` (allowed for all account types)
- `restaurant_memberships`: `id PK`, `user_id FK`, `restaurant_id FK`, `membership_role CHECK('OWNER','HANDLER')`, `is_active`, `created_at`, `updated_at`, `UNIQUE(user_id, restaurant_id)` (`RESTAURANT` users only — recommend composite FK on `(user_id, account_type)` with `CHECK(account_type='RESTAURANT')`)
- `delivery_partner_profiles`: `id PK`, `user_id FK UNIQUE`, `availability_status`, `created_at`, `updated_at` (`DELIVERY_PARTNER` users only — same composite-FK enforcement)
- `delivery_assignments`: `id PK`, `order_id FK UNIQUE(active)`, `delivery_partner_id FK`, `status`, `assigned_at`, `picked_up_at`, `delivered_at`
- `workspace_preferences`: `user_id PK FK`, `last_active_workspace CHECK('CUSTOMER','RESTAURANT','DELIVERY')`, `updated_at` (UI preference only)

## 6. Planned API Routes (None Exposed Yet)

Only `GET /health` is mounted. No placeholder `200 OK` endpoints exist for:
- `GET /api/auth/me`
- `GET /api/workspaces`, `GET /api/workspaces/active`, `PATCH /api/workspaces/active`
- `GET /api/customer/profile`, `PATCH /api/customer/profile`
- `GET /api/restaurant/{dashboard,orders,menu,staff}`
- `GET /api/delivery/{dashboard,assignments,history}`

## 7. MCP Authorization

Mandatory customer-oriented tools (unchanged): `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`.
- Policy implemented in `backend/app/mcp/authorization.py::can_invoke_mcp_tool`.
- Every account type may invoke all 8 tools within its **own personal customer context** (own cart, own orders).
- Restaurant/delivery privileges never widen MCP access. No admin/delivery tools are exposed.
- **[Planned]** `POST /api/eval/token` creates a fresh `CUSTOMER` account with the requested profile and returns a valid MCP bearer token.

## 8. Security Threats Addressed by Design

Privilege escalation, self-assigned roles (`PublicRegisterRequest` uses `extra="forbid"` and omits `account_type`), unauthorized workspace switching, cross-restaurant data access, IDOR, cross-user cart/order access, unauthorized delivery assignment access, and restaurant+delivery coexistence.

---

## 9. Backend Codebase Catalog (`backend/`)

Modular monolith — single deployment, no per-role microservices.

### Entry Point & Configuration
| File | Exports / Functions | Use |
|---|---|---|
| `backend/app/main.py` | `create_app() -> FastAPI`, `app`, `GET /health` | Builds the FastAPI app; exposes only `/health` returning `{"status": "ok", "phase": "rbac-scaffolding"}`. |
| `backend/app/core/config.py` | `Settings` (frozen dataclass), `settings` | Holds `app_name` (`"Twiggy"`), `environment` (`"development"`), `api_prefix` (`"/api"`). |
| `backend/requirements.txt` | — | Minimal backend dependencies (`fastapi`, `pydantic`, `pytest`, `httpx`). |

### Core RBAC, AuthN & AuthZ (`backend/app/core/`)
| File | Exports / Functions | Use |
|---|---|---|
| `backend/app/core/permissions.py` | `AccountType`, `WorkspaceType`, `RestaurantMembershipRole`, `Permission` (enums) | Defines the exact 3 account types, 3 workspaces, 2 restaurant membership roles, and all granular permissions (`customer:*`, `restaurant:*`, `delivery:*`). |
| | `CUSTOMER_PERMISSIONS`, `RESTAURANT_HANDLER_PERMISSIONS`, `RESTAURANT_OWNER_ONLY_PERMISSIONS`, `RESTAURANT_OWNER_PERMISSIONS`, `RESTAURANT_PERMISSIONS`, `RESTAURANT_ROLE_PERMISSIONS`, `DELIVERY_PARTNER_PERMISSIONS`, `WORKSPACE_ACCESS_MATRIX` | Immutable `frozenset` / dict policy definitions. |
| | `get_allowed_workspaces(account_type) -> frozenset[WorkspaceType]` | Returns allowed workspaces for an account type; unknown values return empty set (deny-by-default). |
| | `can_access_workspace(account_type, workspace) -> bool` | Checks whether an account type may access a workspace. |
| | `validate_workspace_switch(account_type, target_workspace) -> WorkspaceType` | Returns target workspace if allowed; raises `PermissionError` otherwise. Pure (never changes account type). |
| | `get_account_base_permissions(account_type) -> frozenset[Permission]` | Customer permissions for `CUSTOMER`/`RESTAURANT`; customer + delivery for `DELIVERY_PARTNER`. Excludes restaurant-scoped permissions. |
| | `get_restaurant_role_permissions(role) -> frozenset[Permission]` | Maps `OWNER` / `HANDLER` to its restaurant-scoped permissions. |
| | `has_permission(account_type, permission, restaurant_role=None) -> bool` | Deny-by-default check. Restaurant permissions require `RESTAURANT` account **and** a server-verified `restaurant_role`. |
| `backend/app/core/security.py` | `AuthenticatedUser` (frozen Pydantic model) | Server-established identity (`id: UUID`, `email`, `account_type`, `is_active`). |
| | `extract_bearer_token(authorization_header) -> str \| None` | Parses a `Bearer <token>` header; returns `None` if missing/malformed. |
| | `verify_access_token(token) -> AuthenticatedUser` | Raises `NotImplementedError` (fails closed until auth phase). |
| `backend/app/core/authorization.py` | `bearer_scheme` (`HTTPBearer(auto_error=False)`) | FastAPI security scheme used by `get_current_user`. |
| | `RestaurantMembershipRepository`, `DeliveryAssignmentRepository` (`Protocol`) | Future DI repository interfaces for DB-backed membership and assignment checks. |
| | `get_current_user(credentials)` | Returns `401` if no token; `501` for any token until `verify_access_token` is implemented. |
| | `require_account_type(*allowed_types)` | Checks `is_active` and account type; raises `403` otherwise. |
| | `require_workspace_access(workspace)` | Checks `is_active` and `can_access_workspace`; raises `403` otherwise. |
| | `require_permission(permission)` | Checks `is_active` and account-level `has_permission`; restaurant-scoped permissions always `403` here. |
| | `require_restaurant_membership(restaurant_id_param="restaurant_id", allowed_roles=(OWNER, HANDLER))` | `403` for non-`RESTAURANT` accounts; `501` fail-closed for `RESTAURANT` until DB lookup exists. |
| | `require_restaurant_owner(restaurant_id_param="restaurant_id")` | Wrapper around `require_restaurant_membership` with `allowed_roles=(OWNER,)`. |
| | `require_delivery_assignment(assignment_id_param="assignment_id")` | `403` for non-`DELIVERY_PARTNER` accounts; `501` fail-closed otherwise. |
| | `require_resource_ownership(resource_type, owner_id_resolver=None)` | `501` if no resolver; otherwise resolves owner ID and raises `403` unless `owner_id == user.id`. |

### Domain Modules (`backend/app/modules/`), MCP, Database & Boundaries
| File | Exports / Functions | Use |
|---|---|---|
| `modules/auth/schemas.py` | `PublicRegisterRequest` (`extra="forbid"`, no `account_type`), `CurrentUserResponse` | Blocks self-assignment of privileged account types on registration; defines planned `/api/auth/me` shape. |
| `modules/users/schemas.py` | `UserSummary` | Summary DTO (`id`, `email`, `account_type`, `is_active`). |
| `modules/rbac/service.py` | `evaluate_workspace_access`, `evaluate_permission`, `ensure_mutually_exclusive_roles` | Service-level wrappers over core policy + mutual-exclusion invariant validator (raises `ValueError` on violation). |
| `modules/workspaces/schemas.py` | `WorkspaceListResponse`, `ActiveWorkspaceResponse`, `UpdateActiveWorkspaceRequest` | DTOs for planned `/api/workspaces*` routes. |
| `modules/workspaces/service.py` | `WorkspaceService.resolve_active_workspace(account_type, requested_workspace)` | Validates workspace switching via `validate_workspace_switch`. |
| `modules/restaurant_memberships/schemas.py` | `RestaurantMembershipSchema`, `validate_membership_account_type(account_type)` | Membership DTO + enforces `RESTAURANT`-only membership rule. |
| `modules/delivery_partners/schemas.py` | `DeliveryPartnerProfileSchema`, `validate_delivery_profile_account_type(account_type)` | Delivery profile DTO + enforces `DELIVERY_PARTNER`-only profile rule. |
| `modules/{customers,restaurants,menus,carts,orders,confirmations,delivery_assignments,guardrails}/__init__.py` | Docstring only | Module boundary packages (**planned**, not implemented). |
| `backend/app/agent/__init__.py`, `backend/app/workers/__init__.py` | Docstring only | Module boundary packages (**planned**, not implemented). |
| `backend/app/mcp/authorization.py` | `MANDATORY_MCP_TOOLS`, `MCP_TOOL_PERMISSIONS`, `can_invoke_mcp_tool(account_type, tool_name) -> bool` | Authorizes the 8 mandatory customer MCP tools for all account types; denies all other tool names. |
| `backend/app/database/schema_spec.py` | `PROPOSED_SCHEMA` | Structured specification of the 6 proposed DB tables, columns, and constraints. |

### Backend Tests (`backend/tests/`)
| File | What It Verifies |
|---|---|
| `conftest.py` | Adds `backend/` to `sys.path`. |
| `test_workspace_access.py` | Exact enum values, full 9-cell access matrix, customer always allowed, restaurant/delivery exclusivity, unknown input denial, switch validation & immutability of account type. |
| `test_permissions.py` | Customer permission inheritance, no restaurant perms without membership role, `HANDLER` vs `OWNER` boundaries, cross-role isolation, registration schema forbids `account_type`, mutual-exclusion invariants. |
| `test_authorization_dependencies.py` | `401` with no token, `501` fail-closed with token, account-type/workspace/permission/membership/assignment/ownership dependency behaviors via `dependency_overrides`. |
| `test_mcp_authorization.py` | Exact 8 mandatory tools allowed for all 3 account types; admin/delivery/unknown tools denied. |

---

## 10. Frontend Codebase Catalog (`frontend/`)

Next.js 15 App Router + React 19 + TypeScript.

### Config & Root
| File | Exports / Use |
|---|---|
| `frontend/package.json` | Scripts: `dev`, `build`, `start`, `typecheck` (`tsc --noEmit`), `test` (`node --test tests/`). |
| `frontend/tsconfig.json` | Strict TypeScript config with `@/*` → `./src/*` alias. |
| `frontend/next.config.ts` | Minimal Next.js config. |
| `frontend/src/app/layout.tsx` | `RootLayout`: wraps app in `AuthProvider` and `WorkspaceProvider`. |
| `frontend/src/app/globals.css` | Shared responsive styles for topbar, workspace switcher, sidebar nav, cards, badges, and notices. |

### Types (`frontend/src/types/`)
| File | Exports / Functions | Use |
|---|---|---|
| `auth.ts` | `AccountType`, `RestaurantMembershipRole`, `RestaurantMembership`, `AuthUser`, `AuthState` | Identity & membership TypeScript types. |
| `workspace.ts` | `WorkspaceType`, `WorkspaceMetadata`, `WorkspaceNavItem`, `WORKSPACES`, `WORKSPACE_NAV` | Workspace labels, default routes, and per-workspace navigation links. |
| `permissions.ts` | `CUSTOMER_PERMISSIONS`, `RESTAURANT_HANDLER_PERMISSIONS`, `RESTAURANT_OWNER_ONLY_PERMISSIONS`, `DELIVERY_PERMISSIONS`, `Permission`, `WORKSPACE_ACCESS_MATRIX` | UX-only mirror of backend permissions and workspace matrix. |
| | `getAllowedWorkspaces(accountType)`, `canAccessWorkspace(accountType, workspace)`, `getRestaurantRolePermissions(role)`, `hasPermission(accountType, permission, restaurantRole?)` | Pure UI-gating helpers (never replace backend authorization). |

### Providers & Hooks (`frontend/src/providers/`, `frontend/src/hooks/`)
| File | Exports | Use |
|---|---|---|
| `providers/auth-provider.tsx` | `AuthContext`, `AuthProvider({ children, initialUser = null })` | Defaults to unauthenticated (fail closed). No client-side role-mutation method. |
| `providers/workspace-provider.tsx` | `WorkspaceContext`, `WorkspaceProvider` | Computes `allowedWorkspaces`, restores/persists `last_workspace` in `localStorage` per user id only if allowed, syncs with route prefix, exposes `switchWorkspace(target)` (navigates to target default route; returns `false` if unauthorized). |
| `hooks/use-auth.ts` | `useAuth()` | Reads `AuthContext`. |
| `hooks/use-workspace.ts` | `useWorkspace()` | Reads `WorkspaceContext`. |
| `hooks/use-permissions.ts` | `usePermissions()` → `{ can(permission, restaurantRole?) }` | UX-only permission check helper. |

### Components (`frontend/src/components/`)
| File | Exports | Use |
|---|---|---|
| `workspace/workspace-switcher.tsx` | `WorkspaceSwitcher` | Static `"Customer"` label for `CUSTOMER`; tab switcher showing only allowed workspaces for `RESTAURANT` / `DELIVERY_PARTNER` (opposite workspace never rendered). Returns `null` if unauthenticated. |
| `workspace/workspace-navigation.tsx` | `WorkspaceNavigation({ workspace })` | Renders active-highlighted nav links from `WORKSPACE_NAV[workspace]`. |
| `workspace/workspace-guard.tsx` | `WorkspaceGuard({ requiredWorkspace, children })` | UX-only guard: shows "Authentication required" if logged out, "Workspace access denied" if unauthorized. |
| `ui/page-shell.tsx` | `PageShell({ title, description?, planned? })` | Scaffolding card displaying a `"Scaffold – not implemented"` badge and planned capabilities. |
| `{auth,customer,restaurant,delivery,ui}/index.ts` | Barrel re-exports | Module boundaries (`ui/index.ts` exports `PageShell`; others are `export {}`). |

### App Router Route Groups & Pages (`frontend/src/app/`)
| Route Group / Path | Layout / Pages | Notes |
|---|---|---|
| `(public)/page.tsx` → `/` | Landing page | Links to login, register, and the 3 workspaces. |
| `(auth)/login/page.tsx` → `/login`, `(auth)/register/page.tsx` → `/register` | Auth shell pages | Notes auth is planned and public registration creates `CUSTOMER` accounts only. |
| `(authenticated)/layout.tsx` | Shared header + `WorkspaceSwitcher` | Nested by all 3 workspace layouts. |
| `(authenticated)/(customer)/` → `/genie`, `/restaurants`, `/cart`, `/orders`, `/profile` | `layout.tsx` (`WorkspaceGuard` + `WorkspaceNavigation` for `CUSTOMER`) + 5 `PageShell` pages | Route group `(customer)` keeps customer routes at root URLs. |
| `(authenticated)/restaurant/` → `/restaurant/{dashboard,menu,orders,analytics,staff,settings}` | `layout.tsx` (`WorkspaceGuard` + `WorkspaceNavigation` for `RESTAURANT`) + 6 `PageShell` pages | Independent restaurant workspace layout. |
| `(authenticated)/delivery/` → `/delivery/{dashboard,assignments,active-delivery,history,earnings}` | `layout.tsx` (`WorkspaceGuard` + `WorkspaceNavigation` for `DELIVERY`) + 5 `PageShell` pages | Independent delivery workspace layout. |

### Frontend Tests (`frontend/tests/`)
| File | What It Verifies |
|---|---|
| `workspace-access.test.mjs` | Runs via `node --test`: verifies 3-account × 3-workspace matrix, restaurant/delivery mutual exclusion, unknown account returns empty, and permission checks (`CUSTOMER` inheritance, `HANDLER` vs `OWNER`, cross-role isolation). |
