import pytest
from pydantic import BaseModel, ValidationError

from synapse.domain import Accepted, Failed, TaskOutcome, TaskSpec, TaskState, TransitionEvent


def test_task_spec_round_trip_and_frozen_fields() -> None:
    task = TaskSpec.model_validate(
        {
            "id": " parser ",
            "description": "Implement parser",
            "dependencies": ["interface"],
            "acceptance_criteria": ["Round-trip sample input"],
        }
    )
    assert task.id == "parser"
    assert task.dependencies == ("interface",)
    assert task.acceptance_criteria == ("Round-trip sample input",)
    assert TaskSpec.model_validate_json(task.model_dump_json()) == task
    with pytest.raises(ValidationError, match="frozen"):
        task.dependencies += ("other",)  # type: ignore[misc]


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("id", " "),
        ("description", ""),
        ("acceptance_criteria", []),
        ("acceptance_criteria", [" "]),
        ("dependencies", [""]),
        ("unexpected", True),
    ],
)
def test_task_spec_rejects_invalid_fields(field: str, value: object) -> None:
    data: dict[str, object] = {
        "id": "parser",
        "description": "Implement parser",
        "acceptance_criteria": ["Round-trip sample input"],
    }
    data[field] = value
    with pytest.raises(ValidationError, match=field):
        TaskSpec.model_validate(data)


def test_runner_outcomes_round_trip() -> None:
    class Envelope(BaseModel):
        outcome: TaskOutcome

    for outcome in (Accepted(output="example.py"), Failed(error="test assertion failed")):
        envelope = Envelope(outcome=outcome)
        assert Envelope.model_validate_json(envelope.model_dump_json()) == envelope
    with pytest.raises(ValidationError):
        Envelope.model_validate({"outcome": {"kind": "failed", "error": " "}})


@pytest.mark.parametrize(
    ("previous", "current"),
    [
        (TaskState.PLANNED, TaskState.READY),
        (TaskState.READY, TaskState.RUNNING),
        (TaskState.RUNNING, TaskState.VERIFYING),
        (TaskState.VERIFYING, TaskState.ACCEPTED),
        (TaskState.VERIFYING, TaskState.RETRY_PENDING),
        (TaskState.RETRY_PENDING, TaskState.READY),
        (TaskState.ESCALATED, TaskState.READY),
        (TaskState.ESCALATED, TaskState.REPLAN_PENDING),
        (TaskState.REPLAN_PENDING, TaskState.PLANNED),
        (TaskState.PLANNED, TaskState.BLOCKED),
        (TaskState.REPLAN_PENDING, TaskState.CANCELLED),
    ],
)
def test_legal_transition_round_trips(previous: TaskState, current: TaskState) -> None:
    event = TransitionEvent(sequence=1, task_id="parser", previous=previous, current=current)
    assert TransitionEvent.model_validate_json(event.model_dump_json()) == event


@pytest.mark.parametrize(
    ("previous", "current"),
    [
        (TaskState.PLANNED, TaskState.RUNNING),
        (TaskState.RUNNING, TaskState.ACCEPTED),
        (TaskState.ACCEPTED, TaskState.CANCELLED),
        (TaskState.FAILED, TaskState.READY),
        (TaskState.BLOCKED, TaskState.PLANNED),
        (TaskState.CANCELLED, TaskState.READY),
    ],
)
def test_illegal_transition_is_rejected(previous: TaskState, current: TaskState) -> None:
    with pytest.raises(ValidationError, match="Illegal task transition"):
        TransitionEvent(sequence=1, task_id="parser", previous=previous, current=current)
