"""Every address the frontend calls must exist in the backend URL conf.

``getAllPosts`` asked for ``/posts/`` while the route is ``/posts/all/``.
"""
import re
from pathlib import Path

import pytest
from django.urls import Resolver404, resolve

FEATURES = (
    Path(__file__).resolve().parents[4] / "client" / "src" / "lib" / "redux" / "features"
)
UUID = "00000000-0000-0000-0000-000000000000"
COMMENT = re.compile(r"/\*.*?\*/|^\s*//[^\n]*", re.S | re.M)
# ``baseApiSlice`` only compares URL prefixes with these, it does not call them.
PREFIX_ONLY = {"/auth/users/activation"}
# A path literal: starts with a slash, inside quotes or backticks.
LITERAL = re.compile(r"""(["'`])(/[^"'`\s]*)\1""")


def frontend_paths():
    found = set()
    for source in FEATURES.rglob("*ApiSlice.ts"):
        code = COMMENT.sub("", source.read_text(encoding="utf-8"))
        for _, path in LITERAL.findall(code):
            path = re.sub(r"\$\{[^}]*\}", "{}", path.split("?")[0])
            # A trailing ``${query}`` holds the query string, not a segment.
            path = re.sub(r"/\{\}$", "/", path) if path.endswith("/{}") else path
            if path not in {"/", "/api/v1"} | PREFIX_ONLY:
                found.add((source.name, path))
    return sorted(found)


def exists(path):
    for value in (UUID, "1", "slug"):
        url = "/api/v1" + path.replace("{}", value)
        try:
            resolve(url if url.endswith("/") else url + "/")
            return True
        except Resolver404:
            continue
    return False


def test_paths_are_found():
    assert len(frontend_paths()) > 30


@pytest.mark.parametrize("source,path", frontend_paths())
def test_backend_has_the_route(source, path):
    assert exists(path), f"{source} calls {path}, but no such route exists"


def test_queries_are_not_sent_with_an_empty_argument():
    """``useGetXQuery(slug || "")`` requests ``/posts//`` while data loads."""
    source_dir = FEATURES.parents[2]
    offenders = [
        path.name
        for path in source_dir.rglob("*.tsx")
        if re.search(
            r"""use\w+Query\([^()]*\|\|\s*(""|'')\s*\)""",
            path.read_text(encoding="utf-8"),
        )
    ]

    assert offenders == []
