#!/usr/bin/env python3
"""Convenience startup script for the Office Hours Scheduling project.

This is NOT the main way to start the project (see README.md for the standard
setup). It asks whether you want to create a new admin account (an account
that is both a Django superuser and has the project's "admin" role), applies
any pending migrations, optionally runs the full test suite, and starts the
Django development server.

Usage:
    python start.py

Run it from the repository root with the project's virtual environment
activated so that Django is available.
"""

import getpass
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
PROJECT_DIR = os.path.join(ROOT, "Project")

CREATE_ADMIN_SNIPPET = """
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from accounts.models import User

email = {email!r}
password = {password!r}

if User.objects.filter(email__iexact=email).exists() or User.objects.filter(username=email).exists():
    print("An account with that email already exists. No account was created.")
else:
    user = User(username=email, email=email, role=User.Role.ADMIN)
    try:
        validate_password(password, user=user)
    except ValidationError as error:
        for message in error.messages:
            print("Password does not meet the project requirements:", message)
    else:
        User.objects.create_superuser(
            username=email,
            email=email,
            password=password,
            role=User.Role.ADMIN,
            is_staff=True,
            is_superuser=True,
        )
        print("Created admin account:", email)
"""


def run_manage(*args):
    """Run a manage.py command in the Project directory."""
    subprocess.run([sys.executable, "manage.py", *args], cwd=PROJECT_DIR, check=True)


def create_admin_account():
    """Prompt for admin credentials and create a superuser with the admin role."""
    email = input("Admin email address (used as username): ").strip().lower()
    if not email:
        print("No email entered; skipping account creation.")
        return
    password = getpass.getpass("Admin password: ")
    confirm = getpass.getpass("Admin password (again): ")
    if password != confirm:
        print("Passwords did not match; skipping account creation.")
        return
    if not password:
        print("Empty password; skipping account creation.")
        return

    snippet = CREATE_ADMIN_SNIPPET.format(email=email, password=password)
    subprocess.run(
        [sys.executable, "manage.py", "shell", "-c", snippet],
        cwd=PROJECT_DIR,
        check=True,
    )


def run_tests():
    """Run all discovered Django tests and stop startup if any tests fail."""
    print("Running all Django tests...")
    try:
        run_manage("test")
    except subprocess.CalledProcessError:
        print("Tests failed. The development server will not be started.")
        sys.exit(1)


def main():
    if not os.path.isdir(PROJECT_DIR):
        print(f"Could not find the Project directory at {PROJECT_DIR}")
        sys.exit(1)

    try:
        run_manage("check")
    except FileNotFoundError:
        print("Could not run manage.py. Is Python/Django installed?")
        sys.exit(1)
    except subprocess.CalledProcessError:
        print(
            "Django check failed. Activate the project's virtual environment and "
            "install requirements first: python -m pip install -r requirements.txt"
        )
        sys.exit(1)

    print("Applying database migrations...")
    run_manage("migrate")

    answer = input("Create a new admin account? [y/N]: ").strip().lower()
    if answer in ("y", "yes"):
        create_admin_account()

    answer = input("Run all tests before starting the server? [y/N]: ").strip().lower()
    if answer in ("y", "yes"):
        run_tests()

    print("Starting development server on http://127.0.0.1:8000/ ...")
    try:
        run_manage("runserver")
    except subprocess.CalledProcessError:
        print(
            "The server could not start. A server may already be running on "
            "127.0.0.1:8000, or the port is in use."
        )
        sys.exit(1)


if __name__ == "__main__":
    main()
