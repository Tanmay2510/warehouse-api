# context.md — working state

## Goal
A DRF API for a 5×5 warehouse: A1 is the transfer point and the other 24 locations are storage.
It covers the admin, auditor and technician roles, load and unload, shuttle status, an auditor dashboard
with 7-day occupancy history, idempotent demo seeding from `EVAL_*` env vars, and free HTTPS hosting
on Postgres. Deadline: 2026-12-01 23:59.

## Decisions
- **User model**: custom `accounts.User(AbstractUser)` with `role` ∈ {ADMIN, AUDITOR, TECHNICIAN},
  created before the first migration. Admins can create and assign only auditor or technician users;
  admins come from seeding. "Remove access" sets `is_active=False`, which keeps movement history
  intact. An admin cannot deactivate or demote themselves.
- **Auth**: simplejwt with a short access token (~15 min) and a refresh token. `/api/auth/me/` returns
  the user and role. The user is loaded from the database on each request, so inactive users are
  rejected straight away.
- **Data model**: `Location` (25 fixed rows), `Pallet` (in stock while `location` is set),
  `StockMovement` (append-only LOAD/UNLOAD log) and `Shuttle` (identifier, status, battery_pct).
  Constraints: one in-stock pallet per location, and pallet_number and barcode are unique among
  in-stock pallets. Nothing can be loaded into A1.
- **History**: built from `StockMovement`. Each day's value is the occupied count at the end of that
  UTC day; for today it is the current count. Free = 24 − occupied. The seed writes 7 days of
  movements that replay exactly to the seeded current stock.
- **Concurrency**: load and unload lock the `Location` row and rely on unique constraints; a conflict
  returns 409. Unload sends the `pallet_id` the client saw, and a mismatch returns 409 `stale_state`.
- **Error codes**: `validation_error` 400, `not_authenticated` 401, `permission_denied` 403,
  `not_found` 404, and 409 for `location_occupied`, `location_empty`, `duplicate_pallet` and
  `stale_state`.

## Done
- Django project scaffold (`config/`, `core/`), pinned `requirements.txt`
- Project docs: CLAUDE.md, context.md, DESIGN.md skeleton
- Slice 1, settings & foundations:
  - Settings come from environment variables (`config/env.py`). Database precedence is
    `DATABASE_URL`, then `SQLITE_PATH`, then `./db.sqlite3`. SQLite runs in IMMEDIATE transaction
    mode with a 20 s timeout.
  - `DJANGO_SECRET_KEY` is required when `DATABASE_URL` is set. Without it locally, an ephemeral
    random key is generated, so JWTs stop working after a restart.
  - DRF uses JWT authentication, `IsAuthenticated` by default and JSON only. Access tokens last
    15 min and refresh tokens 12 h. CORS origins come from `CORS_ALLOWED_ORIGINS`.
  - `core/exceptions.py` returns the uniform error JSON. Services raise `ApiError` or `Conflict`
    with a stable code. Unknown URLs and 500s also return JSON via handler404/handler500.
  - `/health/` is public and returns 503 if the database doesn't answer.
  - `accounts.User` has a `role` field (default AUDITOR, enforced by a DB check constraint), with
    migration 0001.
  - Added `.env.example`, `pytest.ini` and 19 tests.

## In progress
- —

## Todo
2. Auth & user admin: token/refresh/me, permission classes, user CRUD, set-password, deactivate
3. Warehouse read model: models, locations/shuttle data migration, map, pallet detail and shuttle endpoints
4. Load / unload services and endpoints, with conflict tests
5. Dashboard summary + 7-day history
6. `seed_demo` (idempotent), `evaluation.json`, optional SQLite-only reset
7. README, fill DESIGN.md, hosted deploy
