# warehouse-api

The Django REST Framework API for the warehouse management take-home. The React UI, the
Playwright suite and the primary project documents live in the UI repository:
[README](https://github.com/Tanmay2510/warehouse-ui#readme),
[DESIGN.md](https://github.com/Tanmay2510/warehouse-ui/blob/master/DESIGN.md) and
[AI_USAGE.md](https://github.com/Tanmay2510/warehouse-ui/blob/master/AI_USAGE.md).

| | |
| --- | --- |
| UI repository | https://github.com/Tanmay2510/warehouse-ui |
| Hosted API | https://warehouse-api-gfal.onrender.com (health: [`/health/`](https://warehouse-api-gfal.onrender.com/health/)) |
| Hosted UI | https://warehouse-ui-ooz8.onrender.com |
| Browser login | https://warehouse-ui-ooz8.onrender.com/login |
| Design notes (API side) | [DESIGN.md](DESIGN.md) |
| AI usage | [AI_USAGE.md](AI_USAGE.md) (copy of the UI repository's version) |

## Runtime

- **Python 3.12** (developed on 3.12.3; Render uses 3.12.8)
- Django 6.1, Django REST Framework 3.18, djangorestframework-simplejwt 5.5
- SQLite locally (`SQLITE_PATH`); PostgreSQL when hosted (`DATABASE_URL`)

## Local setup

PowerShell:

```powershell
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
$env:SQLITE_PATH = "$PWD\db.sqlite3"
$env:EVAL_ADMIN_PASSWORD = "<your-disposable-admin-password>"
$env:EVAL_AUDITOR_PASSWORD = "<your-disposable-auditor-password>"
$env:EVAL_TECHNICIAN_PASSWORD = "<your-disposable-technician-password>"
python manage.py migrate --noinput
python manage.py seed_demo
python manage.py runserver 127.0.0.1:8000 --noreload
```

bash:

```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
export SQLITE_PATH="$PWD/db.sqlite3"
export EVAL_ADMIN_PASSWORD='<…>' EVAL_AUDITOR_PASSWORD='<…>' EVAL_TECHNICIAN_PASSWORD='<…>'
python manage.py migrate --noinput
python manage.py seed_demo
python manage.py runserver 127.0.0.1:8000 --noreload
```

Instead of exporting variables, you can copy `.env.example` to `.env` (git-ignored) and load it
in your shell. Django does not read `.env` by itself.

### Evaluation conventions

[`evaluation.json`](evaluation.json) sets the allowed hosts, `CORS_ALLOWED_ORIGINS={ui_url}` and
a higher login rate limit for the E2E run. It runs `python manage.py seed_demo` as the setup
command and uses `/health/` as the ready path (public, and 200 once the database answers).

## Commands

| Command | What it does |
| --- | --- |
| `python manage.py migrate --noinput` | Creates the schema, plus the fixed 5×5 layout (A1 = transfer point) and shuttle `SHUTTLE-01`. |
| `python manage.py seed_demo` | **Safe to repeat.** Creates or updates the three demo accounts from `EVAL_*`. Writes sample stock and 7 days of history **only if no pallet has ever been loaded**. Never deletes or duplicates data. |
| `python manage.py reset_demo --database-path <file> --yes` | **Destructive and separate.** Only on SQLite, and only if the path matches the configured database. Deletes pallets and history (keeps users), then re-seeds. |
| `pytest` | Runs the API test suite. |

## Environment variables

| Variable | Default | Purpose |
| --- | --- | --- |
| `SQLITE_PATH` | `./db.sqlite3` | SQLite database file (local). |
| `DATABASE_URL` | unset | Postgres URL (hosted). Takes precedence over `SQLITE_PATH`. |
| `DATABASE_SSL_REQUIRE` | `false` | Require TLS to Postgres (e.g. external providers such as Neon). |
| `DJANGO_SECRET_KEY` | ephemeral | **Required when `DATABASE_URL` is set.** If it's unset locally, a random key is generated at startup, so tokens stop working when the server restarts. |
| `DJANGO_DEBUG` | `false` | Django debug mode. |
| `DJANGO_ALLOWED_HOSTS` | `127.0.0.1,localhost` | Comma-separated. Render's hostname is added automatically. |
| `CORS_ALLOWED_ORIGINS` | empty | UI origin(s). A trailing slash is stripped, and a local origin is allowed as both `localhost` and `127.0.0.1`. |
| `CSRF_TRUSTED_ORIGINS` | empty | Only needed for the Django admin site behind HTTPS. |
| `LOGIN_THROTTLE_RATE` | `60/minute` | Login attempts allowed per client IP. |
| `EVAL_{ADMIN,AUDITOR,TECHNICIAN}_USERNAME` | `demo_admin`, `demo_auditor`, `demo_technician` | Demo usernames. |
| `EVAL_{ADMIN,AUDITOR,TECHNICIAN}_PASSWORD` | none | Demo passwords. If one is unset, that account is skipped. Never committed or logged. |

## Demo accounts

| Role | Username |
| --- | --- |
| Admin | `demo_admin` |
| Auditor | `demo_auditor` |
| Technician | `demo_technician` |

Passwords are not in this repository. Locally they come from the `EVAL_*` variables; hosted
passwords are set in the hosting dashboard.

## API overview

Every error response has the shape `{"code": "...", "detail": "...", "field_errors": {...}}`.
Send the access token as `Authorization: Bearer <access>`.

| Method & path | Roles | Purpose |
| --- | --- | --- |
| `GET /health/` | public | Readiness check (runs a database query). |
| `POST /api/auth/token/` | public | `{username, password}` → `{access, refresh, user}`. Rate-limited. |
| `POST /api/auth/refresh/` | public | `{refresh}` → new `access` and `refresh` (the old refresh token stops working). |
| `POST /api/auth/logout/` | public | `{refresh}` → that refresh token stops working. |
| `GET /api/auth/me/` | any | The current user and role. |
| `GET /api/warehouse/map/` | any | All 25 cells with occupancy and pallet summaries, plus counts. The UI polls this. |
| `GET /api/locations/{code}/` | any | One location with full pallet details. |
| `GET /api/pallets/?status=in_stock\|unloaded\|all&q=` | any | Pallet search, paginated. |
| `GET /api/pallets/{id}/` | any | One pallet, including after it has been unloaded. |
| `GET /api/shuttle/` | any | Shuttle identifier, status and battery level. |
| `POST /api/operations/load/` | technician, admin | `{pallet_number, barcode, product_name, quantity, location}` |
| `POST /api/operations/unload/` | technician, admin | `{location, pallet_id}` |
| `GET /api/dashboard/summary/` | auditor, admin | Occupancy, stock by product, longest-stored pallets, recent activity. |
| `GET /api/dashboard/history/?days=7` | auditor, admin | Daily occupied and free counts (UTC days). |
| `GET /api/movements/?kind=&location=` | auditor, admin | The load/unload log. |
| `/api/users/` (GET, POST, PATCH; actions `set-password/`, `deactivate/`, `reactivate/`) | admin | User administration. |

## Tests

```powershell
pytest
```

Latest run: **139 passed** (about 8 s, SQLite, Windows, Python 3.12.3). The suite covers:
- the role permission matrix;
- JWT refresh, logout and revocation;
- validation and every 409 conflict code;
- two-thread race tests for load and unload (real SQLite locking);
- history replay and UTC day boundaries;
- whether history matches the live map;
- that seeding is safe to repeat and the reset is guarded.

Tests use a fast password hasher and a file-backed test database (`test_<db name>`).

## Local vs hosted

| | Local evaluation | Hosted (Render) |
| --- | --- | --- |
| Database | SQLite file at `SQLITE_PATH` | Render free PostgreSQL via `DATABASE_URL` |
| Concurrency | SQLite `BEGIN IMMEDIATE` serializes writers | Row locks (`SELECT … FOR UPDATE`) on shuttle, location and pallet |
| Secret key | Ephemeral unless `DJANGO_SECRET_KEY` is set | Generated by Render, stable |
| Server | `runserver` | gunicorn (2 workers) + whitenoise |
| Seeding | `seed_demo` setup command | `migrate` + `seed_demo` at every start (both safe to repeat) |
| HTTPS | plain HTTP | HTTP is redirected to HTTPS (except `/health/`); HSTS 1 day; secure cookies |

## Deploying to Render (free, no payment card)

1. Push this repository to a public GitHub repository.
2. In Render, choose **New → Blueprint** and select the repository. [`render.yaml`](render.yaml)
   creates the free web service and the free PostgreSQL database.
3. When prompted, enter `CORS_ALLOWED_ORIGINS` (the hosted UI origin) and the three
   `EVAL_*_PASSWORD` values. Use different passwords, each 12–128 characters with no whitespace.
4. When the deploy finishes, open `https://<service>.onrender.com/health/`.

On the hosted demo, `CORS_ALLOWED_ORIGINS` is `https://warehouse-ui-ooz8.onrender.com`, the UI's
Render static site. Other origins are refused.

## Known limitations

- **Cold starts:** free Render services sleep after about 15 minutes idle, so the first request can take about a minute.
- **Database expiry:** Render's free PostgreSQL expires 30 days after creation. For a longer-lived demo, point `DATABASE_URL` at Neon and set `DATABASE_SSL_REQUIRE=true`.
- **Sample history ages out on the hosted demo.** It's dated relative to when the database was first seeded, so after a week it leaves the 7-day chart and only real activity remains. `reset_demo` refuses to run against Postgres by design.
- **Postgres-specific behaviour is untested.** The row locking and partial unique indexes haven't been run against Postgres locally (no Postgres was available), only through Render deploys.
- **Password resets:** after one, an already-issued access token stays valid until it expires (at most 15 minutes). Deactivation takes effect on the user's next request.
- **No live push:** the UI polls `/api/warehouse/map/`; there is no WebSocket or server-sent events support.
