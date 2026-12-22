# Agent Instructions (`Agents.md`)

Every agent working on the **Twiggy** repository **must** follow these instructions on every task, before making changes and before finishing.

## 1. Before You Start (Context Loading)

1. **Do NOT scan or read the entire codebase unnecessarily.**
2. Read these two files first:
   - [`AgentLogs.md`](AgentLogs.md) — recent changes, files created/modified, test status, and known notes/caveats.
   - [`ARCHITECTURE.md`](ARCHITECTURE.md) — full architecture, module boundaries, API/MCP contracts, database schema spec, and the catalog of existing files, functions, classes, components, hooks, and their uses.
3. Only read source files directly relevant to the task identified from `ARCHITECTURE.md` and `AgentLogs.md`.

## 2. During Your Work (Project Rules)

- **RBAC & Security invariants:**
  - Exactly three mutually exclusive account types: `CUSTOMER`, `RESTAURANT`, `DELIVERY_PARTNER`.
  - All account types inherit customer capabilities.
  - `RESTAURANT` and `DELIVERY_PARTNER` privileges must never coexist.
  - Deny-by-default authorization on the backend; **never** trust client-supplied account types, roles, permissions, restaurant IDs, or workspace selections.
  - Frontend guards and `hasPermission` helpers are **UX-only** and never replace backend authorization.
  - Never introduce authentication bypasses, hardcoded/mock users, or misleading placeholder `200 OK` endpoints for unimplemented features. Fail closed (`401`/`403`/`501`).
  - Public registration must always create `CUSTOMER` accounts only.
  - Keep all backend domain modules inside the single FastAPI modular monolith (`backend/app/modules/`). Do not split into per-role microservices.
- **Scaffolding honesty:** Always clearly distinguish implemented code from planned/future behavior.
- **Minimal, targeted changes:** Follow existing conventions and patterns documented in `ARCHITECTURE.md`.

## 3. After Making Changes (Mandatory Updates)

Before ending any turn that creates, edits, moves, or deletes files, you **must**:

1. **Update [`AgentLogs.md`](AgentLogs.md):**
   - Prepend or append a new dated log entry following the entry template at the top of `AgentLogs.md`.
   - Record: date/time, task summary, every file created/modified/deleted with a short description of what changed, key functions/exports added or changed, verification commands run and their results, and any known issues, warnings, or follow-ups.
2. **Update [`ARCHITECTURE.md`](ARCHITECTURE.md):**
   - Whenever you add, rename, remove, or meaningfully change any file, function, class, enum, FastAPI dependency, Pydantic schema, endpoint, MCP tool, database table/constraint, frontend route, provider, hook, component, or test suite, update the corresponding section and catalog entry in `ARCHITECTURE.md` so it always reflects the true state of the codebase.
3. **Run relevant verification:**
   - Backend changes: `cd backend; python -m pytest tests`
   - Frontend changes: `cd frontend; npm test; npm run typecheck; npm run build`
   - Note any skipped checks or pre-existing warnings honestly in `AgentLogs.md`.
4. **GitCommit:**
   - Commit the changes with a concise and descriptive commit message.
   - Do not make a push to Github, Commit only.

## 4. Quick Checklist

- [ ] Read `AgentLogs.md` and `ARCHITECTURE.md` first (avoid full-repo scans).
- [ ] Respected RBAC, deny-by-default, and modular monolith invariants.
- [ ] Updated `ARCHITECTURE.md` with any new/changed files, functions, and uses.
- [ ] Appended a new entry to `AgentLogs.md` detailing all changes and test results.
- [ ] Ran relevant tests/checks and reported outcomes truthfully.
