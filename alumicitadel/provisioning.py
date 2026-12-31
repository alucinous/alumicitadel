"""Trusted bootstrap boundary; never expose the session issuer to agents."""
from .auth import Principal

class Provisioner:
    def __init__(self, organization, sessions, human_ids):
        self._org = organization
        self._sessions = sessions
        self._humans = frozenset(human_ids)
        if any(not isinstance(x, str) or not x.strip() or x in organization.agents for x in self._humans):
            raise ValueError("Human identities must be distinct from agents")

    def issue_agent(self, agent_id, ttl=900):
        if agent_id not in self._org.agents:
            raise PermissionError("Unknown agent")
        return self._sessions.issue(Principal(agent_id, "agent"), ttl)

    def issue_human(self, human_id, ttl=900):
        if human_id not in self._humans:
            raise PermissionError("Unknown human")
        return self._sessions.issue(Principal(human_id, "human"), ttl)
