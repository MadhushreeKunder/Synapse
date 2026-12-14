from hashlib import sha256
from typing import cast

import pytest

from synapse.domain import Accepted, Failed, TaskSpec
from synapse.verification import (
    CheckFinding,
    CheckStatus,
    RequiredCheck,
    VerificationReport,
    Verifier,
)

TASK = TaskSpec(
    id="sample",
    description="Produce a one-line greeting",
    acceptance_criteria=("Use a named greeting", "Use a single line"),
)


def passing_check(task: TaskSpec, candidate: str) -> CheckFinding:
    return CheckFinding(passed=True)


def test_success_binds_evidence_to_the_exact_candidate() -> None:
    calls: list[str] = []

    def check_greeting(task: TaskSpec, candidate: str) -> CheckFinding:
        assert task == TASK
        calls.append("greeting")
        return CheckFinding(passed=candidate.startswith("Hello "), detail="Checked greeting")

    def check_one_line(task: TaskSpec, candidate: str) -> CheckFinding:
        calls.append("one-line")
        return CheckFinding(passed="\n" not in candidate)

    result = Verifier(
        [RequiredCheck("greeting", check_greeting), RequiredCheck("one-line", check_one_line)]
    ).verify(TASK, "Hello Zoë")

    assert calls == ["greeting", "one-line"]
    assert result.outcome == Accepted(output="Hello Zoë")
    assert result.report.accepted
    assert result.report.task_id == TASK.id
    assert result.report.candidate_sha256 == sha256(b"Hello Zo\xc3\xab").hexdigest()
    assert [check.name for check in result.report.checks] == calls
    assert result.report.checks[0].detail == "Checked greeting"
    assert [check.status for check in result.report.checks] == [CheckStatus.PASSED] * 2
    restored = VerificationReport.model_validate_json(result.report.model_dump_json())
    assert restored == result.report
    assert restored.accepted


def test_rejections_and_errors_are_recorded_and_remaining_checks_still_run() -> None:
    def reject(task: TaskSpec, candidate: str) -> CheckFinding:
        return CheckFinding(passed=False, detail="Unexpected output")

    def crash(task: TaskSpec, candidate: str) -> CheckFinding:
        raise RuntimeError("private diagnostic")

    result = Verifier(
        [
            RequiredCheck("format", reject),
            RequiredCheck("content", crash),
            RequiredCheck("other", passing_check),
        ]
    ).verify(TASK, "Hello")

    assert not result.report.accepted
    assert result.outcome == Failed(
        error="Required checks did not pass: format (failed), content (error)"
    )
    assert [(check.status, check.detail) for check in result.report.checks] == [
        (CheckStatus.FAILED, "Unexpected output"),
        (CheckStatus.ERROR, "RuntimeError"),
        (CheckStatus.PASSED, None),
    ]
    assert "private diagnostic" not in result.report.model_dump_json()


def test_invalid_check_output_fails_closed() -> None:
    def invalid_check(task: TaskSpec, candidate: str) -> CheckFinding:
        return cast(CheckFinding, "PASS")

    result = Verifier([RequiredCheck("invalid", invalid_check)]).verify(TASK, "Hello")
    assert isinstance(result.outcome, Failed)
    assert result.report.checks[0].status == CheckStatus.ERROR


@pytest.mark.parametrize(
    ("names", "message"),
    [
        ([], "at least one"),
        ([""], "nonblank"),
        (["format "], "surrounding whitespace"),
        (["format", "format"], "unique"),
    ],
)
def test_invalid_required_check_configuration(names: list[str], message: str) -> None:
    with pytest.raises(ValueError, match=f"(?i){message}"):
        Verifier(RequiredCheck(name, passing_check) for name in names)
