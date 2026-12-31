"""Explicit operation grants; deny by default."""
from types import MappingProxyType

class Policy:
    def __init__(self, grants):
        normalized = {}
        for identity, operations in grants.items():
            if not isinstance(identity, str) or not identity.strip() or isinstance(operations, str):
                raise ValueError("Invalid grant")
            values = frozenset(operations)
            if any(not isinstance(v, str) or not v.strip() for v in values):
                raise ValueError("Invalid operation")
            normalized[identity] = values
        self._grants = MappingProxyType(normalized)

    def operations(self, principal):
        return sorted(self._grants.get(principal.id, ()))

    def require(self, principal, operation):
        if operation not in self._grants.get(principal.id, ()):
            raise PermissionError("Operation denied")

