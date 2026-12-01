# CLAUDE.md — warehouse-api

Django REST Framework API for the warehouse management take-home (`docs/BRIEF.md`).
This repo is the **API only**; the React UI lives in a separate repository.
Running state of the work: `context.md`. Design decisions: `DESIGN.md`.

## Stack
- Python 3.12, Django 6.1, Django REST Framework, djangorestframework-simplejwt (JWT auth)
- Database: SQLite locally at `SQLITE_PATH` (fallback `./db.sqlite3`); Postgres when hosted via
  `DATABASE_URL` (parsed with dj-database-url). `DATABASE_URL` wins if both are set.
- django-cors-headers, whitenoise, gunicorn for hosting
- Tests: pytest + pytest-django

## Commands
```powershell
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python manage.py migrate --noinput
python manage.py seed_demo
python manage.py runserver 127.0.0.1:8000 --noreload
pytest
```

## Rules
1. **Roles are enforced in DRF permission classes**, kept in one module (`accounts/permissions.py`).
   The role is read from the database user row on every request (`request.user.role`), never from
   JWT claims or request input. Views do not do ad-hoc role checks.
2. **No secrets in the repo.** `SECRET_KEY`, database URLs and demo passwords come from environment
   variables. Only `.env.example` with placeholder values is committed. Never print or log `EVAL_*`
   passwords, including in tests.
3. **All state changes run inside `transaction.atomic()`**, in a service function (`services.py`),
   not in the view. Use `select_for_update()` when a read decides a write; database constraints are
   the backstop.
4. **Uniform error JSON** for every error response, produced by the custom DRF exception handler:
   `{"code": "<snake_case>", "detail": "<human message>", "field_errors": {"<field>": ["<msg>"]}}`.
   `field_errors` is `{}` when not applicable. Codes are stable (e.g. `location_occupied`).
5. **Commit after each slice**, with tests passing, and update `context.md` (Done / In progress / Todo)
   in the same commit.
6. Serializers validate input shape; services enforce workflow rules.
7. `docs/BRIEF.md` is the source of truth. Record every interpretation or assumption in `DESIGN.md`.
