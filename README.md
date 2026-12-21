# Twiggy

Food ordering platform with the Genie AI assistant. FastAPI modular monolith (`backend/`) + Next.js App Router (`frontend/`).

> **Status: RBAC scaffolding phase.** Authentication, persistence and restaurant/delivery workflows are **not implemented**. See [ARCHITECTURE.md](ARCHITECTURE.md).

## Account types (mutually exclusive, exactly one per user)

`CUSTOMER`, `RESTAURANT`, `DELIVERY_PARTNER`. All inherit customer capabilities. Restaurant and delivery privileges never coexist. Public registration creates `CUSTOMER` accounts only; other types come from controlled onboarding/invitation.

## Workspace access matrix

| Account Type | Customer | Restaurant | Delivery |
|---|---|---|---|
| CUSTOMER | Allowed | Denied | Denied |
| RESTAURANT | Allowed | Allowed | Denied |
| DELIVERY_PARTNER | Allowed | Denied | Allowed |

Switching workspaces is a UI-context change only: it does not change identity, account type, session, cart, conversations or orders, and grants nothing. The backend authorizes every request independently.

## Implemented vs. future

| Implemented (scaffolding) | Future |
|---|---|
| Account/workspace/membership-role enums, permission sets, workspace matrix (`backend/app/core/permissions.py`) | Database models, migrations, constraints |
| Centralized FastAPI authorization dependencies that fail closed (`core/authorization.py`) | Token auth, registration, onboarding/invitations |
| Module boundaries, MCP tool authorization policy | Membership/assignment lookups, all `/api/*` routes, MCP server, `/api/eval/token` |
| Frontend route groups, layouts, workspace switcher/guard/navigation, page shells | Real session, server-persisted workspace preference, workspace features |
| Unit tests for matrix, permissions, dependencies, MCP policy | Restaurant and delivery operations |

## Run

```powershell
# backend
cd backend; pip install -r requirements.txt; python -m pytest tests
uvicorn app.main:app --reload   # only GET /health exists

# frontend
cd frontend; npm install; npm run typecheck; npm test; npm run build
```
