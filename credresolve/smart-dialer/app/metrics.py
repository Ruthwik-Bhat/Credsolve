"""In-memory metrics collector for simulation and observability."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class MetricsCollector:
    """Tracks runtime metrics for simulation and load tests."""

    calls_initiated: int = 0
    calls_connected: int = 0
    calls_failed: int = 0
    calls_completed: int = 0
    safety_approvals: int = 0
    safety_reductions: int = 0
    safety_rejections: int = 0
    progressive_fallbacks: int = 0
    provider_failures: int = 0
    duplicate_events: int = 0
    out_of_order_events: int = 0
    stale_reservations_recovered: int = 0
    total_talk_time_seconds: float = 0.0
    total_setup_time_seconds: float = 0.0
    connected_count_for_setup: int = 0
    pacing_decisions: list[str] = field(default_factory=list)

    def record_safety(self, decision: str) -> None:
        if decision == "APPROVE":
            self.safety_approvals += 1
        elif decision == "REDUCE":
            self.safety_reductions += 1
        elif decision == "REJECT":
            self.safety_rejections += 1
        elif decision == "FALLBACK_TO_PROGRESSIVE":
            self.progressive_fallbacks += 1

    @property
    def answer_rate(self) -> float:
        terminal = self.calls_connected + self.calls_failed
        if terminal == 0:
            return 0.0
        return self.calls_connected / terminal

    @property
    def average_talk_time(self) -> float:
        if self.calls_completed == 0:
            return 0.0
        return self.total_talk_time_seconds / self.calls_completed

    @property
    def average_setup_time(self) -> float:
        if self.connected_count_for_setup == 0:
            return 0.0
        return self.total_setup_time_seconds / self.connected_count_for_setup

    def agent_utilization(self, total_agents: int, connected_agents: int) -> float:
        if total_agents == 0:
            return 0.0
        return connected_agents / total_agents

    def summary(self) -> dict:
        return {
            "calls_initiated": self.calls_initiated,
            "calls_connected": self.calls_connected,
            "calls_failed": self.calls_failed,
            "calls_completed": self.calls_completed,
            "answer_rate": round(self.answer_rate, 4),
            "average_talk_time": round(self.average_talk_time, 2),
            "average_setup_time": round(self.average_setup_time, 2),
            "safety_approvals": self.safety_approvals,
            "safety_reductions": self.safety_reductions,
            "safety_rejections": self.safety_rejections,
            "progressive_fallbacks": self.progressive_fallbacks,
            "provider_failures": self.provider_failures,
            "duplicate_events": self.duplicate_events,
            "out_of_order_events": self.out_of_order_events,
            "stale_reservations_recovered": self.stale_reservations_recovered,
        }
