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
