"""Lists can be read to the end: page size is adjustable, order is stable.

The admin panel, the guard portal and "my issues" used to show ten rows and
nothing told the user that there were more.
"""
from datetime import date

import pytest
from rest_framework.test import APIClient

from apps.organizations.models import Organization, OrganizationMembership
from apps.passes.models import VehiclePass
from apps.tests.factories import UserFactory

pytestmark = pytest.mark.django_db


@pytest.fixture
def org():
    return Organization.objects.create(name="ЖК", slug="zhk-pagination")


@pytest.fixture
def staff_client(org):
    user = UserFactory(is_staff=True)
    OrganizationMembership.objects.create(user=user, organization=org, role="admin")
    client = APIClient()
    client.force_authenticate(user)
    return client


@pytest.fixture
def passes(org):
    tenant = UserFactory()
    rows = VehiclePass.objects.bulk_create(
        VehiclePass(tenant=tenant, organization=org, visit_date=date(2026, 1, 1))
        for _ in range(23)
    )
    # Same visit date and creation time: nothing but the pk separates them.
    VehiclePass.objects.update(created_at=rows[0].created_at)
    return rows


def test_page_size_is_adjustable(staff_client, passes):
    data = staff_client.get("/api/v1/passes/?page_size=100").data

    assert data["count"] == 23
    assert len(data["results"]) == 23


def test_page_size_has_a_ceiling(staff_client, passes):
    from apps.common.pagination import StandardPagination

    assert StandardPagination.max_page_size == 100


def test_ties_do_not_lose_or_repeat_rows(staff_client, passes):
    seen = []
    for page in (1, 2, 3):
        data = staff_client.get(f"/api/v1/passes/?page={page}").data
        seen += [row["id"] for row in data["results"]]

    assert sorted(seen) == sorted(str(row.id) for row in passes)


def test_order_always_ends_with_the_primary_key(passes):
    from apps.common.pagination import stable_order

    ordering = stable_order(VehiclePass.objects.all()).query.order_by

    assert ordering == ("-visit_date", "-created_at", "pk")


def test_sliced_queryset_is_left_alone(passes):
    from apps.common.pagination import stable_order

    assert len(stable_order(VehiclePass.objects.all()[:5])) == 5


@pytest.mark.parametrize(
    "path",
    [
        "issues/",
        "issues/assigned/",
        "issues/my-issues/",
        "passes/",
        "passes/my/",
        "posts/announcements/",
        "posts/announcements/admin/",
        "posts/all/",
        "profiles/admin/all/",
        "profiles/non-tenant-profiles/",
        "reports/my-reports/",
    ],
)
def test_every_list_uses_the_shared_pagination(path):
    from django.urls import resolve

    from apps.common.pagination import StandardPagination

    view = resolve(f"/api/v1/{path}").func.view_class

    assert issubclass(view.pagination_class, StandardPagination)
