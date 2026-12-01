# DESIGN.md — Warehouse Management API

> The brief asks for the primary `DESIGN.md` at the UI repository root. This file is the API-side
> source and will be copied or linked there. Code paths are relative to the API repository.

## Interpretation

- **Layout:** the warehouse is a fixed 5×5 grid. A1 is the transfer point and the other 24 cells
  are storage locations holding at most one pallet each.
- **Operations are immediate.**
  - *Load* means palletize at A1, then the shuttle moves the pallet to the chosen free storage
    location.
  - *Unload* means the shuttle brings a location's pallet back to A1 and it leaves stock at once.
    There is no separate "clear A1" step, and A1 never holds stock.
- **Roles:**
  - Every signed-in user can see the map, pallet details and shuttle status.
  - Auditors are read-only and also get the dashboard.
  - Technicians load and unload.
  - Admins can do everything and also manage users.
- **Shuttle:** a single database row, shown read-only. The brief doesn't require editing its
  status or simulating its battery.
- **History:** the dashboard's 7-day chart is calculated from a log of every load and unload, not
  from separately stored daily totals (see *History chart definition*).

## Architecture and data model

```
client ── JWT ──> DRF view ──> permission class (role read from DB)
                     │
                     ├─ serializer: shape, normalization, field errors (400)
                     └─ service (transaction.atomic, row locks): workflow rules (409)
                                   │
                                   └─ models + DB constraints (backstop)
```

- Apps:
  - `accounts`: user model, authentication, user administration.
  - `warehouse`: the warehouse domain, operations, dashboard and seeding.
  - `core`: the uniform error handler, the health check and the root index.
- **`accounts.User`** extends Django's `AbstractUser` with a `role` field (ADMIN, AUDITOR or
  TECHNICIAN), checked by a database constraint. Usernames are unique regardless of case.
- **`Location`**: the 25 fixed rows (`code`, `column`, `row`, `is_transfer_point`). They're
  created by data migration `0002` because they're part of the schema, not demo data.
- **`Pallet`**: one *stay* of a pallet in the warehouse.
  - `location` is set while the pallet is in stock. Unloading clears `location` and sets
    `unloaded_at` and `unloaded_by`, and the row is kept for inspection.
  - The same pallet number can be loaded again later, as a new row.
- **`StockMovement`**: an append-only log of LOAD and UNLOAD events (pallet, storage location,
  user, timestamp). History is calculated from it.
- **`Shuttle`**: identifier, status and battery percentage.

Database constraints:
- one pallet per location;
- a pallet number or barcode can't be in stock twice;
- quantity is at least 1;
- a pallet is either in stock or unloaded, never both;
- exactly one transfer point, and it is A1;
- battery is 100% or less;
- each pallet stay has at most one load and one unload.

## Workflows

| Workflow | Effect |
| --- | --- |
| Load (`POST /api/operations/load/`) | Validates and normalizes input, locks the shuttle and then the location, checks for conflicts, creates the `Pallet` and a LOAD movement. Returns the pallet, the movement and updated counts. |
| Unload (`POST /api/operations/unload/`) | Locks the shuttle, the location and its pallet. Checks that the pallet is the one the user selected (`pallet_id`), clears its location and writes an UNLOAD movement. |
| Map refresh | The UI polls `GET /api/warehouse/map/` (one response, a fixed number of queries), so other sessions see changes within the polling interval. |
| User admin | Create, change role, set password, deactivate or reactivate. Deactivating or resetting a password revokes that user's refresh tokens. Users are never deleted, so the history keeps their names. |
| Seeding | `seed_demo` creates or updates the demo accounts from `EVAL_*` and writes sample stock and history only into a warehouse that has never had stock. `reset_demo` is a separate, guarded command for wiping it. |

## Permissions matrix

| Capability | Admin | Auditor | Technician | Anonymous |
| --- | :-: | :-: | :-: | :-: |
| Health, root, login, refresh, logout | ✓ | ✓ | ✓ | ✓ |
| `me`, map, locations, pallets, shuttle | ✓ | ✓ | ✓ | 401 |
| Load / unload | ✓ | 403 | ✓ | 401 |
| Dashboard summary, history, movement log | ✓ | ✓ | 403 | 401 |
| User administration | ✓ | 403 | 403 | 401 |

- Permissions are enforced by `accounts/permissions.py` (`IsAdmin`, `IsAuditorOrAdmin`,
  `IsTechnicianOrAdmin`).
- The role always comes from the user's database record, which is loaded on every request. It's
  never read from the JWT or the request, so demoting or deactivating a user takes effect on their
  next request. A test checks this.
- Admins can only assign the AUDITOR or TECHNICIAN role.
- Admin accounts are protected:
  - no one can change an admin's role or deactivate an admin through the API;
  - an admin can change only their own password;
  - no one can deactivate their own account.

## Auth

- **Tokens:** simplejwt issues an access token (15 minutes) and a refresh token (12 hours),
  sent as `Authorization: Bearer`.
  - Refreshing returns a new refresh token and invalidates the old one (blacklist app).
  - Logout invalidates the refresh token it's given.
  - Deactivating a user or resetting their password invalidates all of their refresh tokens.
- **Login responses** include the user's profile and role, so the UI can draw role-specific
  screens without an extra request.
- **Rate limit:** login is limited per IP (`LOGIN_THROTTLE_RATE`, default 60/minute;
  `evaluation.json` raises it for the E2E suite).
- **Passwords:**
  - Rules: 12–128 characters, no whitespace, plus Django's checks for being too similar to the
    username, too common or all-numeric.
  - Hashing: scrypt. Django 6.1's default PBKDF2 (1.5M iterations) measured about 2.4 s per hash
    on the development machine, which made logins take about 3 s; scrypt took about 0.4 s.
    PBKDF2 hashes still verify and are converted to scrypt on the next login.
- **CORS:** the token travels in a header, not a cookie, so no credentials cross origins. Only
  the configured UI origin is allowed.

## Validation and failure handling

- **One error shape:** `{code, detail, field_errors}` comes from `core/exceptions.py`, including
  401, 403, 404, 405, 429 and unexpected 500s (logged, with no internal details in the response).
  Django-level 404s and 500s use the same shape.
- **Load input:**
  - All fields are required and unknown fields are rejected.
  - Strings are trimmed.
  - `pallet_number` is upper-cased and limited to `[A-Z0-9._-]`, max 32 characters.
  - `barcode` keeps its case, `[A-Za-z0-9._-]`, max 64 characters.
  - `product_name` has repeated whitespace collapsed and may not contain control characters,
    max 120 characters.
  - `quantity` is a whole number from 1 to 100,000.
  - `location` is A1–E5 in either case; A1 is rejected.
- **Unload input:** `location` and `pallet_id`.
- **Workflow conflicts (409):**
  - `location_occupied`;
  - `duplicate_pallet` / `duplicate_barcode` (the message says where it already is);
  - `location_empty` (also catches a double-clicked unload);
  - `stale_state`: the location now holds a different pallet than the user selected, so nothing
    is unloaded;
  - `shuttle_unavailable`: the shuttle is ERROR, OFFLINE or CHARGING;
  - `concurrent_update`: the last-resort fallback.
- **Atomicity:** every change happens in one transaction, so a failed operation leaves nothing
  half-written.

## Concurrency

- **Lock order:** both operations lock the shuttle row first, then the location, then the pallet.
  Because there's a single shuttle, stock operations run one at a time, and the fixed order
  prevents deadlocks.
  - On Postgres these are `SELECT … FOR UPDATE` row locks.
  - On SQLite, `select_for_update` does nothing, but connections open transactions with
    `BEGIN IMMEDIATE` (20 s busy timeout), so writers queue instead of failing.
- **Backstop:** partial unique indexes enforce the invariants. If one is violated, the service
  re-runs its checks and returns the specific 409 rather than a 500.
- **Tests:** race tests start two loads into one location, and two unloads of one pallet, in two
  threads against a file-backed SQLite database. Exactly one succeeds each time.
- **Not tested on Postgres locally** (see *Deferred work*).

## History chart definition

- **Occupied:** for each UTC calendar day D, the number of storage locations holding a pallet at
  the end of D. That's the number of LOADs before the end of D minus the number of UNLOADs before
  it. Days start at 00:00:00 and an event at exactly midnight belongs to the new day.
- **Free:** 24 minus occupied.
- **Loads / unloads:** the number of movements during D.
- **Today:** the end of the day is the current time, so **today's point always equals the live
  map**.
- `GET /api/dashboard/history/?days=7` returns this definition as text along with the data, so
  the UI can show it.
- **Sample history:** `seed_demo` writes it through the same log.
  - 10 pallets are loaded 8–20 days back, then a few loads and unloads happen each day between
    07:00 and 19:00 UTC (never later than the current time), aiming at fixed end-of-day totals.
  - A fixed random seed makes it reproducible: the same seeding time gives identical data, and
    all dates are relative to the seeding time.
  - Real operations after seeding add to the same log, so the chart moves smoothly from sample to
    real activity.

## Assumptions

- **Physical pallets:** a pallet number and a barcode each identify one physical pallet, so
  neither can be in stock twice. After an unload, the same pallet may come back.
- **One load at a time:** a load always moves exactly one pallet, and A1 is free whenever an
  operation starts, because operations are immediate and run one at a time.
- **UTC:** history days are UTC days, and every timestamp in the API is UTC.
- **Admins** are set up by seeding or operations staff. In the app, admins manage auditor and
  technician accounts.
- **Removing access** deactivates the account rather than deleting it.

## Trade-offs

- **History from the log, not stored daily totals:** there's one source of truth and the chart
  always matches the map. The cost is one aggregate query per request, which is trivial at this
  scale.
- **Polling, not push:** simple and reliable on free hosting. The cost is up to one polling
  interval of delay.
- **Serializing through the single shuttle:** easy to reason about and matches the physical
  setup. Throughput is limited to one operation at a time, which is fine here.
- **Keeping unloaded pallets:** this preserves inspection history, at the cost of uniqueness
  rules that apply only while a pallet is in stock.
- **JWT with a blacklist:** works without cookies and across origins. The cost is that an access
  token stays valid for up to 15 minutes after a password reset.
- **Migrate and seed at start on Render's free tier,** which has no pre-deploy hook. Both are
  safe to repeat, but they add a little to cold starts.

## Deferred work

- Run the concurrency tests against PostgreSQL in CI (they currently run against SQLite only).
- Server-sent events or ETag / `If-None-Match` on the map so polling is cheaper.
- Editing shuttle status and battery, and maintenance windows.
- An audit log for user-administration actions (who changed which role and when).
- Stopping double-submits with idempotency keys on load. Today a duplicate load gets a 409.
- A refresh option for hosted sample history, and an admin-only reset.
