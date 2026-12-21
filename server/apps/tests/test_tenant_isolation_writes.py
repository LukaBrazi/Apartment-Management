"""Cross-org isolation for write endpoints and staff-only views.

``test_cross_org_isolation.py`` covers the read endpoints.  This suite
covers what the December 2026 review found open: staff of organisation A
acting on rows that belong to organisation B.
"""
from __future__ import annotations

from uuid import uuid4

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.issues.models import Issue
from apps.news.models import News
from apps.organizations.models import Organization, OrganizationMembership, OrgRole
from apps.passes.models import VehiclePass
from apps.posts.models import Announcement, Post
from apps.tests.factories import (
    AdminUserFactory,
    AnnouncementFactory,
    BuildingFactory,
    EntranceFactory,
    IssueFactory,
    NewsFactory,
    UnitFactory,
    UserFactory,
)

pytestmark = pytest.mark.django_db

API = "/api/v1"


# ── Helpers ──────────────────────────────────────────────────────────────────


def make_org() -> Organization:
    suffix = uuid4().hex[:8]
    return Organization.objects.create(name=f"Org {suffix}", slug=f"org-{suffix}")


def make_member(org, role=OrgRole.RESIDENT, *, is_staff=False, occupation="tenant"):
    user = UserFactory(is_staff=is_staff)
    user.profile.occupation = occupation
    user.profile.save()
    OrganizationMembership.objects.create(user=user, organization=org, role=role)
    return user


def make_unit(org):
    building = BuildingFactory(organization=org)
    return UnitFactory(entrance=EntranceFactory(building=building))


def client_for(user) -> APIClient:
    client = APIClient()
    client.force_authenticate(user=user)
    return client


@pytest.fixture
def org_a():
    return make_org()


@pytest.fixture
def org_b():
    return make_org()


@pytest.fixture
def staff_a(org_a):
    return make_member(org_a, OrgRole.ADMIN, is_staff=True, occupation="owner")


@pytest.fixture
def guard_a(org_a):
    return make_member(org_a, OrgRole.STAFF, occupation="guard")


@pytest.fixture
def tenant_b(org_b):
    return make_member(org_b)


@pytest.fixture
def issue_a(org_a):
    return IssueFactory(unit=make_unit(org_a), organization=org_a)


@pytest.fixture
def issue_b(org_b, tenant_b):
    return IssueFactory(unit=make_unit(org_b), organization=org_b, reported_by=tenant_b)


# ── Issues: admin update ─────────────────────────────────────────────────────


class TestIssueAdminUpdate:
    def _patch(self, user, issue, **body):
        return client_for(user).patch(
            f"{API}/issues/admin/update/{issue.id}/", body, format="json"
        )

    def test_staff_cannot_update_issue_of_another_org(self, staff_a, issue_b):
        resp = self._patch(staff_a, issue_b, status="rejected")

        assert resp.status_code == 404
        issue_b.refresh_from_db()
        assert issue_b.status == "reported"

    def test_staff_can_update_issue_of_own_org(self, staff_a, issue_a):
        resp = self._patch(staff_a, issue_a, status="accepted")

        assert resp.status_code == 200
        issue_a.refresh_from_db()
        assert issue_a.status == "accepted"

    def test_guard_has_no_write_access(self, guard_a, issue_a):
        resp = self._patch(guard_a, issue_a, status="rejected")

        assert resp.status_code == 403
        issue_a.refresh_from_db()
        assert issue_a.status == "reported"

    def test_cannot_assign_worker_from_another_org(self, staff_a, issue_a, org_b):
        worker_b = make_member(org_b, OrgRole.STAFF, occupation="plumber")

        resp = self._patch(staff_a, issue_a, assigned_to_username=worker_b.username)

        assert resp.status_code == 400
        issue_a.refresh_from_db()
        assert issue_a.assigned_to is None

    def test_can_assign_worker_from_same_org(self, staff_a, issue_a, org_a):
        worker_a = make_member(org_a, OrgRole.STAFF, occupation="plumber")

        resp = self._patch(staff_a, issue_a, assigned_to_username=worker_a.username)

        assert resp.status_code == 200
        issue_a.refresh_from_db()
        assert issue_a.assigned_to == worker_a


# ── Issues: reviews ──────────────────────────────────────────────────────────


class TestIssueReviews:
    def test_staff_cannot_read_reviews_of_another_org(self, staff_a, issue_b):
        resp = client_for(staff_a).get(f"{API}/issues/{issue_b.id}/reviews/")

        assert resp.status_code == 403

    def test_staff_can_read_reviews_of_own_org(self, staff_a, issue_a):
        resp = client_for(staff_a).get(f"{API}/issues/{issue_a.id}/reviews/")

        assert resp.status_code == 200


# ── Issues: create for an explicit unit ──────────────────────────────────────


class TestIssueCreateForUnit:
    def _post(self, user, unit):
        return client_for(user).post(
            f"{API}/issues/create/unit/{unit.id}/",
            {"title": "Протікає кран", "description": "Кухня"},
            format="json",
        )

    def test_staff_cannot_create_issue_on_unit_of_another_org(self, staff_a, org_b):
        resp = self._post(staff_a, make_unit(org_b))

        assert resp.status_code == 403
        assert not Issue.objects.exists()

    def test_issue_belongs_to_org_of_the_unit(self, org_a, org_b):
        """A dispatcher of two ЖК must not file B's issue under A."""
        staff_ab = make_member(org_a, OrgRole.ADMIN, is_staff=True, occupation="owner")
        OrganizationMembership.objects.create(
            user=staff_ab, organization=org_b, role=OrgRole.ADMIN
        )

        for org in (org_a, org_b):
            unit = make_unit(org)
            assert self._post(staff_ab, unit).status_code == 201
            assert Issue.objects.get(unit=unit).organization == org


# ── Issues: status update by the assignee ────────────────────────────────────


class TestIssueStatusUpdate:
    @pytest.fixture
    def worker(self, org_a):
        return make_member(org_a, OrgRole.STAFF, occupation="plumber")

    @pytest.fixture
    def issue(self, issue_a, worker):
        issue_a.assigned_to = worker
        issue_a.save()
        return issue_a

    def _patch(self, user, issue, **body):
        return client_for(user).patch(
            f"{API}/issues/update/{issue.id}/", body, format="json"
        )

    def test_worker_cannot_skip_steps(self, worker, issue):
        resp = self._patch(worker, issue, status="done")

        assert resp.status_code == 400
        issue.refresh_from_db()
        assert issue.status == "reported"

    def test_worker_can_walk_the_whole_flow(self, worker, issue):
        for step in ("accepted", "in_progress", "done"):
            assert self._patch(worker, issue, status=step).status_code == 200

        issue.refresh_from_db()
        assert issue.status == "done"
        assert issue.resolved_on is not None

    def test_resubmitting_current_status_is_allowed(self, worker, issue):
        assert self._patch(worker, issue, status="reported").status_code == 200

    def test_worker_cannot_rewrite_the_report(self, worker, issue):
        title, description = issue.title, issue.description

        self._patch(worker, issue, status="accepted", title="X", description="Y")

        issue.refresh_from_db()
        assert (issue.title, issue.description) == (title, description)


# ── News: admin endpoints ────────────────────────────────────────────────────


class TestNewsAdmin:
    url = f"{API}/news/admin/"
    payload = {"title": "Нова", "excerpt": "e", "body": "b", "is_published": True}

    def _titles(self, user):
        return {n["title"] for n in client_for(user).get(self.url).data["news"]}

    def test_staff_lists_only_own_org_news(self, staff_a, org_a, org_b):
        NewsFactory(title="mine", organization=org_a)
        NewsFactory(title="draft of B", organization=org_b)

        assert self._titles(staff_a) == {"mine"}

    @pytest.mark.parametrize("method", ["get", "patch", "delete"])
    def test_staff_cannot_touch_news_of_another_org(self, staff_a, org_b, method):
        news = NewsFactory(title="B", organization=org_b)

        resp = getattr(client_for(staff_a), method)(
            f"{self.url}{news.slug}/", {"title": "hacked"}, format="json"
        )

        assert resp.status_code == 404
        news.refresh_from_db()
        assert news.title == "B"

    def test_created_news_belongs_to_callers_org(self, staff_a, org_a):
        resp = client_for(staff_a).post(self.url, self.payload, format="json")

        assert resp.status_code == 201
        assert News.objects.get().organization == org_a

    def test_staff_cannot_create_news_for_another_org(self, staff_a, org_b):
        resp = client_for(staff_a).post(
            self.url, {**self.payload, "organization": str(org_b.id)}, format="json"
        )

        assert resp.status_code == 400
        assert not News.objects.exists()

    @pytest.mark.parametrize("target", ["org_b", None])
    def test_staff_cannot_move_news_out_of_own_org(self, request, staff_a, org_a, target):
        news = NewsFactory(organization=org_a)
        value = str(request.getfixturevalue(target).id) if target else None

        resp = client_for(staff_a).patch(
            f"{self.url}{news.slug}/", {"organization": value}, format="json"
        )

        assert resp.status_code == 400
        news.refresh_from_db()
        assert news.organization == org_a

    def test_superuser_can_publish_global_news(self):
        resp = client_for(AdminUserFactory()).post(self.url, self.payload, format="json")

        assert resp.status_code == 201
        assert News.objects.get().organization is None


# ── Announcements ────────────────────────────────────────────────────────────


class TestAnnouncements:
    admin_url = f"{API}/posts/announcements/admin/"

    @pytest.fixture
    def announcement_a(self, org_a):
        return AnnouncementFactory(
            building=BuildingFactory(organization=org_a), title="A"
        )

    @pytest.fixture
    def announcement_b(self, org_b):
        return AnnouncementFactory(
            building=BuildingFactory(organization=org_b), title="B"
        )

    @pytest.mark.parametrize("path", ["", "admin/"])
    def test_staff_lists_only_own_org(
        self, staff_a, announcement_a, announcement_b, path
    ):
        resp = client_for(staff_a).get(f"{API}/posts/announcements/{path}")

        assert [a["title"] for a in resp.data["results"]] == ["A"]

    @pytest.mark.parametrize("method", ["get", "patch", "delete"])
    def test_staff_cannot_touch_announcement_of_another_org(
        self, staff_a, announcement_b, method
    ):
        resp = getattr(client_for(staff_a), method)(
            f"{self.admin_url}{announcement_b.id}/", {"title": "hacked"}, format="json"
        )

        assert resp.status_code == 404
        announcement_b.refresh_from_db()
        assert announcement_b.title == "B"

    def test_staff_cannot_announce_in_building_of_another_org(self, staff_a, org_b):
        building = BuildingFactory(organization=org_b)

        resp = client_for(staff_a).post(
            self.admin_url,
            {"building": str(building.id), "title": "t", "body": "b"},
            format="json",
        )

        assert resp.status_code == 400
        assert not Announcement.objects.exists()

    def test_staff_cannot_move_announcement_to_another_org(
        self, staff_a, announcement_a, org_b
    ):
        building = BuildingFactory(organization=org_b)

        resp = client_for(staff_a).patch(
            f"{self.admin_url}{announcement_a.id}/",
            {"building": str(building.id)},
            format="json",
        )

        assert resp.status_code == 400

    def test_staff_sees_org_wide_announcement_of_own_org_only(
        self, staff_a, org_a, org_b
    ):
        """``building`` is empty when the notice is for the whole ЖК."""
        for org, title in ((org_a, "all of A"), (org_b, "all of B")):
            Announcement.objects.create(organization=org, title=title, body="b")

        resp = client_for(staff_a).get(self.admin_url)

        assert [a["title"] for a in resp.data["results"]] == ["all of A"]

    def test_announcement_takes_org_from_building(self, staff_a, org_a):
        building = BuildingFactory(organization=org_a)

        client_for(staff_a).post(
            self.admin_url,
            {"building": str(building.id), "title": "t", "body": "b"},
            format="json",
        )

        assert Announcement.objects.get().organization == org_a


# ── Vehicle passes ───────────────────────────────────────────────────────────


class TestClosePass:
    def _pass(self, org, tenant):
        return VehiclePass.objects.create(
            tenant=tenant, organization=org, visit_date=timezone.localdate()
        )

    def test_guard_cannot_close_pass_of_another_org(self, guard_a, org_b, tenant_b):
        vehicle_pass = self._pass(org_b, tenant_b)

        resp = client_for(guard_a).post(f"{API}/passes/{vehicle_pass.id}/close/")

        assert resp.status_code == 404
        vehicle_pass.refresh_from_db()
        assert vehicle_pass.status == VehiclePass.Status.PENDING

    def test_guard_can_close_pass_of_own_org(self, guard_a, org_a):
        vehicle_pass = self._pass(org_a, make_member(org_a))

        resp = client_for(guard_a).post(f"{API}/passes/{vehicle_pass.id}/close/")

        assert resp.status_code == 200


# ── Popular tags ─────────────────────────────────────────────────────────────


def test_popular_tags_ignore_tagged_news(org_a, org_b):
    """Tags are generic: a News and a Post may share the same ``object_id``."""
    user = make_member(org_a)
    post = Post.objects.create(author=user, title="p", body="b", organization=org_a)
    post.tags.add("post-tag")
    news = NewsFactory(pk=post.pk, organization=org_b)
    news.tags.add("news-of-b")

    resp = client_for(user).get(f"{API}/posts/popular-tags/")

    tags = resp.json()["popular_tags"]["results"]
    assert [(t["name"], t["post_count"]) for t in tags] == [("post-tag", 1)]


# ── Reports and ratings ──────────────────────────────────────────────────────


class TestReportsAndRatings:
    def _report(self, reporter, target):
        return client_for(reporter).post(
            f"{API}/reports/create/",
            {
                "title": "Скарга",
                "description": "d",
                "reported_person_name": "Хтось",
                "reported_user_username": target.username,
            },
            format="json",
        )

    def _rate(self, rater, target):
        return client_for(rater).post(
            f"{API}/ratings/create/",
            {"rated_user_username": target.username, "rating": 1, "comment": "c"},
            format="json",
        )

    @pytest.mark.parametrize("target", ["tenant_b", "superuser"])
    def test_reports_cannot_deactivate_account_outside_own_org(
        self, request, org_a, target
    ):
        """Five reports switch an account off, so an outsider must not count."""
        target = (
            AdminUserFactory()
            if target == "superuser"
            else request.getfixturevalue(target)
        )
        reporter = make_member(org_a)

        for _ in range(5):
            assert self._report(reporter, target).status_code == 201

        target.refresh_from_db()
        assert target.is_active is True
        assert target.profile.report_count == 0

    def test_report_links_user_of_own_org(self, org_a):
        target = make_member(org_a)

        self._report(make_member(org_a), target)

        target.profile.refresh_from_db()
        assert target.profile.report_count == 1

    def test_tenant_cannot_rate_worker_of_another_org(self, org_a, org_b):
        worker_b = make_member(org_b, OrgRole.STAFF, occupation="plumber")

        assert self._rate(make_member(org_a), worker_b).status_code == 404
        assert not worker_b.received_ratings.exists()

    def test_tenant_can_rate_worker_of_own_org(self, org_a):
        worker_a = make_member(org_a, OrgRole.STAFF, occupation="plumber")

        assert self._rate(make_member(org_a), worker_a).status_code == 201
