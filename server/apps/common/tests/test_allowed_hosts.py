"""Railway probes the web service with its own ``Host`` header."""
from pathlib import Path

SETTINGS = Path(__file__).resolve().parents[3] / "config" / "settings"


def test_production_accepts_the_railway_healthcheck_host():
    text = (SETTINGS / "production.py").read_text(encoding="utf-8")

    assert '"healthcheck.railway.app"' in text


def test_docs_do_not_suggest_a_wildcard_django_ignores():
    """Django matches ``.example.com``; ``*.example.com`` matches nothing."""
    docs = SETTINGS.parents[2] / "docs" / "RAILWAY_SETUP.md"
    lines = docs.read_text(encoding="utf-8").splitlines()

    assert not [x for x in lines if "ALLOWED_HOSTS" in x and "*." in x]
