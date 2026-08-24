"""Provider B — slower, timeouts, duplicate and out-of-order events."""

from __future__ import annotations

import time
import uuid
from typing import Callable

from app.providers.base import InitiateResult, ProviderEvent, TelecomProvider


class ProviderB(TelecomProvider):
    """Chaotic provider for failure-handling tests."""

    name = "provider_b"
    failure_rate = 0.15
    timeout_rate = 0.10

    def initiate_call(self, call_id: int, phone: str) -> InitiateResult:
        h = hash(f"{call_id}-{phone}") % 100
        if h < int(self.timeout_rate * 100):
            return InitiateResult(success=False, error="provider_b_timeout")
        if h < int((self.timeout_rate + self.failure_rate) * 100):
            return InitiateResult(success=False, error="provider_b_error")
        return InitiateResult(success=True, provider_call_id=f"pb-{call_id}-{uuid.uuid4().hex[:8]}")

    def cancel_call(self, provider_call_id: str) -> bool:
        return hash(provider_call_id) % 10 != 0  # 10% cancel failures

    def simulate_events(
        self,
        call_id: int,
        provider_call_id: str,
        on_event: Callable[[ProviderEvent], None],
        answer_probability: float = 0.3,
        talk_time_seconds: float = 120.0,
    ) -> None:
        ts = time.time()
        # Out-of-order: COMPLETED may be generated before second ANSWERED in duplicate scenario
        answered = (hash(provider_call_id) % 100) / 100.0 < answer_probability

        on_event(ProviderEvent(f"{provider_call_id}-init", provider_call_id, "INITIATED", ts + 0.3))
        on_event(ProviderEvent(f"{provider_call_id}-ring", provider_call_id, "RINGING", ts + 0.8))

        if answered:
            # Duplicate ANSWERED events
            on_event(ProviderEvent(f"{provider_call_id}-ans1", provider_call_id, "ANSWERED", ts + 2.0))
            on_event(ProviderEvent(f"{provider_call_id}-ans2", provider_call_id, "ANSWERED", ts + 2.1))
            on_event(ProviderEvent(f"{provider_call_id}-ans3", provider_call_id, "ANSWERED", ts + 2.2))
            on_event(ProviderEvent(f"{provider_call_id}-conn", provider_call_id, "CONNECTED", ts + 2.5))
            # Out-of-order duplicate COMPLETED before late ANSWERED
            on_event(ProviderEvent(f"{provider_call_id}-done", provider_call_id, "COMPLETED", ts + 2.5 + talk_time_seconds))
            on_event(ProviderEvent(f"{provider_call_id}-ans-late", provider_call_id, "ANSWERED", ts + 3.0 + talk_time_seconds))
        else:
            on_event(ProviderEvent(f"{provider_call_id}-fail", provider_call_id, "FAILED", ts + 20.0))
