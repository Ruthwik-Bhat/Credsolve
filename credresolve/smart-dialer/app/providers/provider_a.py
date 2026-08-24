"""Provider A — fast, reliable, ordered events."""

from __future__ import annotations

import time
import uuid
from typing import Callable

from app.providers.base import InitiateResult, ProviderEvent, TelecomProvider


class ProviderA(TelecomProvider):
    """Fast reliable provider with low failure rate and ordered events."""

    name = "provider_a"
    failure_rate = 0.02

    def initiate_call(self, call_id: int, phone: str) -> InitiateResult:
        if hash(f"{call_id}-{phone}") % 100 < int(self.failure_rate * 100):
            return InitiateResult(success=False, error="provider_a_rejected")
        return InitiateResult(success=True, provider_call_id=f"pa-{call_id}-{uuid.uuid4().hex[:8]}")

    def cancel_call(self, provider_call_id: str) -> bool:
        return True

    def simulate_events(
        self,
        call_id: int,
        provider_call_id: str,
        on_event: Callable[[ProviderEvent], None],
        answer_probability: float = 0.3,
        talk_time_seconds: float = 120.0,
    ) -> None:
        ts = time.time()
        on_event(ProviderEvent(f"{provider_call_id}-init", provider_call_id, "INITIATED", ts))
        on_event(ProviderEvent(f"{provider_call_id}-ring", provider_call_id, "RINGING", ts + 0.1))

        answered = (hash(provider_call_id) % 100) / 100.0 < answer_probability
        if answered:
            on_event(ProviderEvent(f"{provider_call_id}-ans", provider_call_id, "ANSWERED", ts + 0.5))
            on_event(ProviderEvent(f"{provider_call_id}-conn", provider_call_id, "CONNECTED", ts + 0.6))
            on_event(ProviderEvent(f"{provider_call_id}-done", provider_call_id, "COMPLETED", ts + 0.6 + talk_time_seconds))
        else:
            on_event(ProviderEvent(f"{provider_call_id}-fail", provider_call_id, "FAILED", ts + 15.0))
