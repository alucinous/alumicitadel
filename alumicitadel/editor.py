"""Immutable organization edits. Authorization belongs to the caller."""
from dataclasses import replace
from .core import Organization

def add_agent(org, agent):
    return Organization([*org.agents.values(), agent])

def remove_agent(org, agent_id):
    if agent_id not in org.agents:
        raise KeyError(agent_id)
    if any(a.manager == agent_id for a in org.agents.values()):
        raise ValueError("Reassign direct reports before removal")
    return Organization(a for a in org.agents.values() if a.id != agent_id)

def reassign_agent(org, agent_id, manager_id):
    if agent_id not in org.agents or manager_id not in org.agents:
        raise KeyError("Unknown agent")
    if org.agents[agent_id].manager is None:
        raise ValueError("Cannot reassign root")
    return Organization(replace(a, manager=manager_id) if a.id == agent_id else a
                        for a in org.agents.values())
