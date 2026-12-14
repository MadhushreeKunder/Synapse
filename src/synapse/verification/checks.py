"""Run trusted checks against text and bind their evidence to the candidate."""

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from enum import StrEnum
from hashlib import sha256
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StringConstraints

from synapse.domain import Accepted, Failed, TaskOutcome, TaskSpec
from synapse.domain.tasks import NonBlankText


class CheckStatus(StrEnum):
    PASSED = "passed"
    FAILED = "failed"
    ERROR = "error"


class CheckFinding(BaseModel):
    """A check's explicit pass or fail and an optional diagnostic."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    passed: StrictBool
    detail: str | None = None


@dataclass(frozen=True, slots=True)
class RequiredCheck:
    """A trusted, short-lived predicate configured by the caller."""

    name: str
    evaluate: Callable[[TaskSpec, str], CheckFinding]


class CheckEvidence(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    name: NonBlankText
    status: CheckStatus
    detail: str | None = None


class VerificationReport(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    task_id: NonBlankText
    candidate_sha256: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
    checks: Annotated[tuple[CheckEvidence, ...], Field(min_length=1)]

    @property
    def accepted(self) -> bool:
        return all(check.status == CheckStatus.PASSED for check in self.checks)


@dataclass(frozen=True, slots=True)
class VerificationResult:
    outcome: TaskOutcome
    report: VerificationReport


def _run_check(check: RequiredCheck, task: TaskSpec, candidate: str) -> CheckEvidence:
    try:
        finding = check.evaluate(task, candidate)
        if not isinstance(finding, CheckFinding):
            raise TypeError("A check must return CheckFinding")
    except Exception as exc:
        # Raw exception messages may contain candidate data or host details.
        return CheckEvidence(name=check.name, status=CheckStatus.ERROR, detail=type(exc).__name__)
    status = CheckStatus.PASSED if finding.passed else CheckStatus.FAILED
    return CheckEvidence(name=check.name, status=status, detail=finding.detail)


class Verifier:
    """Run every configured check in order. Acceptance requires every check to pass."""

    def __init__(self, checks: Iterable[RequiredCheck]) -> None:
        self._checks = tuple(checks)
        if not self._checks:
            raise ValueError("At least one required check must be configured")
        names = tuple(check.name for check in self._checks)
        if any(not name or name != name.strip() for name in names):
            raise ValueError("Check names must be nonblank and have no surrounding whitespace")
        if len(set(names)) != len(names):
            raise ValueError("Required check names must be unique")

    def verify(self, task: TaskSpec, candidate: str) -> VerificationResult:
        digest = sha256(candidate.encode("utf-8")).hexdigest()
        report = VerificationReport(
            task_id=task.id,
            candidate_sha256=digest,
            checks=tuple(_run_check(check, task, candidate) for check in self._checks),
        )
        if report.accepted:
            return VerificationResult(outcome=Accepted(output=candidate), report=report)
        issue_summary = ", ".join(
            f"{check.name} ({check.status})"
            for check in report.checks
            if check.status != CheckStatus.PASSED
        )
        return VerificationResult(
            outcome=Failed(error=f"Required checks did not pass: {issue_summary}"),
            report=report,
        )
