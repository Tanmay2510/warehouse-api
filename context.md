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
  intact. Admin accounts are protected: through the API, no one can change an admin's role or
  deactivate an admin, and an admin can change only their own password and name.
- **Auth**: simplejwt with a 15 min access token and a 12 h refresh token. Refresh tokens rotate and
  are blacklisted (token_blacklist app). Logout, deactivation and password resets revoke every refresh
  token the user has. `/api/auth/me/` returns the user and role. The user is loaded from the database
  on each request, so a deactivated user's access token stops working at once. After a password
  reset, an existing access token stays valid until it expires (≤ 15 min). Login is throttled
  (`LOGIN_THROTTLE_RATE`, default 60/minute per IP).
- **Passwords**: 12–128 characters, no whitespace, plus Django's similarity, common-password and
  numeric-only checks. Hashed with scrypt, because Django 6.1's PBKDF2 default measured about 2.4 s
  per hash locally (≈3 s logins). Scrypt is ≈0.4 s here.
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
- Slice 2, auth & user admin:
  - Endpoints: `POST /api/auth/token/` (returns access, refresh and user), `POST /api/auth/refresh/`,
    `POST /api/auth/logout/` and `GET /api/auth/me/`.
  - `/api/users/` (admin only): list, retrieve, create, PATCH (role and names), and the
    `set-password/`, `deactivate/` and `reactivate/` actions. PUT and DELETE return 405.
  - `accounts/permissions.py` has `IsAdmin`, `IsAuditorOrAdmin` and `IsTechnicianOrAdmin`.
  - `accounts/services.py` makes every change in one transaction with the target row locked.
  - Usernames are unique regardless of case (migration 0002). Input serializers reject unknown
    fields (`core/serializers.StrictFieldsMixin`).
  - 54 tests pass; they use the MD5 hasher for speed. Smoke-tested on a live runserver.
- Slice 3, warehouse read model (`warehouse` app):
  - Models `Location`, `Pallet`, `StockMovement` and `Shuttle`. A `Pallet` row is one stay in the
    warehouse: unloading clears `location` and sets `unloaded_at`, and the row is kept. The same
    pallet number can be loaded again later as a new row.
  - Database constraints:
    - one pallet per location;
    - pallet_number and barcode unique while in stock;
    - quantity ≥ 1;
    - in-stock and unloaded states consistent;
    - exactly one transfer point, and it is A1;
    - battery ≤ 100;
    - at most one LOAD and one UNLOAD per pallet stay.
  - Data migration 0002 creates the 25 locations and `SHUTTLE-01` (IDLE, 87%). It is idempotent
    and part of the schema, not demo data.
  - Endpoints (any role):
    - `GET /api/warehouse/map/`: all 25 cells plus occupied, free and capacity, in a fixed
      number of queries.
    - `GET /api/locations/{code}/`: case-insensitive code, with full pallet detail.
    - `GET /api/pallets/?status=in_stock|unloaded|all&q=&limit=&offset=`
    - `GET /api/pallets/{id}/`
    - `GET /api/shuttle/`
  - 72 tests pass.
- Slice 4, load / unload:
  - Endpoints (technician or admin only; auditors get 403):
    - `POST /api/operations/load/` with `{pallet_number, barcode, product_name, quantity, location}`
      returns 201.
    - `POST /api/operations/unload/` with `{location, pallet_id}` returns 200.
    - Both return `{pallet, movement, summary}`.
  - Validation:
    - Strings are trimmed.
    - pallet_number is upper-cased and limited to `[A-Z0-9._-]`, max 32.
    - barcode keeps its case, `[A-Za-z0-9._-]`, max 64.
    - product_name has whitespace collapsed and no control characters, max 120.
    - quantity is a whole number from 1 to 100000.
    - location is A1–E5 and case-insensitive. A1 is rejected as a destination.
    - Unknown fields are rejected.
  - 409 codes: `location_occupied`, `duplicate_pallet`, `duplicate_barcode`, `location_empty`,
    `stale_state` (the pallet at the location is not the `pallet_id` the user saw),
    `shuttle_unavailable` (shuttle in ERROR, OFFLINE or CHARGING) and `concurrent_update`.
  - `warehouse/services.py` runs each operation in one transaction. It locks the shuttle, then
    the location, then the pallet, so operations run one at a time. If a unique constraint is
    violated (`IntegrityError`), the request gets the same specific 409.
  - The SQLite test database is a file (`test_<name>`), so the two-thread race tests (two loads
    into the same location, two unloads of the same pallet) use real locking. Both passed 5
    runs in a row.
  - 107 tests pass. A live round trip over HTTP worked.
- Slice 5, dashboard (auditor or admin only; technicians get 403):
  - `GET /api/dashboard/history/?days=7` (1–31): one point per UTC day, oldest first, ending
    today. Each point has `occupied`, `free`, `loads`, `unloads` and `is_today`. The response
    also includes the `definition`, `timezone` and `as_of`.
    - occupied = loads minus unloads before the end of that day, replayed from `StockMovement`.
      For today the cut-off is now, so today's point always equals the live map.
    - Day ranges include the start and exclude the end. The whole response is one SQL
      aggregate.
  - `GET /api/dashboard/summary/`: occupied, free, % full, total quantity, stock by product,
    the 5 longest-stored pallets, load and unload counts for today and the last 7 days, and
    the 10 most recent movements.
  - `GET /api/movements/?kind=&location=&limit=&offset=`: the movement log, newest first.
  - Queries are in `warehouse/reports.py` and the views in `warehouse/dashboard.py`.
  - Test timestamps are "now minus N whole days", so results don't depend on the time of
    day. A fixed-clock test checks the midnight boundary.
  - 124 tests pass. Checked live.
- Slice 6, seeding & evaluation setup:
  - `python manage.py seed_demo` is safe to repeat:
    - It creates or updates the demo admin, auditor and technician from the `EVAL_*_USERNAME`
      and `EVAL_*_PASSWORD` variables. Usernames are matched ignoring case, and the role and
      active flag are reset.
    - The password is changed only if it differs, and a change revokes that user's refresh
      tokens.
    - An account whose password variable is missing is skipped with a message. A password
      that breaks the 12–128 / no-whitespace rule only produces a warning. Passwords are never
      printed.
  - Sample stock (`warehouse/seed.py`):
    - It is written only when there are no pallets and no movements yet, so it never touches
      real data and never duplicates. It also restores the layout and shuttle rows if any are
      missing.
    - Contents: 10 opening pallets loaded 8–20 days ago, then loads and unloads on each of the
      last 7 UTC days (07:00–19:00, never after now) towards end-of-day targets
      11, 12, 10, 13, 15, 14, 16.
    - Products are synthetic, barcodes are EAN-13 in the internal-use range, and the sample
      operations are attributed to the demo technician.
    - A fixed random seed makes the output identical for the same seeding time.
  - `python manage.py reset_demo --database-path <file> --yes` is the separate destructive
    reset. It runs only on SQLite, only when the path matches the configured database, and
    only with `--yes`. It deletes pallets and movements, keeps user accounts, then re-seeds.
  - `evaluation.json`:
    - env: `DJANGO_ALLOWED_HOSTS`, `CORS_ALLOWED_ORIGINS={ui_url}`,
      `LOGIN_THROTTLE_RATE=1000/minute`;
    - setup_commands: `seed_demo`;
    - ready_path: `/health/`.
  - CORS origins lose any trailing slash, and a local origin is allowed under both
    `localhost` and `127.0.0.1`.
  - 139 tests pass. An evaluator-style run worked end to end: fresh `SQLITE_PATH`,
    migrate, seed twice, runserver, health, three logins, history matching the map, CORS
    preflight, and no passwords in the logs.
  - Sample history is anchored to the seeding time. On the hosted database it moves out of
    the 7-day window about a week after seeding. Document this, or re-run `reset_demo`
    locally (hosted Postgres can't be reset).

- Slice 7, docs & deploy preparation:
  - `README.md` covers setup in PowerShell and bash, commands, environment variables, demo
    usernames, the API overview, test results, local vs hosted differences, Render deploy steps
    and known limitations.
  - `DESIGN.md` is filled in under all 11 headings.
  - `render.yaml` defines a Blueprint with a free web service and free Postgres. The secret key
    is generated by Render. `EVAL_*` passwords and `CORS_ALLOWED_ORIGINS` are entered in the
    dashboard (`sync: false`). At start it runs migrate, then seed_demo, then gunicorn with 2
    workers.
  - Hosted settings:
    - Render's hostname is accepted automatically.
    - HTTP is redirected to HTTPS, except `/health/`.
    - HSTS is 1 day, without subdomains or preload, and those two checks are silenced
      deliberately.
    - Removed the scaffold's console mail setting, since the app sends no email.
    - `check --deploy` is clean.
  - Added a public `GET /` index.
  - Hosted mode was checked locally with `DATABASE_URL=sqlite:///…`: the startup sequence,
    static files, the HTTPS redirect and HSTS, and host filtering all worked.
- Deployed (2026-12-01):
  - Repository: https://github.com/Tanmay2510/warehouse-api (public).
  - API: https://warehouse-api-gfal.onrender.com, running on Render's free web service and free
    Postgres (the database expires 30 days after creation).
  - Checked from outside:
    - `/health/` returns 200, which confirms Postgres is reachable;
    - `/` returns 200;
    - HTTP redirects to HTTPS and HSTS is set;
    - the uniform error JSON appears on 400, 401 and 404;
    - foreign CORS origins are refused;
    - static files are served.
- Added `AI_USAGE.md`, copied from the UI repository (which holds the primary version), with its
  UI-relative links pointed at the UI repository. README links the UI repository and AI_USAGE.md.

- UI deployed at https://warehouse-ui-ooz8.onrender.com, and the hosted `CORS_ALLOWED_ORIGINS` is
  set to it (checked: preflight allowed for that origin, refused for others). All three roles were
  exercised on the hosted demo from the UI (2026-12-01). The README links the UI repository, the
  hosted UI and the primary docs.

## In progress
- —

## Todo
- Hosted demo passwords (user): make sure all three `EVAL_*_PASSWORD` values in Render are
  different and 12–128 characters, then confirm the logins.
- Check on hosted Postgres: race behaviour and the partial unique indexes.
