"""Lock-down: CI must run the whole backend suite, not just ``apps/tests/``.

Most tests live next to their app (``apps/<app>/tests/``).  While CI was
pointed at ``apps/tests/`` only, 657 of 1040 tests never gated a deploy.
"""
import re
from pathlib import Path

CI_YML = Path(__file__).resolve().parents[3] / ".github" / "workflows" / "ci.yml"


def test_ci_runs_pytest_against_all_apps():
    targets = re.findall(r"python -m pytest\s+(\S+)", CI_YML.read_text(encoding="utf-8"))

    assert targets, "No pytest invocation found in ci.yml"
    assert {t.rstrip("/") for t in targets} == {"apps"}


class TestReleaseGates:
    """What must be green before Railway ("Wait for CI") deploys."""

    @staticmethod
    def _read(*parts):
        from pathlib import Path

        root = Path(__file__).resolve().parents[3]
        return root.joinpath(*parts).read_text(encoding="utf-8")

    def test_frontend_is_type_checked_and_built(self):
        text = self._read(".github", "workflows", "ci.yml")

        for command in ("npm ci", "npx tsc --noEmit", "npm run lint", "npm run build"):
            assert command in text

    def test_suite_also_runs_on_postgres(self):
        text = self._read(".github", "workflows", "ci.yml")

        assert "postgres:16" in text
        assert "TEST_DATABASE_URL" in text

    def test_missing_migrations_fail_the_build(self):
        assert "makemigrations --check" in self._read(".github", "workflows", "ci.yml")

    def test_production_image_uses_the_tested_python(self):
        assert self._read("Dockerfile").startswith("FROM python:3.12-slim")

    def test_refetch_listeners_are_bound_to_the_live_store(self):
        """They used to be bound to a throwaway second store."""
        store = self._read("client", "src", "lib", "redux", "store.ts")
        provider = self._read("client", "src", "lib", "redux", "provider.tsx")

        assert "setupListeners" not in store
        assert "setupListeners(store.dispatch)" in provider

    def test_frontend_host_builds_on_the_tested_node(self):
        """nixpacks picks Node from ``engines``; CI builds on 20."""
        import json

        package = json.loads(self._read("client", "package.json"))

        assert package["engines"]["node"] == "20.x"
        assert 'node-version: "20"' in self._read(".github", "workflows", "ci.yml")
