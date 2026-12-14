"""Onboard a consultancy: create a tenant, its settings and its first owner (ADR 0008, #59).

The owner's password never comes from an argument, which would leave it in the shell history
and in the process list.
"""

import getpass
import sys

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import IntegrityError, transaction

from accounts.models import User
from tenants.models import Membership, Role, Tenant, TenantSettings

EMAIL_CONSTRAINTS = {"accounts_user_email_key", "user_email_unique_ci"}


class Command(BaseCommand):
    help = "Create a tenant, its settings and its first owner."
    # Tests pass their own standard input, as Django's createsuperuser does.
    stealth_options = ("stdin",)

    def add_arguments(self, parser):
        parser.add_argument("--name", required=True, help="The tenant's name.")
        parser.add_argument("--owner-email", required=True, help="The first owner's email.")
        parser.add_argument(
            "--password-stdin",
            action="store_true",
            help="Read the owner's password from the first line of standard input.",
        )

    def handle(self, *args, **options):
        name = options["name"].strip()
        if not name:
            raise CommandError("The tenant name cannot be blank.")
        # Checked before the password is asked for; the unique constraint still decides a race.
        if Tenant.objects.filter(name__iexact=name).exists():
            raise CommandError(f"A tenant named {name!r} already exists.")
        email = options["owner_email"].lower()
        # An existing user keeps their password; only a new one needs it (#59).
        owner = User.objects.filter(email__iexact=email).first()
        if owner is not None and not owner.is_active:
            # An owner who cannot sign in leaves the tenant with nobody to manage it.
            raise CommandError(f"{owner.email} is an inactive user and cannot be the owner.")
        password = None
        if owner is None:
            password = self._read_password(options)
            self._validate_password(password, email)

        # All or nothing: a tenant never exists without its settings and its first owner.
        try:
            with transaction.atomic():
                if owner is None:
                    owner = User.objects.create_user(email, password)
                tenant = Tenant.objects.create(name=name)
                TenantSettings.objects.create(tenant=tenant)
                Membership.objects.create(user=owner, tenant=tenant, role=Role.OWNER)
        except IntegrityError as error:
            # Another run wrote the same tenant or user after the checks above.
            constraint = _constraint_name(error)
            if constraint == "tenant_name_unique_ci":
                raise CommandError(f"A tenant named {name!r} already exists.") from None
            # The user has two unique indexes on email (ADR 0009); either may report first.
            if constraint in EMAIL_CONSTRAINTS:
                raise CommandError(
                    f"A user {email} was created while this ran; run the command again."
                ) from None
            raise

        who = "new user" if password is not None else "existing user"
        self.stdout.write(
            f"Created tenant {tenant.name} ({tenant.pk}) with owner {owner.email} ({who})."
        )
        if password is None and options["password_stdin"]:
            # A piped password that was not used must not pass unnoticed.
            self.stderr.write(
                f"{owner.email} is an existing user and was reused: password unchanged, "
                "standard input ignored."
            )

    def _read_password(self, options) -> str:
        stdin = options.get("stdin", sys.stdin)
        if options["password_stdin"]:
            return stdin.readline().rstrip("\r\n")
        if not stdin.isatty():
            # Without a terminal, getpass falls back to standard input and may echo the password.
            raise CommandError("No terminal to prompt on: pipe the password with --password-stdin.")
        password = getpass.getpass()
        if password != getpass.getpass("Password (again): "):
            raise CommandError("The passwords do not match.")
        return password

    def _validate_password(self, password: str, email: str) -> None:
        if not password:
            raise CommandError("The password cannot be empty.")
        try:
            # An unsaved user lets the similarity validator compare the password with the email.
            validate_password(password, user=User(email=email))
        except ValidationError as error:
            raise CommandError(" ".join(error.messages)) from None


def _constraint_name(error: IntegrityError) -> str | None:
    """The constraint PostgreSQL reported, from the psycopg error Django wraps."""
    diag = getattr(error.__cause__, "diag", None)
    return diag.constraint_name if diag else None
