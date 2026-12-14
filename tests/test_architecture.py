"""Guard the core dependency direction and keep vendor SDKs at the edges."""

import ast
from collections.abc import Iterator
from importlib.util import resolve_name
from pathlib import Path

import pytest

_ALLOWED_INTERNAL = {
    "synapse": set(),
    "synapse.domain": {"synapse.domain"},
    "synapse.providers": {"synapse.domain", "synapse.providers"},
    "synapse.scheduling": {"synapse.domain", "synapse.scheduling"},
    "synapse.verification": {"synapse.domain", "synapse.verification"},
}
_VENDOR_SDKS = (
    "anthropic",
    "google.cloud.aiplatform",
    "google.genai",
    "google.generativeai",
    "llama_cpp",
    "ollama",
    "openai",
    "vertexai",
)


def _imports(source: str, package: str) -> Iterator[tuple[int, str]]:
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            yield from ((node.lineno, alias.name) for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            name = node.module or ""
            module = resolve_name("." * node.level + name, package) if node.level else name
            yield from ((node.lineno, f"{module}.{alias.name}") for alias in node.names)


def _violations(source: str, package: str) -> list[tuple[int, str]]:
    layer = ".".join(package.split(".")[:2])
    violations = []
    for line, target in _imports(source, package):
        if target.split(".", 1)[0] == "synapse":
            target_layer = ".".join(target.split(".")[:2])
            if target_layer not in _ALLOWED_INTERNAL[layer]:
                violations.append((line, target))
        if any(target == vendor or target.startswith(f"{vendor}.") for vendor in _VENDOR_SDKS):
            violations.append((line, target))
    return violations


def test_foundation_imports_respect_module_boundaries() -> None:
    root = Path(__file__).resolve().parents[1]
    src = root / "src"
    violations: list[str] = []
    for path in sorted((src / "synapse").rglob("*.py")):
        relative = path.relative_to(src)
        package = ".".join(relative.parent.parts)
        violations.extend(
            f"{relative}:{line}: {target}"
            for line, target in _violations(path.read_text(encoding="utf-8"), package)
        )
    assert not violations, "\n".join(violations)


@pytest.mark.parametrize(
    ("source", "package", "target"),
    [
        ("import synapse.scheduling", "synapse.domain", "synapse.scheduling"),
        ("from .. import providers", "synapse.domain", "synapse.providers"),
        ("from . import providers", "synapse", "synapse.providers"),
        ("from synapse import providers", "synapse.scheduling", "synapse.providers"),
        ("from synapse import verification", "synapse.scheduling", "synapse.verification"),
        ("from synapse import providers", "synapse.verification", "synapse.providers"),
        ("if False:\n    from google import genai", "synapse.providers", "google.genai"),
        ("import openai as client", "synapse.providers", "openai"),
    ],
)
def test_architecture_guard_detects_disallowed_imports(
    source: str, package: str, target: str
) -> None:
    assert [name for _, name in _violations(source, package)] == [target]
