"""Create the first administrator interactively; never hardcode credentials."""
from getpass import getpass
from fastapi import HTTPException
from pydantic import ValidationError
from app.auth import UserCreate, create_user
from app.db import SessionLocal

def main():
    print("Create an ServiceWatch administrator")
    name = input("Full name: ").strip()
    email = input("Email: ").strip()
    password = getpass("Password (at least 12 characters): ")
    if password != getpass("Confirm password: "):
        raise SystemExit("Passwords do not match. Run the command again.")
    try:
        payload = UserCreate(name=name, email=email, password=password, role="ADMIN")
        with SessionLocal() as db:
            user = create_user(db, payload)
        print(f"Administrator created: {user.email}. Sign in in your browser.")
    except ValidationError:
        raise SystemExit("Invalid name/email or password length (12-128 characters).")
    except HTTPException as error:
        raise SystemExit(str(error.detail))

if __name__ == "__main__":
    main()
