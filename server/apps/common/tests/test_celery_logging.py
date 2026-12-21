"""Worker and beat logs must reach the console.

Celery replaces the logging setup and redirects ``stderr`` on start.  With our
handlers in place that swallowed every line, failures included.  Connecting to
``setup_logging`` is Celery's switch for "the project configures logging".
"""
from unittest import mock

from celery.signals import setup_logging
from django.conf import settings

from config.celery_app import app


def test_celery_leaves_logging_to_django_settings():
    with mock.patch("logging.config.dictConfig") as configure:
        responses = setup_logging.send(
            sender=None, loglevel=20, logfile=None, format="", colorize=False
        )

    assert app.main == "skandi_apartments"
    assert responses, "Celery will hijack the root logger and stderr"
    configure.assert_called_once_with(settings.LOGGING)
