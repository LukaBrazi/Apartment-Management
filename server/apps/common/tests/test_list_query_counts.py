"""The number of queries must not grow with the number of rows."""
import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient

from apps.news.models import News, NewsCategory
from apps.organizations.models import Organization, OrganizationMembership
from apps.posts.models import Post, Reply
from apps.ratings.models import Rating
from apps.tests.factories import (
    BuildingFactory,
    EntranceFactory,
    ResidencyFactory,
    UnitFactory,
    UserFactory,
)

pytestmark = pytest.mark.django_db


@pytest.fixture
def org():
    return Organization.objects.create(name="ЖК", slug="zhk-queries")


@pytest.fixture
def client(org):
    user = UserFactory(is_staff=True)
    OrganizationMembership.objects.create(user=user, organization=org, role="admin")
    api = APIClient()
    api.force_authenticate(user)
    return api


def member(org, occupation):
    user = UserFactory()
    user.profile.occupation = occupation
    user.profile.save()
    OrganizationMembership.objects.create(user=user, organization=org)
    building = BuildingFactory(organization=org)
    unit = UnitFactory(entrance=EntranceFactory(building=building))
    ResidencyFactory(user=user, unit=unit, is_primary=True)
    user.profile.buildings.add(building)
    return user


def add_rows(org):
    for occupation in ("tenant", "mason"):
        user = member(org, occupation)
        category = NewsCategory.objects.create(
            name=f"c{user.pk}", slug=f"c{user.pk}"
        )
        news = News.objects.create(
            title=f"n{user.pk}",
            body="b",
            author=user,
            organization=org,
            category=category,
            is_published=True,
        )
        news.tags.add(f"t{user.pk}", "спільний")
        if occupation != "tenant":
            continue  # only residents and staff may write posts
        post = Post.objects.create(
            title=f"p{user.pk}", body="b", author=user, organization=org
        )
        post.tags.add("спільний")
        Reply.objects.create(post=post, author=user, body="r")


def count(client, path):
    with CaptureQueriesContext(connection) as queries:
        response = client.get(f"/api/v1/{path}")
    assert response.status_code == 200
    return len(queries)


@pytest.mark.parametrize(
    "path",
    [
        "profiles/all/",
        "profiles/non-tenant-profiles/",
        "profiles/admin/all/",
        "news/",
        "news/admin/",
        "posts/all/",
        "posts/top-posts/",
        "posts/tags/{tag}/",
    ],
)
def test_query_count_is_constant(client, org, path):
    from taggit.models import Tag

    add_rows(org)
    path = path.format(tag=Tag.objects.get(name="спільний").slug)
    count(client, path)  # warm the content type cache
    before = count(client, path)
    for _ in range(3):
        add_rows(org)

    assert count(client, path) == before


def test_profile_values_survive_the_prefetch(client, org):
    user = member(org, "mason")
    for stars in (5, 4):
        Rating.objects.create(
            rated_user=user, rating_user=UserFactory(), rating=stars, comment="x"
        )
    unit = user.residencies.get().unit

    response = client.get("/api/v1/profiles/non-tenant-profiles/")
    row = response.json()["non_tenant_profiles"]["results"][0]

    assert row["average_rating"] == 4.5
    assert row["unit_number"] == unit.number
    assert row["building_name"] == unit.entrance.building.name
    assert [b["name"] for b in row["managed_buildings"]] == [
        unit.entrance.building.name
    ]


def test_post_flags_belong_to_the_caller(client, org):
    add_rows(org)
    post = Post.objects.first()
    post.bookmarked_by.add(client.handler._force_user)
    post.upvoted_by.add(UserFactory())

    rows = client.get("/api/v1/posts/all/").data["results"]
    row = next(r for r in rows if r["id"] == str(post.id))

    assert row["is_bookmarked"] is True
    assert row["is_upvoted"] is False
    assert row["replies_count"] == 1
