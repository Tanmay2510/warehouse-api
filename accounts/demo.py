"""Demo accounts for evaluation and the hosted demo.

Each account's username and password come from environment variables (see .env.example).
Nothing secret is stored in the repository, and there are no default passwords. An account
whose password variable is unset is skipped.

Running this again is safe. It finds the account by username (ignoring case), resets its
role and makes it active, and changes the password only if it differs from the stored one.
A password change also revokes that user's existing refresh tokens.
"""
from django.db import transaction

from accounts.models import User
from accounts.services import revoke_refresh_tokens
from accounts.validators import MAX_PASSWORD_LENGTH

DEMO_ACCOUNTS = [
    # role, username variable, password variable, default username
    (User.Role.ADMIN, "EVAL_ADMIN_USERNAME", "EVAL_ADMIN_PASSWORD", "demo_admin"),
    (User.Role.AUDITOR, "EVAL_AUDITOR_USERNAME", "EVAL_AUDITOR_PASSWORD", "demo_auditor"),
    (User.Role.TECHNICIAN, "EVAL_TECHNICIAN_USERNAME", "EVAL_TECHNICIAN_PASSWORD", "demo_technician"),
]

MIN_DEMO_PASSWORD_LENGTH = 12


def password_shape_problems(password):
    """The brief's demo-password rule. Problems only produce a warning: the seed must
    never lock the evaluator out by refusing the credentials it was given."""
    problems = []
    if not MIN_DEMO_PASSWORD_LENGTH <= len(password) <= MAX_PASSWORD_LENGTH:
        problems.append(f"length should be {MIN_DEMO_PASSWORD_LENGTH}-{MAX_PASSWORD_LENGTH}")
    if any(ch.isspace() for ch in password):
        problems.append("contains whitespace")
    return problems


def ensure_demo_users(environ, log=print):
    """Create or update the demo users. Returns {role: user} for the accounts handled.
    Passwords are never logged."""
    users = {}
    for role, username_var, password_var, default_username in DEMO_ACCOUNTS:
        username = (environ.get(username_var) or "").strip() or default_username
        password = environ.get(password_var) or ""
        if not password:
            log(f"  skipped {role.lower()} '{username}': {password_var} is not set")
            continue
        for problem in password_shape_problems(password):
            log(f"  warning: {password_var} {problem}")

        with transaction.atomic():
            user = User.objects.select_for_update().filter(username__iexact=username).first()
            created = user is None
            if created:
                user = User(username=username)
            password_changed = created or not user.check_password(password)
            user.role = role
            user.is_active = True
            if password_changed:
                user.set_password(password)
            user.save()
            if password_changed and not created:
                revoke_refresh_tokens(user)

        action = "created" if created else ("updated (password changed)" if password_changed else "unchanged")
        log(f"  {role.lower()} '{user.username}': {action}")
        users[role] = user
    return users
