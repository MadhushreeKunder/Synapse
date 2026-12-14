"""Portable text generation contracts. Adapters translate vendor formats."""

from typing import Annotated, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, NonNegativeInt, PositiveInt

from synapse.domain.tasks import NonBlankText


class Message(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    role: Literal["system", "user", "assistant"]
    content: str


class ModelRequest(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    model: NonBlankText
    messages: Annotated[tuple[Message, ...], Field(min_length=1)]
    max_output_tokens: PositiveInt | None = None


class Usage(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    input_tokens: NonNegativeInt
    output_tokens: NonNegativeInt


class ModelResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    model: NonBlankText
    text: str
    usage: Usage | None = None


class ModelCapabilities(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    context_window: PositiveInt | None = None
    supports_structured_output: bool = False
    supports_tools: bool = False


class ModelProvider(Protocol):
    def capabilities(self, model: str) -> ModelCapabilities: ...

    async def generate(self, request: ModelRequest) -> ModelResponse: ...
