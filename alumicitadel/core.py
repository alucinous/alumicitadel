from dataclasses import dataclass
from types import MappingProxyType

@dataclass(frozen=True)
class Agent:
    id: str
    role: str
    manager: str | None = None
    permissions: frozenset[str] = frozenset()

    def __post_init__(self):
        if not isinstance(self.id, str) or not self.id.strip():
            raise ValueError("Invalid agent ID")
        if not isinstance(self.role, str) or not self.role.strip():
            raise ValueError("Invalid role")
        if isinstance(self.permissions, str):
            raise ValueError("Permissions must be a collection")
        permissions = frozenset(self.permissions)
        if any(not isinstance(p, str) or not p.strip() for p in permissions):
            raise ValueError("Invalid permission")
        object.__setattr__(self, "permissions", permissions)

class Organization:
    def __init__(self, agents):
        agents = tuple(agents)
        index = {a.id: a for a in agents}
        if len(index) != len(agents):
            raise ValueError("Duplicate agent ID")
        if sum(a.manager is None for a in agents) != 1:
            raise ValueError("Exactly one root required")
        for agent in agents:
            seen = {agent.id}
            parent = agent.manager
            while parent is not None:
                if parent in seen or parent not in index:
                    raise ValueError("Cycle or unknown manager")
                seen.add(parent)
                parent = index[parent].manager
        self._agents = MappingProxyType(index)

    @property
    def agents(self):
        return self._agents

    def can_delegate(self, sender, recipient, permission):
        if sender not in self.agents or recipient not in self.agents:
            return False
        if not isinstance(permission, str) or not permission:
            return False
        source, target = self.agents[sender], self.agents[recipient]
        return (target.manager == sender and permission in source.permissions
                and permission in target.permissions)

    @classmethod
    def from_dict(cls, data):
        return cls(Agent(**a) for a in data["agents"])
