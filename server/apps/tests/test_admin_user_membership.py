"""Users created or moved by staff must end up inside the right organisation.

Without an ``OrganizationMembership`` strict scoping hides the user from
the admin who created them, and hides the user's own issues from the user.
"""
from uuid import uuid4

import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from apps.organizations.models import Organization, OrganizationMembership, OrgRole
from apps.tests.factories import (
    AdminUserFactory,
    BuildingFactory,
    EntranceFactory,
    ResidencyFactory,
    UnitFactory,
    UserFactory,
)

pytestmark = pytest.mark.django_db

User = get_user_model()
CREATE_URL = "/api/v1/profiles/admin/create-user/"


def make_org() -> Organization:
    suffix = uuid4().hex[:8]
    return Organization.objects.create(name=suffix, slug=suffix)


def make_unit(org):
    building = BuildingFactory(organization=org)
    return UnitFactory(entrance=EntranceFactory(building=building))


def client_for(user) -> APIClient:
    client = APIClient()
    client.force_authenticate(user=user)
    return client


@pytest.fixture
def org():
    return make_org()


@pytest.fixture
def other_org():
    return make_org()


@pytest.fixture
def staff(org):
    user = UserFactory(is_staff=True)
    OrganizationMembership.objects.create(
        user=user, organization=org, role=OrgRole.ADMIN
    )
    return user


def create(actor, **overrides):
    payload = {
        "email": "new@test.com",
        "username": "newbie",
        "first_name": "Нова",
        "last_name": "Людина",
        "password": "StrongPass1!",
        "occupation": "tenant",
        **overrides,
    }
    return client_for(actor).post(CREATE_URL, payload, format="json")


class TestCreate:
    @pytest.mark.parametrize(
        "occupation, role",
        [
            ("tenant", OrgRole.RESIDENT),
            ("owner", OrgRole.RESIDENT),
            ("plumber", OrgRole.STAFF),
            ("guard", OrgRole.STAFF),
        ],
    )
    def test_user_joins_callers_org(self, staff, org, occupation, role):
        assert create(staff, occupation=occupation).status_code == 201

        membership = OrganizationMembership.objects.get(user__username="newbie")
        assert (membership.organization, membership.role) == (org, role)
        assert membership.invited_by == staff

    def test_created_user_is_visible_to_the_admin(self, staff):
        create(staff)

        resp = client_for(staff).get("/api/v1/profiles/admin/all/?page_size=100")
        usernames = [p["username"] for p in resp.json()["profiles"]["results"]]
        assert "newbie" in usernames

    def test_created_tenant_sees_own_issue(self, staff, org):
        create(staff, unit_id=str(make_unit(org).id))
        tenant = client_for(User.objects.get(username="newbie"))

        tenant.post(
            "/api/v1/issues/create/", {"title": "Кран", "description": "d"}, format="json"
        )

        results = tenant.get("/api/v1/issues/my-issues/").json()["my_issues"]["results"]
        assert [i["title"] for i in results] == ["Кран"]

    def test_superuser_creates_user_in_org_of_the_unit(self, org, other_org):
        create(AdminUserFactory(), unit_id=str(make_unit(other_org).id))

        membership = OrganizationMembership.objects.get(user__username="newbie")
        assert membership.organization == other_org

    def test_unit_of_another_org_is_rejected(self, staff, other_org):
        resp = create(staff, unit_id=str(make_unit(other_org).id))

        assert resp.status_code == 400
        assert not User.objects.filter(username="newbie").exists()

    def test_unknown_unit_is_rejected(self, staff):
        assert create(staff, unit_id=str(uuid4())).status_code == 400


class TestMoveToAnotherUnit:
    @pytest.fixture
    def tenant(self, org):
        user = UserFactory()
        OrganizationMembership.objects.create(user=user, organization=org)
        ResidencyFactory(user=user, unit=make_unit(org), is_primary=True)
        return user

    def _move(self, actor, tenant, unit_id):
        return client_for(actor).patch(
            f"/api/v1/profiles/admin/{tenant.profile.slug}/update/",
            {"unit_id": str(unit_id)},
            format="json",
        )

    def test_staff_can_move_tenant_within_org(self, staff, tenant, org):
        unit = make_unit(org)

        assert self._move(staff, tenant, unit.id).status_code == 200
        assert tenant.residencies.get(is_primary=True).unit == unit

    def test_staff_cannot_move_tenant_to_unit_of_another_org(
        self, staff, tenant, other_org
    ):
        before = tenant.residencies.get(is_primary=True).unit

        resp = self._move(staff, tenant, make_unit(other_org).id)

        assert resp.status_code == 400
        assert tenant.residencies.get(is_primary=True).unit == before

    def test_superuser_move_to_another_org_adds_membership(self, tenant, other_org):
        resp = self._move(AdminUserFactory(), tenant, make_unit(other_org).id)

        assert resp.status_code == 200
        assert tenant.organization_memberships.filter(
            organization=other_org, is_active=True
        ).exists()


def test_superuser_with_several_orgs_does_not_guess(org, other_org):
    """Membership opens the profile to that org's staff, so never pick
    an arbitrary ЖК when the superuser gave no unit."""
    assert create(AdminUserFactory(), occupation="guard").status_code == 201

    assert not OrganizationMembership.objects.filter(user__username="newbie").exists()


def test_superuser_with_single_org_uses_it(org):
    # organizations/0004 seeds a demo organisation.
    Organization.objects.exclude(pk=org.pk).delete()

    create(AdminUserFactory(), occupation="guard")

    membership = OrganizationMembership.objects.get(user__username="newbie")
    assert membership.organization == org
