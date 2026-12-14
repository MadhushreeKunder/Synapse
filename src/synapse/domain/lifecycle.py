"""The task state machine and serializable transition events."""

from enum import StrEnum
from typing import Self

from pydantic import BaseModel, ConfigDict, PositiveInt, model_validator

from synapse.domain.tasks import NonBlankText


class TaskState(StrEnum):
    PLANNED = "planned"
    READY = "ready"
    RUNNING = "running"
    VERIFYING = "verifying"
    ACCEPTED = "accepted"
    FAILED = "failed"
    BLOCKED = "blocked"
    CANCELLED = "cancelled"
    RETRY_PENDING = "retry_pending"
    ESCALATED = "escalated"
    REPLAN_PENDING = "replan_pending"


_RECOVERY_STATES = {TaskState.RETRY_PENDING, TaskState.ESCALATED, TaskState.REPLAN_PENDING}

# Only nonterminal states have outgoing transitions.
_TRANSITIONS: dict[TaskState, set[TaskState]] = {
    TaskState.PLANNED: {TaskState.READY, TaskState.BLOCKED},
    TaskState.READY: {TaskState.RUNNING},
    TaskState.RUNNING: {TaskState.VERIFYING, TaskState.FAILED, *_RECOVERY_STATES},
    TaskState.VERIFYING: {TaskState.ACCEPTED, TaskState.FAILED, *_RECOVERY_STATES},
    TaskState.RETRY_PENDING: {TaskState.READY, TaskState.FAILED},
    TaskState.ESCALATED: {TaskState.READY, TaskState.REPLAN_PENDING, TaskState.FAILED},
    TaskState.REPLAN_PENDING: {TaskState.PLANNED, TaskState.FAILED},
}


class TransitionEvent(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    sequence: PositiveInt
    task_id: NonBlankText
    previous: TaskState
    current: TaskState

    @model_validator(mode="after")
    def _validate_transition(self) -> Self:
        allowed = _TRANSITIONS.get(self.previous)
        if allowed is None or (self.current not in allowed and self.current != TaskState.CANCELLED):
            raise ValueError(f"Illegal task transition: {self.previous} -> {self.current}")
        return self
