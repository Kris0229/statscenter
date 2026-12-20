"""One-off bootstrap for the initial super_admin account.

Run via `python -m app.db.bootstrap_superadmin`. Credentials come from
SUPERADMIN_EMAIL / SUPERADMIN_PASSWORD (env or .env) — never via API,
per BUILD_SPEC §6.0. Idempotent: no-op if a super_admin with that email
already exists.
"""
from app.core.config import get_settings
from app.core.errors import ApiError
from app.core.security import hash_password, validate_new_password
from app.db.session import SessionLocal
from app.models import User
from app.services.users import find_user_by_email, normalize_account_email


def bootstrap_superadmin() -> User:
    settings = get_settings()
    if not settings.SUPERADMIN_EMAIL or not settings.SUPERADMIN_PASSWORD:
        raise SystemExit(
            "SUPERADMIN_EMAIL and SUPERADMIN_PASSWORD must be set (env or .env)",
        )
    try:
        email = normalize_account_email(settings.SUPERADMIN_EMAIL)
    except ApiError as exc:
        raise SystemExit(f"SUPERADMIN_EMAIL is invalid: {exc.detail}") from exc

    db = SessionLocal()
    try:
        existing = find_user_by_email(db, email)
        if existing is not None:
            print(f"super_admin already exists: {existing.email}")
            return existing

        try:
            validate_new_password(settings.SUPERADMIN_PASSWORD)
        except ApiError as exc:
            raise SystemExit(f"SUPERADMIN_PASSWORD is invalid: {exc.detail}") from exc

        user = User(
            league_id=None,
            email=email,
            password_hash=hash_password(settings.SUPERADMIN_PASSWORD),
            display_name="System Admin",
            role="super_admin",
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        print(f"created super_admin: {user.email}")
        return user
    finally:
        db.close()


if __name__ == "__main__":
    bootstrap_superadmin()
