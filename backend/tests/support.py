import json
from pathlib import Path

from filling.api.schemas import AssignmentInput
from filling.domain.calendar import week_from_input
from filling.domain.model import Week

EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "filling_only_20_product_assignment_input.json"


def sample_week() -> Week:
    payload = json.loads(EXAMPLE.read_text())
    if not isinstance(payload, dict):
        raise TypeError("sample input must be an object")
    return week_from_input(AssignmentInput.model_validate(payload))


def week_from(data: dict[str, object]) -> Week:
    return week_from_input(AssignmentInput.model_validate(data))
