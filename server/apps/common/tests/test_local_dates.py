"""Business dates follow Kyiv, not UTC.

``timezone.now().date()`` is still "yesterday" for the first two or three
hours of a Kyiv day, so trials and invoices were a day off at night.
"""
import datetime as dt
import re
from pathlib import Path
from unittest import mock

import pytest

from apps.issues.models import Issue
from apps.tests.factories import IssueFactory

APPS = Path(__file__).resolve().parents[2]
JUST_AFTER_MIDNIGHT = dt.datetime(2026, 7, 1, 21, 30, tzinfo=dt.timezone.utc)


@pytest.mark.django_db
def test_issue_closed_just_after_midnight_gets_the_kyiv_date():
    issue = IssueFactory(status=Issue.IssueStatus.IN_PROGRESS)

    with mock.patch("django.utils.timezone.now", return_value=JUST_AFTER_MIDNIGHT):
        issue.transition_to("done")

    issue.refresh_from_db()
    assert issue.resolved_on == dt.date(2026, 7, 2)


def test_no_code_takes_a_date_from_utc():
    offenders = [
        str(path.relative_to(APPS))
        for path in APPS.rglob("*.py")
        if not {"tests", "migrations"} & set(path.parts)
        and re.search(r"\bnow\(\)\.date\(\)", path.read_text(encoding="utf-8"))
    ]

    assert offenders == []
