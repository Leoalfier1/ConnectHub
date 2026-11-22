import argparse
import getpass

from app.db import supabase

MIN_PASSWORD_LENGTH = 12


def find_auth_user(email: str):
    normalized = email.strip().lower()
    page = 1
    while True:
        users = supabase.auth.admin.list_users(page=page, per_page=200)
        for user in users:
            if str(getattr(user, "email", "")).strip().lower() == normalized:
                return user
        if len(users) < 200:
            return None
        page += 1


def read_password() -> str:
    password = getpass.getpass("Password (minimum 12 characters): ")
    repeated = getpass.getpass("Repeat password: ")
    if password != repeated:
        raise SystemExit("Passwords do not match.")
    if len(password) < MIN_PASSWORD_LENGTH:
        raise SystemExit(f"Password must be at least {MIN_PASSWORD_LENGTH} characters.")
    return password


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--email", required=True)
    parser.add_argument("--name", required=True)
    parser.add_argument("--reset-password", action="store_true")
    args = parser.parse_args()

    email = args.email.strip().lower()
    full_name = args.name.strip()
    if not email or not full_name:
        raise SystemExit("Email and name are required.")

    password = read_password()
    existing_user = find_auth_user(email)

    if existing_user is not None:
        user_id = str(getattr(existing_user, "id"))
        if args.reset_password:
            supabase.auth.admin.update_user_by_id(user_id, {"password": password})
            result = "linked existing user and reset password"
        else:
            result = "linked existing user"
    else:
        response = supabase.auth.admin.create_user(
            {"email": email, "password": password, "email_confirm": True}
        )
        user_id = str(getattr(getattr(response, "user", None), "id"))
        result = "created user"

    supabase.table("admin_profiles").upsert(
        {
            "user_id": user_id,
            "full_name": full_name,
            "role": "administrator",
            "is_active": True,
        },
        on_conflict="user_id",
    ).execute()

    print(f"{email}: {result}; administrator profile updated")


if __name__ == "__main__":
    main()
