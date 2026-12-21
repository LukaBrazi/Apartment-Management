"""The status form must offer exactly the steps the API accepts."""
import re
from pathlib import Path

from apps.issues.models import ALLOWED_TRANSITIONS

CONSTANTS = Path(__file__).resolve().parents[4] / "client" / "src" / "constants"


def test_frontend_steps_match_allowed_transitions():
    text = next(CONSTANTS.glob("index.ts*")).read_text(encoding="utf-8")
    block = re.search(r"nextIssueStatuses[^=]*=\s*\{(.*?)\n\};", text, re.S).group(1)
    frontend = {
        status: set(re.findall(r'"(\w+)"', steps))
        for status, steps in re.findall(r"(\w+):\s*\[([^\]]*)\]", block)
    }

    assert frontend == ALLOWED_TRANSITIONS
