"""The model interface. No network code exists in this package: paid calls are inactive by construction.

Owner 2026-12-15: "Leave paid calls inactive." "This brief does not authorize new paid inference, GPU rental,
subscriptions, or enabling a trading decision path."

A real provider (hosted or local) is a later, separately approved step: it must implement ``complete`` and report
the tokens it was billed for and the seconds it took, including reasoning tokens, so cost and decision time are
measured rather than assumed.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Protocol


class PaidCallsOff(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class Request:
    role: str
    model: str
    system: str
    user: str
    max_output_tokens: int
    timeout_s: float


@dataclass(frozen=True, slots=True)
class Response:
    text: str
    input_tokens: int
    output_tokens: int              # billed output, reasoning included
    latency_s: float
    model: str                      # the exact checkpoint that answered, as the provider names it
    reasoning_tokens: int = 0       # the part of output_tokens that was reasoning (reported, not added again)


class Provider(Protocol):
    name: str

    def complete(self, request: Request) -> Response: ...


class Disabled:
    """The default provider: refuses every call before anything is sent."""
    name = "disabled"

    def complete(self, request: Request) -> Response:
        raise PaidCallsOff("model calls are off: no provider is configured and none is authorized")


class Scripted:
    """Fixture provider: answers from a function of the request. Counts calls and keeps the requests it saw."""
    name = "scripted"

    def __init__(self, answer: Callable[[Request], str], *, latency_s: float = 1.0, model: str = "fixture-model",
                 tokens: Callable[[Request, str], tuple[int, int]] | None = None) -> None:
        self._answer, self._latency, self._model, self._tokens = answer, latency_s, model, tokens
        self.requests: list[Request] = []

    def complete(self, request: Request) -> Response:
        self.requests.append(request)
        if self._latency > request.timeout_s:
            raise TimeoutError(f"{request.role}: no answer within {request.timeout_s:.1f} s")
        text = self._answer(request)
        n_in, n_out = self._tokens(request, text) if self._tokens else (estimate(request.system + request.user), estimate(text))
        return Response(text, n_in, n_out, self._latency, self._model)


def estimate(text: str) -> int:
    """A deliberately high token estimate for reserving budget BEFORE a call (3 characters a token). The bill is
    taken from the provider's own counts after the call, never from this."""
    return (len(text) + 2) // 3


def get(name: str = "disabled") -> Provider:
    """The only providers there are. Anything else is refused: there is no network provider to select."""
    if name == "disabled":
        return Disabled()
    raise PaidCallsOff(f"provider {name!r} does not exist here: only fixtures and the disabled default are built")
