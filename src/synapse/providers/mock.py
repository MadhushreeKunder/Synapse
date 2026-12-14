"""An in-memory provider for repeatable experiments and tests."""

from collections import deque
from collections.abc import Iterable

from synapse.providers.api import ModelCapabilities, ModelRequest, ModelResponse


class ScriptExhaustedError(RuntimeError):
    """Raised when there is no response left for a recorded request."""


class ScriptedProvider:
    """Return one scripted response per call in invocation order."""

    def __init__(
        self,
        responses: Iterable[ModelResponse],
        *,
        capabilities: ModelCapabilities | None = None,
    ) -> None:
        self._responses = deque(responses)
        self._calls: list[ModelRequest] = []
        self._capabilities = capabilities if capabilities is not None else ModelCapabilities()

    @property
    def calls(self) -> tuple[ModelRequest, ...]:
        return tuple(self._calls)

    def capabilities(self, model: str) -> ModelCapabilities:
        return self._capabilities

    async def generate(self, request: ModelRequest) -> ModelResponse:
        self._calls.append(request)
        if not self._responses:
            raise ScriptExhaustedError("Scripted provider has no responses left")
        return self._responses.popleft()
