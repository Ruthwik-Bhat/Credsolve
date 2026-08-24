"""Abstract telecom provider interface."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Callable


@dataclass
class ProviderEvent:
    event_id: str
    provider_call_id: str
    event_type: str
    timestamp: float
    metadata: dict | None = None


@dataclass
class InitiateResult:
    success: bool
    provider_call_id: str | None = None
    error: str | None = None


class TelecomProvider(ABC):
    """Provider abstraction — dialer depends on this, not concrete implementations."""

    name: str

    @abstractmethod
    def initiate_call(self, call_id: int, phone: str) -> InitiateResult:
        """Start an outbound call."""

    @abstractmethod
    def cancel_call(self, provider_call_id: str) -> bool:
        """Cancel an in-flight call."""

    @abstractmethod
    def simulate_events(
        self,
        call_id: int,
        provider_call_id: str,
        on_event: Callable[[ProviderEvent], None],
        answer_probability: float = 0.3,
        talk_time_seconds: float = 120.0,
    ) -> None:
        """Simulate provider callback events (used in tests/simulation)."""
