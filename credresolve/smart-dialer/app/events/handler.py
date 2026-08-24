"""Idempotent, order-aware provider event processing."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.metrics import MetricsCollector
from app.utils.time_utils import seconds_between, utcnow
from app.models.entities import Agent, Borrower, Call, ProcessedEvent
from app.providers.base import ProviderEvent
from app.states.agent_states import AgentState, can_transition_agent
from app.states.call_states import CALL_STATE_PRIORITY, CallState, can_transition_call, is_call_terminal
from app.states.enums import ProviderEventType


EVENT_TO_CALL_STATE: dict[str, CallState] = {
    ProviderEventType.INITIATED.value: CallState.INITIATED,
    ProviderEventType.RINGING.value: CallState.RINGING,
    ProviderEventType.ANSWERED.value: CallState.ANSWERED,
    ProviderEventType.CONNECTED.value: CallState.CONNECTED,
    ProviderEventType.COMPLETED.value: CallState.COMPLETED,
    ProviderEventType.FAILED.value: CallState.FAILED,
}


class EventHandler:
    """Processes provider events with idempotency and valid transition rules."""

    def __init__(self, db: Session, metrics: MetricsCollector | None = None):
        self.db = db
        self.metrics = metrics or MetricsCollector()

    def process_event(self, call_id: int, provider_name: str, event: ProviderEvent) -> dict:
        # Idempotency check
        existing = self.db.scalar(
            select(ProcessedEvent).where(
                ProcessedEvent.event_id == event.event_id,
                ProcessedEvent.provider_name == provider_name,
            )
        )
        if existing:
            self.metrics.duplicate_events += 1
            return {"status": "duplicate", "event_id": event.event_id}

        call = self.db.get(Call, call_id)
        if call is None:
            return {"status": "call_not_found"}

        current_state = CallState(call.state)
        target_state = EVENT_TO_CALL_STATE.get(event.event_type)

        if target_state is None:
            self.db.add(
                ProcessedEvent(
                    event_id=event.event_id,
                    provider_name=provider_name,
                    call_id=call_id,
                    event_type=event.event_type,
                )
            )
            self.db.commit()
            return {"status": "unknown_event_type"}

        if is_call_terminal(current_state):
            self.db.add(
                ProcessedEvent(
                    event_id=event.event_id,
                    provider_name=provider_name,
                    call_id=call_id,
                    event_type=event.event_type,
                )
            )
            self.db.commit()
            self.metrics.duplicate_events += 1
            return {"status": "ignored_terminal", "state": current_state.value}

        # Out-of-order: ignore regressions to lower priority states
        if CALL_STATE_PRIORITY[target_state] < CALL_STATE_PRIORITY[current_state]:
            self.db.add(
                ProcessedEvent(
                    event_id=event.event_id,
                    provider_name=provider_name,
                    call_id=call_id,
                    event_type=event.event_type,
                )
            )
            self.db.commit()
            self.metrics.out_of_order_events += 1
            return {"status": "ignored_out_of_order", "from": current_state.value, "event": event.event_type}

        if not can_transition_call(current_state, target_state) and current_state != target_state:
            self.db.add(
                ProcessedEvent(
                    event_id=event.event_id,
                    provider_name=provider_name,
                    call_id=call_id,
                    event_type=event.event_type,
                )
            )
            self.db.commit()
            self.metrics.out_of_order_events += 1
            return {"status": "invalid_transition", "from": current_state.value, "to": target_state.value}

        now = utcnow()
        call.state = target_state.value
        call.updated_at = now

        if target_state == CallState.INITIATED:
            call.initiated_at = now
        elif target_state == CallState.CONNECTED:
            call.connected_at = now
            if call.initiated_at:
                call.setup_time_seconds = seconds_between(now, call.initiated_at)
                self.metrics.total_setup_time_seconds += call.setup_time_seconds
                self.metrics.connected_count_for_setup += 1
            self.metrics.calls_connected += 1
            if call.agent_id:
                agent = self.db.get(Agent, call.agent_id)
                if agent and can_transition_agent(AgentState(agent.state), AgentState.CONNECTED):
                    agent.state = AgentState.CONNECTED.value
        elif target_state == CallState.COMPLETED:
            call.completed_at = now
            if call.connected_at:
                call.talk_time_seconds = seconds_between(now, call.connected_at)
                self.metrics.total_talk_time_seconds += call.talk_time_seconds
            self.metrics.calls_completed += 1
            self._release_resources(call, completed=True)
        elif target_state == CallState.FAILED:
            call.failure_reason = event.metadata.get("reason") if event.metadata else "provider_failed"
            self.metrics.calls_failed += 1
            self._release_resources(call, completed=False)

        self.db.add(
            ProcessedEvent(
                event_id=event.event_id,
                provider_name=provider_name,
                call_id=call_id,
                event_type=event.event_type,
            )
        )
        self.db.commit()
        return {"status": "applied", "new_state": call.state}

    def _release_resources(self, call: Call, completed: bool) -> None:
        if call.agent_id:
            agent = self.db.get(Agent, call.agent_id)
            if agent:
                agent.state = AgentState.WRAP_UP.value
                agent.reserved_at = None
                agent.reserved_by = None
                agent.reservation_expires_at = None
        borrower = self.db.get(Borrower, call.borrower_id)
        if borrower:
            borrower.state = "COMPLETED" if completed else "PENDING"
            borrower.reserved_at = None
            borrower.reserved_by = None
            borrower.reservation_expires_at = None
        self.db.commit()

    def complete_wrap_up(self, agent_id: int) -> None:
        agent = self.db.get(Agent, agent_id)
        if agent and agent.state == AgentState.WRAP_UP.value:
            agent.state = AgentState.AVAILABLE.value
            self.db.commit()
