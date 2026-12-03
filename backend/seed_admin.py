"""Create or update one administrator account without touching other data.

Set ADMIN_EMAIL and ADMIN_PASSWORD in ``backend/.env`` or the process environment
before running ``python seed_admin.py``.
This utility only writes the matching admin document in the users collection;
it does not clear collections or create demo mentors, nominators, or cohorts.
"""
import asyncio
import re
from datetime import datetime, timezone

from motor.motor_asyncio import AsyncIOMotorClient

from app.core.config import settings
from app.core.security import get_password_hash, validate_password_strength


def get_admin_credentials() -> tuple[str, str, str]:
    email = (settings.ADMIN_EMAIL or "").strip().lower()
    password = settings.ADMIN_PASSWORD or ""
    name = settings.ADMIN_NAME.strip()

    if not email or not password:
        raise ValueError("Set ADMIN_EMAIL and ADMIN_PASSWORD in backend/.env or the process environment.")
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
        raise ValueError("ADMIN_EMAIL must be a valid email address.")
    if not name:
        raise ValueError("ADMIN_NAME cannot be empty.")

    valid, reason = validate_password_strength(password)
    if not valid:
        raise ValueError(f"ADMIN_PASSWORD is not strong enough: {reason}")
    return email, password, name


async def seed_admin() -> None:
    email, password, name = get_admin_credentials()
    client = AsyncIOMotorClient(
        settings.MONGODB_URL,
        serverSelectionTimeoutMS=10_000,
    )
    try:
        await client.admin.command("ping")
        db = client[settings.DATABASE_NAME]
        existing = await db.users.find_one({"email": email})
        if existing and existing.get("role") != "admin":
            raise ValueError(
                "That email is already assigned to a non-admin account; "
                "choose a separate admin email."
            )

        now = datetime.now(timezone.utc)
        admin_fields = {
            "name": name,
            "email": email,
            "passwordHash": get_password_hash(password),
            "role": "admin",
            "isActive": True,
            "firstLoginPasswordReset": False,
        }
        if existing:
            await db.users.update_one(
                {"_id": existing["_id"]},
                {"$set": admin_fields},
            )
            action = "Updated"
        else:
            admin_fields["createdAt"] = now
            await db.users.insert_one(admin_fields)
            action = "Created"

        print(f"{action} admin account {email} in database '{settings.DATABASE_NAME}'.")
    finally:
        client.close()


if __name__ == "__main__":
    try:
        asyncio.run(seed_admin())
    except (ValueError, OSError) as exc:
        raise SystemExit(str(exc)) from exc
