"""Password guessing is limited per account, and normal use is not throttled.

The per-IP ``login`` scope alone is weak: DRF identifies a client by
``X-Forwarded-For``, which the client can change on every request.
"""
import pytest
from django.core.cache import cache
from rest_framework.test import APIClient
from rest_framework.throttling import SimpleRateThrottle

from apps.tests.factories import UserFactory
from config.settings import base

pytestmark = pytest.mark.django_db

LOGIN_URL = "/api/v1/auth/login/"


@pytest.fixture(autouse=True)
def low_account_rate(monkeypatch):
    monkeypatch.setattr(
        SimpleRateThrottle,
        "THROTTLE_RATES",
        {**SimpleRateThrottle.THROTTLE_RATES, "login_account": "3/hour"},
    )
    cache.clear()
    yield
    cache.clear()


def attempt(email, ip):
    return (
        APIClient()
        .post(
            LOGIN_URL,
            {"email": email, "password": "wrong"},
            format="json",
            HTTP_X_FORWARDED_FOR=ip,
        )
        .status_code
    )


def test_changing_ip_does_not_reset_the_limit():
    user = UserFactory()

    codes = [attempt(user.email, f"10.0.0.{i}") for i in range(4)]

    assert codes == [401, 401, 401, 429]


def test_letter_case_and_spaces_do_not_reset_the_limit():
    user = UserFactory()
    variants = [user.email, user.email.upper(), f" {user.email} ", user.email]

    codes = [attempt(email, "10.0.0.1") for email in variants]

    assert codes[-1] == 429


def test_other_accounts_are_not_affected():
    victim, other = UserFactory(), UserFactory()
    for i in range(4):
        attempt(victim.email, f"10.0.0.{i}")

    assert attempt(other.email, "10.0.0.1") == 401


@pytest.mark.parametrize("body", [{}, {"email": None}, {"email": ["a"]}, ["a"]])
def test_malformed_body_is_not_a_server_error(body):
    resp = APIClient().post(LOGIN_URL, body, format="json")

    assert resp.status_code in (400, 401)


def test_refresh_does_not_share_the_anonymous_quota():
    """A 429 on refresh logs the user out, and neighbours share one IP."""
    from apps.users.views import CustomTokenRefreshAPIView

    scopes = {t.__name__ for t in CustomTokenRefreshAPIView.throttle_classes}
    assert scopes == {"ScopedRateThrottle"}
    assert CustomTokenRefreshAPIView.throttle_scope == "token_refresh"


def test_production_rates_fit_daily_use():
    """The dashboard makes ~7 calls per visit; 500/day ran out by lunch."""
    rates = base.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]

    assert int(rates["user"].split("/")[0]) >= 5000
    assert int(rates["anon"].split("/")[0]) >= 1000
    assert {"login_account", "token_refresh"} <= set(rates)
