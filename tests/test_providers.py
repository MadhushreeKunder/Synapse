import socket
from typing import Never

import pytest
from pydantic import ValidationError

from synapse.providers import (
    Message,
    ModelCapabilities,
    ModelProvider,
    ModelRequest,
    ModelResponse,
    ScriptedProvider,
    ScriptExhaustedError,
    Usage,
)


def test_provider_contracts_round_trip() -> None:
    request = ModelRequest(
        model="mock-small",
        messages=(Message(role="user", content="Summarize"),),
        max_output_tokens=20,
    )
    response = ModelResponse(
        model=request.model,
        text="Done",
        usage=Usage(input_tokens=4, output_tokens=2),
    )
    assert ModelRequest.model_validate_json(request.model_dump_json()) == request
    assert ModelResponse.model_validate_json(response.model_dump_json()) == response


def test_provider_contracts_validate_limits_and_roles() -> None:
    with pytest.raises(ValidationError, match="messages"):
        ModelRequest(model="mock-small", messages=())
    with pytest.raises(ValidationError, match="role"):
        Message.model_validate({"role": "unknown", "content": ""})
    with pytest.raises(ValidationError, match="output_tokens"):
        Usage(input_tokens=0, output_tokens=-1)
    with pytest.raises(ValidationError, match="context_window"):
        ModelCapabilities(context_window=0)


@pytest.mark.asyncio
async def test_scripted_provider_is_offline_and_records_calls(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def deny_network(*args: object, **kwargs: object) -> Never:
        pytest.fail("The mock provider attempted network access")

    monkeypatch.setattr(socket, "getaddrinfo", deny_network)
    monkeypatch.setattr(socket.socket, "connect", deny_network)
    for variable in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY"):
        monkeypatch.delenv(variable, raising=False)

    first = ModelResponse(model="mock-small", text="First")
    second = ModelResponse(model="mock-small", text="Second")
    capabilities = ModelCapabilities(context_window=1024)
    mock = ScriptedProvider([first, second], capabilities=capabilities)
    provider: ModelProvider = mock
    request_a = ModelRequest(model="mock-small", messages=(Message(role="user", content="A"),))
    request_b = ModelRequest(model="mock-small", messages=(Message(role="user", content="B"),))

    assert provider.capabilities("mock-small") == capabilities
    assert await provider.generate(request_a) == first
    snapshot = mock.calls
    assert await provider.generate(request_b) == second
    with pytest.raises(ScriptExhaustedError, match="no responses left"):
        await provider.generate(request_a)
    assert snapshot == (request_a,)
    assert mock.calls == (request_a, request_b, request_a)
