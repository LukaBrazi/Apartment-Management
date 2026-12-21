"""New profiles must not show a made-up phone number or an Indian address."""
import importlib

import pytest
from django.apps import apps
from rest_framework.test import APIClient

from apps.profiles.models import Profile
from apps.tests.factories import UserFactory

pytestmark = pytest.mark.django_db


def test_new_profile_has_neutral_defaults():
    profile = UserFactory().profile

    assert str(profile.phone_number) == ""
    assert profile.country_of_origin == "UA"
    assert profile.city_of_origin == ""


def test_profile_without_phone_can_be_read():
    client = APIClient()
    client.force_authenticate(user=UserFactory())

    assert client.get("/api/v1/profiles/user/my-profile/").status_code == 200


def test_migration_clears_only_the_old_placeholders():
    fake, real = UserFactory().profile, UserFactory().profile
    Profile.objects.filter(pk=fake.pk).update(
        phone_number="+919204178296", country_of_origin="IN", city_of_origin="Nagpur"
    )
    Profile.objects.filter(pk=real.pk).update(
        phone_number="+380501112233", country_of_origin="IN", city_of_origin="Delhi"
    )

    migration = importlib.import_module(
        "apps.profiles.migrations.0005_clear_placeholder_contacts"
    )
    migration.clear_placeholders(apps, None)

    fake.refresh_from_db()
    real.refresh_from_db()
    assert (str(fake.phone_number), fake.country_of_origin, fake.city_of_origin) == (
        "", "UA", "",
    )
    assert str(real.phone_number) == "+380501112233"
    assert (real.country_of_origin, real.city_of_origin) == ("IN", "Delhi")
