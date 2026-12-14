"""Task contracts shared by the scheduler and future orchestration components."""

from synapse.domain.lifecycle import TaskState, TransitionEvent
from synapse.domain.tasks import Accepted, Failed, TaskOutcome, TaskSpec

__all__ = ["Accepted", "Failed", "TaskOutcome", "TaskSpec", "TaskState", "TransitionEvent"]
