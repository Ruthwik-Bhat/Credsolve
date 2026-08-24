"""Safety Controller decision types."""

from enum import Enum


class SafetyDecision(str, Enum):
    """Possible outcomes from Safety Controller evaluation."""

    APPROVE = "APPROVE"
    REDUCE = "REDUCE"
    REJECT = "REJECT"
    FALLBACK_TO_PROGRESSIVE = "FALLBACK_TO_PROGRESSIVE"


class PacingMode(str, Enum):
    """Dialing mode selected by campaign or fallback."""

    PROGRESSIVE = "PROGRESSIVE"
    PREDICTIVE = "PREDICTIVE"


class ProviderEventType(str, Enum):
    """Telecom provider webhook/event types."""

    INITIATED = "INITIATED"
    RINGING = "RINGING"
    ANSWERED = "ANSWERED"
    CONNECTED = "CONNECTED"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
