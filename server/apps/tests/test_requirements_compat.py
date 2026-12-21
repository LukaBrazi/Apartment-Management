"""The Celery worker must be able to talk to Redis with the installed versions.

``kombu`` was not pinned, so a fresh image pulled a release that refuses our
``redis`` client.  Nothing else noticed: the web service stayed healthy while
the worker died on start, taking e-mail and Telegram with it.
"""
from importlib.metadata import requires, version
from pathlib import Path

from packaging.requirements import Requirement

BASE = Path(__file__).resolve().parents[3] / "server" / "requirements" / "base.txt"


def test_installed_redis_client_suits_kombu():
    wanted = [Requirement(line) for line in requires("kombu") or []]
    redis = [
        r for r in wanted if r.name == "redis" and r.marker.evaluate({"extra": "redis"})
    ]

    assert redis
    assert all(r.specifier.contains(version("redis")) for r in redis), (
        f"kombu {version('kombu')} needs {redis}, installed redis {version('redis')}"
    )


def test_kombu_is_pinned_with_its_redis_extra():
    """The extra makes pip itself refuse an incompatible pair."""
    assert "kombu[redis]==" in BASE.read_text(encoding="utf-8")
