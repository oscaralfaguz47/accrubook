import pytest
from django.contrib.admin.models import LogEntry
from django.contrib.auth import authenticate
from django.db import IntegrityError, transaction

from accounts.models import User

pytestmark = pytest.mark.django_db

PASSWORD = "correct-horse-battery-staple"  # noqa: S105 (a test user's password, not a secret)


def test_the_email_is_stored_in_lowercase():
    user = User.objects.create_user("Ana.Mora@Example.COM", PASSWORD)

    user.refresh_from_db()
    assert user.email == "ana.mora@example.com"


def test_saving_lowercases_an_email_set_directly():
    user = User.objects.create_user("ana@example.com", PASSWORD)

    user.email = "Ana.New@Example.com"
    user.save()

    user.refresh_from_db()
    assert user.email == "ana.new@example.com"


def test_the_database_rejects_an_email_that_differs_only_in_case():
    User.objects.create_user("ana@example.com", PASSWORD)
    other = User.objects.create_user("luis@example.com", PASSWORD)

    # update() skips save(), so only the Lower("email") constraint can stop this.
    with pytest.raises(IntegrityError, match="user_email_unique_ci"), transaction.atomic():
        User.objects.filter(pk=other.pk).update(email="ANA@example.com")


def test_sign_in_matches_the_email_in_any_case():
    user = User.objects.create_user("ana@example.com", PASSWORD)

    assert authenticate(username="ANA@Example.com", password=PASSWORD) == user


def test_the_admin_signs_in_lists_and_adds_users(client):
    User.objects.create_superuser("admin@example.com", PASSWORD)

    response = client.post(
        "/admin/login/?next=/admin/",
        {"username": "Admin@Example.com", "password": PASSWORD},
    )
    assert response.status_code == 302
    assert client.get("/admin/accounts/user/").status_code == 200
    assert client.get("/admin/accounts/user/add/").status_code == 200

    response = client.post(
        "/admin/accounts/user/add/",
        {
            "email": "New.Person@Example.com",
            "password1": "Another-strong-pass-42",
            "password2": "Another-strong-pass-42",
            "usable_password": "true",
        },
    )

    assert response.status_code == 302
    assert User.objects.filter(email="new.person@example.com").exists()
    # The admin log now points to accounts.User, with its UUID key.
    assert LogEntry.objects.get().user.email == "admin@example.com"
