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


def per_minute(rate):
    number, period = rate.split("/")
    return int(number) / {"m": 1, "h": 60, "d": 1440}[period[0]]


def test_production_rates_fit_daily_use():
    """The dashboard makes ~7 calls per visit; 500/day ran out by lunch."""
    rates = base.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]

    assert int(rates["user"].split("/")[0]) >= 5000
    assert {"login_account", "token_refresh", "password_reset_account"} <= set(rates)


def test_ip_limits_survive_everyone_sharing_one_address():
    """Behind the Next.js proxy Django may see one address for all users."""
    rates = base.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]

    assert per_minute(rates["anon"]) >= 300
    assert per_minute(rates["login"]) >= 60
    assert per_minute(rates["token_refresh"]) >= 300
    assert per_minute(rates["password_reset"]) >= 0.5


def test_password_reset_is_limited_per_account(monkeypatch):
    monkeypatch.setattr(
        SimpleRateThrottle,
        "THROTTLE_RATES",
        {**SimpleRateThrottle.THROTTLE_RATES, "password_reset_account": "2/hour"},
    )
    user, other = UserFactory(), UserFactory()

    def ask(email, ip):
        return (
            APIClient()
            .post(
                "/api/v1/auth/users/reset_password/",
                {"email": email},
                format="json",
                HTTP_X_FORWARDED_FOR=ip,
            )
            .status_code
        )

    codes = [ask(user.email, f"10.0.0.{i}") for i in range(3)]

    assert codes[-1] == 429 and 429 not in codes[:2]
    assert ask(other.email, "10.0.0.1") != 429


def test_reset_confirmation_does_not_share_one_account_bucket(monkeypatch):
    """Its body has no e-mail; one common bucket would block everybody."""
    monkeypatch.setattr(
        SimpleRateThrottle,
        "THROTTLE_RATES",
        {**SimpleRateThrottle.THROTTLE_RATES, "password_reset_account": "2/hour"},
    )
    body = {"uid": "x", "token": "y", "new_password": "z", "re_new_password": "z"}

    codes = [
        APIClient()
        .post("/api/v1/auth/users/reset_password_confirm/", body, format="json")
        .status_code
        for _ in range(5)
    ]

    assert 429 not in codes
