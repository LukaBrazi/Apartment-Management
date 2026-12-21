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


# ── Memberships ──────────────────────────────────────────────────────────────


class TestMembershipRoles:
    def _patch(self, actor, target, org, **body):
        membership = membership_of(target, org)
        return client_for(actor).patch(
            f"{MEMBERSHIPS}{membership.pk}/", body, format="json"
        )

    def test_admin_cannot_raise_own_role(self, org_with_members, admin_user):
        resp = self._patch(admin_user, admin_user, org_with_members, role="director")

        assert resp.status_code == 403
        assert membership_of(admin_user, org_with_members).role == OrgRole.ADMIN

    def test_admin_cannot_demote_director(
        self, org_with_members, admin_user, director_user
    ):
        resp = self._patch(admin_user, director_user, org_with_members, role="resident")

        assert resp.status_code == 403
        assert membership_of(director_user, org_with_members).role == OrgRole.DIRECTOR

    def test_admin_cannot_promote_to_admin(
        self, org_with_members, admin_user, resident_user
    ):
        resp = self._patch(admin_user, resident_user, org_with_members, role="admin")

        assert resp.status_code == 403

    def test_admin_can_promote_resident_to_staff(
        self, org_with_members, admin_user, resident_user
    ):
        resp = self._patch(admin_user, resident_user, org_with_members, role="staff")

        assert resp.status_code == 200
        assert membership_of(resident_user, org_with_members).role == OrgRole.STAFF

    def test_director_can_promote_to_admin(
        self, org_with_members, director_user, staff_user
    ):
        resp = self._patch(director_user, staff_user, org_with_members, role="admin")

        assert resp.status_code == 200

    def test_admin_cannot_remove_director(
        self, org_with_members, admin_user, director_user
    ):
        membership = membership_of(director_user, org_with_members)

        resp = client_for(admin_user).delete(f"{MEMBERSHIPS}{membership.pk}/")

        assert resp.status_code == 403
        membership.refresh_from_db()
        assert membership.is_active is True

    def test_admin_can_leave_org(self, org_with_members, admin_user):
        membership = membership_of(admin_user, org_with_members)

        resp = client_for(admin_user).delete(f"{MEMBERSHIPS}{membership.pk}/")

        assert resp.status_code == 204

    def test_deactivated_admin_loses_access(
        self, org_with_members, admin_user, resident_user
    ):
        OrganizationMembership.objects.filter(user=admin_user).update(is_active=False)

        resp = self._patch(admin_user, resident_user, org_with_members, role="staff")

        assert resp.status_code == 404


class TestAddMember:
    def _add(self, actor, org, user, role=OrgRole.RESIDENT):
        return client_for(actor).post(
            f"{ORGS}{org.pk}/members/",
            {"user_email": user.email, "role": role},
            format="json",
        )

    @pytest.fixture
    def newcomer(self, django_user_model):
        return django_user_model.objects.create_user(
            email="new@test.com", username="newcomer", password="testpass123",
            first_name="New", last_name="Comer",
        )

    @pytest.fixture
    def foreign_user(self, newcomer):
        other = Organization.objects.create(name="Other", slug="other")
        OrganizationMembership.objects.create(user=newcomer, organization=other)
        return newcomer

    def test_admin_can_add_user_without_org(self, org_with_members, admin_user, newcomer):
        assert self._add(admin_user, org_with_members, newcomer).status_code == 201

    def test_admin_cannot_add_member_of_another_org(
        self, org_with_members, admin_user, foreign_user
    ):
        """Membership grants the org's staff write access to the global
        profile, so a foreign ЖК must not be able to help itself."""
        resp = self._add(admin_user, org_with_members, foreign_user)

        assert resp.status_code == 400
        assert not org_with_members.memberships.filter(user=foreign_user).exists()

    def test_superuser_can_add_member_of_another_org(
        self, org_with_members, superadmin, foreign_user
    ):
        assert self._add(superadmin, org_with_members, foreign_user).status_code == 201

    @pytest.mark.parametrize("role", ["admin", "director", "super_admin"])
    def test_admin_cannot_add_member_with_role_not_below_own(
        self, org_with_members, admin_user, newcomer, role
    ):
        resp = self._add(admin_user, org_with_members, newcomer, role)

        assert resp.status_code == 403


class TestMembershipBackdoors:
    """The generic memberships endpoint must not bypass ``members/``."""

    @pytest.fixture
    def other_org(self):
        return Organization.objects.create(name="Other", slug="other")

    def test_admin_cannot_create_membership_directly(
        self, org_with_members, other_org, admin_user, resident_user
    ):
        for user, org in ((admin_user, other_org), (resident_user, other_org)):
            client_for(admin_user).post(
                MEMBERSHIPS,
                {"user": user.pk, "organization": org.pk, "role": "director"},
                format="json",
            )

        assert not other_org.memberships.exists()

    def test_resident_cannot_create_membership_directly(self, other_org, resident_user):
        resp = client_for(resident_user).post(
            MEMBERSHIPS,
            {"user": resident_user.pk, "organization": other_org.pk, "role": "director"},
            format="json",
        )

        assert resp.status_code in (403, 405)
        assert not other_org.memberships.exists()

    def test_patch_cannot_move_membership(
        self, org_with_members, other_org, admin_user, resident_user, staff_user
    ):
        membership = membership_of(resident_user, org_with_members)

        client_for(admin_user).patch(
            f"{MEMBERSHIPS}{membership.pk}/",
            {"organization": other_org.pk, "user": staff_user.pk},
            format="json",
        )

        membership.refresh_from_db()
        assert membership.organization == org_with_members
        assert membership.user == resident_user


def test_adding_existing_member_says_so(org_with_members, admin_user, resident_user):
    resp = client_for(admin_user).post(
        f"{ORGS}{org_with_members.pk}/members/",
        {"user_email": resident_user.email, "role": "resident"},
        format="json",
    )

    assert resp.status_code == 400
    assert "already a member of this organization" in str(resp.json())


class TestMemberListPrivacy:
    def _members(self, user, org):
        return client_for(user).get(f"{ORGS}{org.pk}/members/")

    @pytest.mark.parametrize("role", ["resident_user", "staff_user"])
    def test_ordinary_members_cannot_list_emails(self, request, org_with_members, role):
        resp = self._members(request.getfixturevalue(role), org_with_members)

        assert resp.status_code == 403

    def test_admin_can_list_members(self, org_with_members, admin_user):
        assert self._members(admin_user, org_with_members).status_code == 200

    def test_deactivated_admin_has_no_access(self, org_with_members, admin_user):
        OrganizationMembership.objects.filter(user=admin_user).update(is_active=False)
        client = client_for(admin_user)
        url = f"{ORGS}{org_with_members.pk}/"

        assert client.get(f"{url}members/").status_code in (403, 404)
        assert client.post(f"{url}members/", {}, format="json").status_code in (403, 404)
        assert client.patch(url, {"name": "x"}, format="json").status_code in (403, 404)
