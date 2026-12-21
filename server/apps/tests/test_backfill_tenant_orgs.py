"""``backfill_tenant_orgs``: pin legacy rows to the organisation they belong to.

Strict scoping hides rows without an organisation, so data created before
the tenant-isolation fixes has to be healed before the app goes live.
"""
import datetime
from io import StringIO
from uuid import uuid4

import pytest
from django.core.management import CommandError, call_command

from apps.apartments.models import Building, Entrance, Unit
from apps.issues.models import Issue
from apps.news.models import News
from apps.organizations.models import Organization, OrganizationMembership, OrgRole
from apps.passes.models import VehiclePass
from apps.posts.models import Announcement, Post
from apps.reports.models import Report
from apps.tests.factories import (
    AdminUserFactory,
    AnnouncementFactory,
    BuildingFactory,
    EntranceFactory,
    IssueFactory,
    NewsFactory,
    ResidencyFactory,
    UnitFactory,
    UserFactory,
)

pytestmark = pytest.mark.django_db


def run(*args) -> str:
    out = StringIO()
    call_command("backfill_tenant_orgs", *args, stdout=out)
    return out.getvalue()


def make_org() -> Organization:
    slug = uuid4().hex[:8]
    return Organization.objects.create(name=slug, slug=slug)


def make_unit(org):
    building = BuildingFactory(organization=org)
    return UnitFactory(entrance=EntranceFactory(building=building))


def make_user(occupation="tenant", **kwargs):
    user = UserFactory(**kwargs)
    user.profile.occupation = occupation
    user.profile.save()
    return user


def unpin(instance):
    """Turn the row into a legacy one, bypassing ``save()``."""
    type(instance).objects.filter(pk=instance.pk).update(organization=None)
    return instance


def org_of(instance):
    return type(instance).objects.get(pk=instance.pk).organization


@pytest.fixture
def org():
    return make_org()


@pytest.fixture
def other_org():
    return make_org()


# ── Writing ──────────────────────────────────────────────────────────────────


def test_preview_by_default_writes_nothing(org):
    entrance = unpin(make_unit(org).entrance)

    output = run()

    assert "--apply" in output
    assert org_of(entrance) is None


def test_second_run_changes_nothing(org):
    ResidencyFactory(user=make_user(), unit=unpin(make_unit(org)), is_primary=True)
    run("--apply")
    before = OrganizationMembership.objects.count()

    run("--apply")

    assert OrganizationMembership.objects.count() == before


def test_existing_organization_is_never_overwritten(org, other_org):
    issue = IssueFactory(unit=make_unit(org), organization=other_org)

    run("--apply")

    assert org_of(issue) == other_org


# ── Location chain ───────────────────────────────────────────────────────────


def test_entrance_and_unit_follow_the_building(org):
    unit = unpin(make_unit(org))
    entrance = unpin(unit.entrance)

    run("--apply")

    assert (org_of(entrance), org_of(unit)) == (org, org)


def test_building_without_org_is_listed_not_guessed(org):
    building = BuildingFactory(organization=None, name="Сирота")

    assert "Сирота" in run("--apply")
    assert org_of(building) is None


def test_default_org_is_used_for_orphan_buildings_and_their_units(org):
    unit = make_unit(None)

    run("--apply", "--default-org", org.slug)

    assert org_of(unit.entrance.building) == org
    assert org_of(unit) == org


def test_unknown_default_org_is_an_error():
    with pytest.raises(CommandError, match="nope"):
        run("--default-org", "nope")


# ── Memberships ──────────────────────────────────────────────────────────────


def test_resident_joins_org_of_every_current_unit(org, other_org):
    user = make_user()
    ResidencyFactory(user=user, unit=make_unit(org), is_primary=True)
    ResidencyFactory(user=user, unit=make_unit(other_org), is_primary=False)

    run("--apply")

    memberships = user.organization_memberships.all()
    assert {m.organization for m in memberships} == {org, other_org}
    assert {m.role for m in memberships} == {OrgRole.RESIDENT}


def test_ended_residency_gives_no_access(org):
    user = make_user()
    ResidencyFactory(
        user=user,
        unit=make_unit(org),
        is_primary=True,
        end_date=datetime.date(2020, 1, 1),
    )

    run("--apply")

    assert not user.organization_memberships.exists()


def test_removed_member_is_not_let_back_in(org):
    user = make_user()
    ResidencyFactory(user=user, unit=make_unit(org), is_primary=True)
    OrganizationMembership.objects.create(user=user, organization=org, is_active=False)

    run("--apply", "--default-org", org.slug)

    assert not user.organization_memberships.filter(is_active=True).exists()


def test_user_without_evidence_is_listed_not_guessed(org):
    guard = make_user("guard", username="lonely_guard")

    assert "lonely_guard" in run("--apply")
    assert not guard.organization_memberships.exists()


@pytest.mark.parametrize(
    "occupation, is_staff, role",
    [
        ("tenant", False, OrgRole.RESIDENT),
        ("guard", False, OrgRole.STAFF),
        ("owner", True, OrgRole.ADMIN),
    ],
)
def test_default_org_gives_role_by_occupation(org, occupation, is_staff, role):
    user = make_user(occupation, is_staff=is_staff)

    run("--apply", "--default-org", org.slug)

    assert user.organization_memberships.get().role == role


def test_superusers_and_deactivated_accounts_are_skipped(org):
    AdminUserFactory()
    make_user(is_active=False)

    run("--apply", "--default-org", org.slug)

    assert not OrganizationMembership.objects.exists()


# ── Content ──────────────────────────────────────────────────────────────────


def test_content_follows_unit_or_building(org):
    unit = make_unit(org)
    user = make_user()
    rows = [
        unpin(IssueFactory(unit=unit, reported_by=user)),
        unpin(
            VehiclePass.objects.create(
                tenant=user, unit=unit, visit_date=datetime.date(2026, 1, 1)
            )
        ),
        unpin(AnnouncementFactory(building=unit.entrance.building)),
    ]

    run("--apply")

    assert [org_of(row) for row in rows] == [org] * 3


def test_content_follows_author_healed_in_the_same_run(org):
    user = make_user()
    ResidencyFactory(user=user, unit=make_unit(org), is_primary=True)
    rows = [
        unpin(Post.objects.create(author=user, title="p", body="b")),
        unpin(Report.objects.create(reported_by=user, title="r", description="d")),
        unpin(IssueFactory(unit=None, reported_by=user)),
    ]

    run("--apply")

    assert [org_of(row) for row in rows] == [org] * 3


def test_author_in_several_orgs_is_ambiguous(org, other_org):
    user = make_user()
    for o in (org, other_org):
        OrganizationMembership.objects.create(user=user, organization=o)
    post = unpin(Post.objects.create(author=user, title="Чий я", body="b"))

    assert "Чий я" in run("--apply")
    assert org_of(post) is None


def test_staff_news_is_pinned_but_platform_news_stays_global(org):
    staff = make_user("owner", is_staff=True)
    OrganizationMembership.objects.create(
        user=staff, organization=org, role=OrgRole.ADMIN
    )
    staff_news = NewsFactory(author=staff, organization=None)
    platform_news = NewsFactory(author=AdminUserFactory(), organization=None)

    run("--apply")

    assert org_of(staff_news) == org
    assert org_of(platform_news) is None
