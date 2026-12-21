"""Who may change an organisation and its memberships through the API.

``test_views.py`` posts to ``/api/v1/orgs/<id>/`` which is not a route,
so its "denied" checks pass on 404.  These tests use the real URLs.
"""
import pytest
from rest_framework.test import APIClient

from apps.organizations.models import Organization, OrganizationMembership, OrgRole

pytestmark = pytest.mark.django_db

ORGS = "/api/v1/orgs/organizations/"
MEMBERSHIPS = "/api/v1/orgs/memberships/"


def client_for(user) -> APIClient:
    client = APIClient()
    client.force_authenticate(user=user)
    return client


def membership_of(user, org) -> OrganizationMembership:
    return OrganizationMembership.objects.get(user=user, organization=org)


# ── Organisation ─────────────────────────────────────────────────────────────


class TestOrganizationWrite:
    @pytest.mark.parametrize("role", ["resident_user", "staff_user"])
    def test_non_admin_member_cannot_update_org(self, request, org_with_members, role):
        user = request.getfixturevalue(role)

        resp = client_for(user).patch(
            f"{ORGS}{org_with_members.pk}/", {"name": "hacked"}, format="json"
        )

        assert resp.status_code == 403
        org_with_members.refresh_from_db()
        assert org_with_members.name == "Test Complex"

    def test_org_admin_can_rename_org(self, org_with_members, admin_user):
        resp = client_for(admin_user).patch(
            f"{ORGS}{org_with_members.pk}/", {"name": "ЖК Новий"}, format="json"
        )

        assert resp.status_code == 200
        org_with_members.refresh_from_db()
        assert org_with_members.name == "ЖК Новий"

    def test_org_admin_cannot_change_platform_fields(self, org_with_members, admin_user):
        before = (org_with_members.slug, org_with_members.features)

        client_for(admin_user).patch(
            f"{ORGS}{org_with_members.pk}/",
            {"is_active": False, "slug": "stolen", "features": {}},
            format="json",
        )

        org_with_members.refresh_from_db()
        assert org_with_members.is_active is True
        assert (org_with_members.slug, org_with_members.features) == before

    def test_superuser_can_deactivate_org(self, org, superadmin):
        resp = client_for(superadmin).patch(
            f"{ORGS}{org.pk}/", {"is_active": False}, format="json"
        )

        assert resp.status_code == 200
        org.refresh_from_db()
        assert org.is_active is False

    def test_only_superuser_can_delete_org(self, org_with_members, director_user, superadmin):
        url = f"{ORGS}{org_with_members.pk}/"

        assert client_for(director_user).delete(url).status_code == 403
        assert Organization.objects.filter(pk=org_with_members.pk).exists()
        assert client_for(superadmin).delete(url).status_code == 204
