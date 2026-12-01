"""Create an admin account from a trusted shell without exposing credentials in env vars.

Run from ``backend/`` as ``python -m app.admin.create --email admin@example.com``.
The first account should use ``--role superadmin``; subsequent accounts can be
created by an operator with direct database access and assigned narrower roles.
"""

import argparse
import asyncio
import getpass
import uuid

from sqlalchemy import select

from app.db.database import async_session
from app.db.models import AdminAccount
from app.utils.passwords import PASSWORD_MAX_LENGTH, hash_password, password_policy_error


async def create_admin(email: str, name: str, role: str) -> None:
    normalized_email = email.strip().lower()
    async with async_session() as session:
        existing = await session.scalar(
            select(AdminAccount).where(AdminAccount.email == normalized_email)
        )
        if existing:
            raise SystemExit("An admin account with that email already exists.")
        count = await session.scalar(select(AdminAccount.id).limit(1))
        if count and role == "superadmin":
            print("Warning: additional superadmin account.")

        password = getpass.getpass("Admin password: ")
        confirmation = getpass.getpass("Confirm password: ")
        if password != confirmation:
            raise SystemExit("Passwords did not match.")
        if len(password) > PASSWORD_MAX_LENGTH:
            raise SystemExit(f"Password must be no longer than {PASSWORD_MAX_LENGTH} characters.")
        policy_error = password_policy_error(password)
        if policy_error:
            raise SystemExit(policy_error)

        session.add(
            AdminAccount(
                id=uuid.uuid4().hex,
                name=name.strip(),
                email=normalized_email,
                password_hash=hash_password(password),
                role=role,
                is_active=True,
            )
        )
        await session.commit()
    print(f"Created {role} admin account for {normalized_email}.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Bootstrap a separate RAG admin account")
    parser.add_argument("--email", required=True)
    parser.add_argument("--name", required=True)
    parser.add_argument("--role", choices=("superadmin", "support", "viewer"), default="superadmin")
    args = parser.parse_args()
    asyncio.run(create_admin(args.email, args.name, args.role))


if __name__ == "__main__":
    main()
