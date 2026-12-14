"""Specifications and outcomes at the task runner boundary."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

type NonBlankText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class TaskSpec(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: NonBlankText
    description: NonBlankText
    acceptance_criteria: Annotated[tuple[NonBlankText, ...], Field(min_length=1)]
    dependencies: tuple[NonBlankText, ...] = ()


class Accepted(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    output: str | None = None
    kind: Literal["accepted"] = "accepted"


class Failed(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    error: NonBlankText
    kind: Literal["failed"] = "failed"


type TaskOutcome = Annotated[Accepted | Failed, Field(discriminator="kind")]
