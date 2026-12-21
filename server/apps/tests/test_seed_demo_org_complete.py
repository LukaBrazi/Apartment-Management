"""Every row created by ``seed_demo`` must belong to the demo organisation."""
from io import StringIO

import pytest
from django.apps import apps
from django.core.management import call_command

pytestmark = pytest.mark.django_db


def test_fresh_demo_data_has_no_rows_without_organization():
    call_command("seed_demo", stdout=StringIO())

    orphans = {}
    for model in apps.get_models():
        fields = {f.name: f for f in model._meta.fields}
        if "organization" in fields and fields["organization"].null:
            count = model.objects.filter(organization__isnull=True).count()
            if count:
                orphans[model.__name__] = count

    assert orphans == {}


def test_backfill_has_nothing_to_do_on_fresh_demo_data():
    call_command("seed_demo", stdout=StringIO())
    out = StringIO()

    call_command("backfill_tenant_orgs", stdout=out)

    lines = [line for line in out.getvalue().splitlines() if "заповнено" in line]
    assert lines
    assert all("заповнено 0, не визначено 0" in line for line in lines)
