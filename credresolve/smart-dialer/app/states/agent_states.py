"""Agent lifecycle states."""

from enum import Enum


class AgentState(str, Enum):
    """Explicit agent states for collections dialer."""

    OFFLINE = "OFFLINE"
    AVAILABLE = "AVAILABLE"
    RESERVED = "RESERVED"
    DIALING = "DIALING"
    CONNECTED = "CONNECTED"
    WRAP_UP = "WRAP_UP"
    PAUSED = "PAUSED"


# Valid transitions: from_state -> set of allowed to_states
AGENT_TRANSITIONS: dict[AgentState, set[AgentState]] = {
    AgentState.OFFLINE: {AgentState.AVAILABLE, AgentState.PAUSED},
    AgentState.AVAILABLE: {AgentState.RESERVED, AgentState.PAUSED, AgentState.OFFLINE},
    AgentState.RESERVED: {AgentState.DIALING, AgentState.AVAILABLE, AgentState.OFFLINE},
    AgentState.DIALING: {AgentState.CONNECTED, AgentState.WRAP_UP, AgentState.AVAILABLE, AgentState.OFFLINE},
    AgentState.CONNECTED: {AgentState.WRAP_UP, AgentState.OFFLINE},
    AgentState.WRAP_UP: {AgentState.AVAILABLE, AgentState.OFFLINE, AgentState.PAUSED},
    AgentState.PAUSED: {AgentState.AVAILABLE, AgentState.OFFLINE},
}


def can_transition_agent(from_state: AgentState, to_state: AgentState) -> bool:
    """Return True if the agent state transition is allowed."""
    if from_state == to_state:
        return True
    return to_state in AGENT_TRANSITIONS.get(from_state, set())


def is_agent_terminal_busy(state: AgentState) -> bool:
    """Return True if agent cannot take a new reservation."""
    return state in {
        AgentState.RESERVED,
        AgentState.DIALING,
        AgentState.CONNECTED,
        AgentState.WRAP_UP,
        AgentState.OFFLINE,
        AgentState.PAUSED,
    }
