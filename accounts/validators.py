from django.core.exceptions import ValidationError

MAX_PASSWORD_LENGTH = 128


class PasswordShapeValidator:
    """Passwords are at most 128 characters and contain no whitespace
    (matches the demo-account rule in the brief; the minimum length of 12 is
    enforced by Django's MinimumLengthValidator)."""

    def validate(self, password, user=None):
        if len(password) > MAX_PASSWORD_LENGTH:
            raise ValidationError(
                f"Password must be at most {MAX_PASSWORD_LENGTH} characters.",
                code="password_too_long",
            )
        if any(ch.isspace() for ch in password):
            raise ValidationError("Password must not contain whitespace.", code="password_whitespace")

    def get_help_text(self):
        return f"Your password must be at most {MAX_PASSWORD_LENGTH} characters with no whitespace."
