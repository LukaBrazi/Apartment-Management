"""Frontend lists must load every row, not the first page.

The client has no test runner, so the sources are checked as text.
"""
import re
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[4] / "client" / "src"
SLICES = SRC / "lib" / "redux" / "features"

FULL_LISTS = {
    "getAdminIssues": "/issues/",
    "getAdminAllProfiles": "/profiles/admin/all/",
    "getAdminAnnouncements": "/posts/announcements/admin/",
    "getAdminPasses": "/passes/",
    "getAdminWorkers": "/profiles/non-tenant-profiles/",
    "getMyPasses": "/passes/my/",
    "getAllPasses": "/passes/",
    "getMyIssues": "/issues/my-issues/",
    "getMyAssignedIssues": "/issues/assigned/",
    "getMyReports": "/reports/my-reports/",
    "getTenantAnnouncements": "/posts/announcements/",
    "getAllMyBookmarks": "/posts/bookmarked/posts/",
}


@pytest.fixture(scope="module")
def slices():
    text = "\n".join(p.read_text(encoding="utf-8") for p in SLICES.rglob("*ApiSlice.ts"))
    return re.sub(r"^\s*//[^\n]*", "", text, flags=re.M)


@pytest.mark.parametrize("endpoint,path", FULL_LISTS.items())
def test_list_is_loaded_to_the_end(slices, endpoint, path):
    pattern = rf'{endpoint}: builder\.query<[^(]*\(\{{\s*queryFn: allPages\(\s*"{re.escape(path)}"'

    assert re.search(pattern, slices)


def test_page_count_uses_the_server_page_size():
    """``count / 9`` gives a last page that the server answers with 404."""
    for path in (SRC / "components").rglob("*.tsx"):
        assert not re.search(r"Math\.ceil\([^)]*/ 9\)", path.read_text("utf-8")), path


def test_dates_are_local_not_utc():
    """``toISOString`` is yesterday in Kyiv until two or three at night."""
    for path in SRC.rglob("*.ts*"):
        assert "toISOString().split" not in path.read_text(encoding="utf-8"), path
