"""One-time switch from auth.User to accounts.User, then migrate (issue #57).

Django cannot change AUTH_USER_MODEL once admin's migrations are applied: `migrate`
stops with InconsistentMigrationHistory before running anything, because
admin.0001_initial now depends on accounts.0001_initial. This command clears the
old user tables and admin's history, then runs `migrate`, all in one transaction,
so a failure leaves the database exactly as it was.

It refuses to run when any of the old tables hold rows: those rows would be lost.
On a database that is new or already switched it only runs `migrate`.
"""

from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

OLD_USER_TABLES = ["auth_user_user_permissions", "auth_user_groups", "auth_user"]
CHECKED_TABLES = [*OLD_USER_TABLES, "django_admin_log"]


class Command(BaseCommand):
    help = "Switch from auth.User to accounts.User when needed, then migrate."

    def handle(self, *args, **options):
        with transaction.atomic():
            if self._swap_needed():
                self._swap()
            call_command("migrate", interactive=False, verbosity=options["verbosity"])

    def _swap_needed(self) -> bool:
        with connection.cursor() as cursor:
            cursor.execute("SELECT to_regclass('django_migrations') IS NOT NULL")
            if not cursor.fetchone()[0]:
                return False
            cursor.execute(
                "SELECT"
                " EXISTS (SELECT 1 FROM django_migrations"
                "         WHERE app = 'admin' AND name = '0001_initial'),"
                " EXISTS (SELECT 1 FROM django_migrations"
                "         WHERE app = 'accounts' AND name = '0001_initial')"
            )
            admin_applied, accounts_applied = cursor.fetchone()
        return admin_applied and not accounts_applied

    def _swap(self) -> None:
        with connection.cursor() as cursor:
            # Block concurrent writers until the transaction ends.
            cursor.execute(f"LOCK TABLE {', '.join(CHECKED_TABLES)} IN ACCESS EXCLUSIVE MODE")
            for table in CHECKED_TABLES:
                cursor.execute(f"SELECT EXISTS (SELECT 1 FROM {table})")  # noqa: S608
                if cursor.fetchone()[0]:
                    raise CommandError(
                        f"{table} holds rows; switching the user model would lose them."
                    )
            # Sessions store the old integer user id, which the UUID key cannot read.
            cursor.execute("DELETE FROM django_session")
            cursor.execute("DROP TABLE django_admin_log")
            cursor.execute("DELETE FROM django_migrations WHERE app = 'admin'")
            for table in OLD_USER_TABLES:
                cursor.execute(f"DROP TABLE {table}")
        self.stdout.write("Removed auth.User tables and admin history.")
