"""The operator's command that onboards a consultancy: tenant, settings and first owner (#59)."""

import io

import pytest
from django.core.management import CommandError, call_command
from django.db.models.signals import pre_save

from accounts.models import User
from tenants.management.commands.create_tenant import Command
from tenants.models import Membership, Role, Tenant, TenantSettings

pytestmark = pytest.mark.django_db

PASSWORD = "correct-horse-battery-staple"  # noqa: S105 (a test user's password, not a secret)


def create_tenant(*args: str, stdin: str = "") -> str:
    """Run the command as the operator would, and return what it printed."""
    out = io.StringIO()
    call_command("create_tenant", *args, stdin=io.StringIO(stdin), stdout=out, stderr=out)
    return out.getvalue()


def test_creates_the_tenant_its_settings_and_a_new_owner_from_standard_input():
    output = create_tenant(
        "--name",
        "Acme Consulting",
        "--owner-email",
        "Ana.Mora@Example.com",
        "--password-stdin",
        stdin=f"{PASSWORD}\n",
    )

    tenant = Tenant.objects.get()
    assert tenant.name == "Acme Consulting"
    assert tenant.settings.pk is not None
    owner = User.objects.get()
    assert owner.email == "ana.mora@example.com"
    assert owner.check_password(PASSWORD)
    membership = Membership.objects.get()
    assert (membership.user, membership.tenant) == (owner, tenant)
    assert (membership.role, membership.is_active) == (Role.OWNER, True)
    assert str(tenant.pk) in output
    assert PASSWORD not in output


def test_no_argument_takes_a_password():
    # A password in an argument stays in the shell history and the process list.
    parser = Command().create_parser("manage.py", "create_tenant")

    takes_a_password = [
        action.option_strings
        for action in parser._actions
        if "password" in action.dest and action.nargs != 0
    ]
    assert takes_a_password == []


def test_a_password_given_as_an_argument_is_refused():
    with pytest.raises(CommandError):
        create_tenant(
            "--name", "Acme Consulting", "--owner-email", "ana@example.com", "--password", PASSWORD
        )

    assert not Tenant.objects.exists()
    assert not User.objects.exists()


def test_a_failure_at_the_last_write_leaves_nothing_behind():
    # The membership is the last row the command writes: if it fails, the user, the tenant and
    # its settings written before it must be gone too.
    def fail(**kwargs):
        raise RuntimeError("membership write failed")

    pre_save.connect(fail, sender=Membership, dispatch_uid="fail-membership")
    try:
        with pytest.raises(RuntimeError, match="membership write failed"):
            create_tenant(
                "--name",
                "Acme Consulting",
                "--owner-email",
                "ana@example.com",
                "--password-stdin",
                stdin=f"{PASSWORD}\n",
            )
    finally:
        pre_save.disconnect(sender=Membership, dispatch_uid="fail-membership")

    assert not User.objects.exists()
    assert not Tenant.objects.exists()
    assert not TenantSettings.objects.exists()


def test_an_existing_user_becomes_the_owner_whatever_the_case_of_the_email():
    existing = User.objects.create_user("ana@example.com", PASSWORD)

    output = create_tenant("--name", "Acme Consulting", "--owner-email", "ANA@Example.com")

    assert list(User.objects.all()) == [existing]
    existing.refresh_from_db()
    assert existing.check_password(PASSWORD)
    membership = Membership.objects.get()
    assert (membership.user, membership.tenant.name) == (existing, "Acme Consulting")
    assert (membership.role, membership.is_active) == (Role.OWNER, True)
    assert "existing user" in output


def test_password_stdin_for_an_existing_user_is_ignored_and_says_so():
    existing = User.objects.create_user("ana@example.com", PASSWORD)
    stdin = io.StringIO("another-long-passphrase\n")
    out, err = io.StringIO(), io.StringIO()

    call_command(
        "create_tenant",
        "--name",
        "Acme Consulting",
        "--owner-email",
        "ANA@Example.com",
        "--password-stdin",
        stdin=stdin,
        stdout=out,
        stderr=err,
    )

    assert list(User.objects.all()) == [existing]
    existing.refresh_from_db()
    assert existing.check_password(PASSWORD)
    assert Membership.objects.get().user == existing
    assert stdin.tell() == 0
    assert "ana@example.com" in err.getvalue()
    assert "password unchanged" in err.getvalue()
    assert "standard input ignored" in err.getvalue()
    assert "another-long-passphrase" not in out.getvalue() + err.getvalue()


def test_an_inactive_user_is_refused_as_owner():
    User.objects.create_user("ana@example.com", PASSWORD, is_active=False)

    with pytest.raises(CommandError, match="inactive"):
        create_tenant("--name", "Acme Consulting", "--owner-email", "ana@example.com")

    assert not Tenant.objects.exists()
    assert not Membership.objects.exists()


def test_a_tenant_name_already_taken_in_any_case_is_refused_before_anything_is_written():
    Tenant.objects.create(name="Acme Consulting")

    with pytest.raises(CommandError, match="already exists"):
        create_tenant(
            "--name",
            "ACME consulting",
            "--owner-email",
            "ana@example.com",
            "--password-stdin",
            stdin=f"{PASSWORD}\n",
        )

    assert Tenant.objects.count() == 1
    assert not User.objects.exists()


def test_the_tenant_name_is_stored_without_surrounding_spaces():
    User.objects.create_user("ana@example.com", PASSWORD)

    create_tenant("--name", "  Acme Consulting  ", "--owner-email", "ana@example.com")

    assert Tenant.objects.get().name == "Acme Consulting"


def test_a_blank_tenant_name_is_refused_before_the_password_is_read():
    with pytest.raises(CommandError, match="name"):
        create_tenant(
            "--name",
            "   ",
            "--owner-email",
            "ana@example.com",
            "--password-stdin",
            stdin=f"{PASSWORD}\n",
        )

    assert not User.objects.exists()


@pytest.mark.parametrize(
    "weak",
    [
        "",
        "12345678",
        # Only the similarity validator refuses this one, so it fails unless the validators see
        # the new user's email.
        "ana.mora@example",
    ],
)
def test_a_password_the_validators_refuse_creates_nothing(weak):
    with pytest.raises(CommandError) as refused:
        create_tenant(
            "--name",
            "Acme Consulting",
            "--owner-email",
            "ana.mora@example.com",
            "--password-stdin",
            stdin=f"{weak}\n",
        )

    if weak:
        assert weak not in str(refused.value)
    assert not User.objects.exists()
    assert not Tenant.objects.exists()


class Terminal(io.StringIO):
    """Standard input attached to a terminal, where the command prompts for the password."""

    def isatty(self) -> bool:
        return True


@pytest.fixture
def typed_passwords(monkeypatch):
    """Replace the terminal prompt with the answers the operator would type, in order."""
    answers: list[str] = []
    monkeypatch.setattr("getpass.getpass", lambda prompt="Password: ": answers.pop(0))
    return answers


def test_prompts_for_the_password_twice_on_a_terminal(typed_passwords):
    typed_passwords.extend([PASSWORD, PASSWORD])

    call_command(
        "create_tenant",
        "--name",
        "Acme Consulting",
        "--owner-email",
        "ana@example.com",
        stdin=Terminal(),
        stdout=io.StringIO(),
    )

    assert User.objects.get().check_password(PASSWORD)
    assert typed_passwords == []


def test_two_different_passwords_at_the_prompt_create_nothing(typed_passwords):
    typed_passwords.extend([PASSWORD, "another-long-passphrase"])

    with pytest.raises(CommandError, match="do not match"):
        call_command(
            "create_tenant",
            "--name",
            "Acme Consulting",
            "--owner-email",
            "ana@example.com",
            stdin=Terminal(),
            stdout=io.StringIO(),
        )

    assert not User.objects.exists()
    assert not Tenant.objects.exists()


def test_without_a_terminal_it_asks_for_password_stdin_instead_of_prompting(typed_passwords):
    # getpass without a terminal falls back to reading standard input and may echo it.
    with pytest.raises(CommandError, match="--password-stdin"):
        create_tenant(
            "--name", "Acme Consulting", "--owner-email", "ana@example.com", stdin=f"{PASSWORD}\n"
        )

    assert not User.objects.exists()


def test_a_tenant_created_by_another_run_after_the_check_gives_a_clear_error():
    # Another run inserts the same name between this run's check and its insert; bulk_create
    # sends no signal, so the receiver does not call itself.
    def other_run(instance, **kwargs):
        Tenant.objects.bulk_create([Tenant(name=instance.name.upper())])

    pre_save.connect(other_run, sender=Tenant, dispatch_uid="other-run")
    try:
        with pytest.raises(CommandError, match="already exists"):
            create_tenant(
                "--name",
                "Acme Consulting",
                "--owner-email",
                "ana@example.com",
                "--password-stdin",
                stdin=f"{PASSWORD}\n",
            )
    finally:
        pre_save.disconnect(sender=Tenant, dispatch_uid="other-run")

    assert not User.objects.exists()


def test_a_user_created_by_another_run_after_the_lookup_gives_a_clear_error():
    def other_run(instance, **kwargs):
        User.objects.bulk_create([User(email=instance.email)])

    pre_save.connect(other_run, sender=User, dispatch_uid="other-run")
    try:
        with pytest.raises(CommandError, match="run the command again"):
            create_tenant(
                "--name",
                "Acme Consulting",
                "--owner-email",
                "ana@example.com",
                "--password-stdin",
                stdin=f"{PASSWORD}\n",
            )
    finally:
        pre_save.disconnect(sender=User, dispatch_uid="other-run")

    assert not Tenant.objects.exists()
