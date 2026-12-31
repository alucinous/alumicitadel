"""Bounded authenticated direct-report messaging; no executable payloads."""
from dataclasses import dataclass
from threading import RLock

@dataclass(frozen=True)
class Message:
    sender: str
    recipient: str
    body: str

class Mailbox:
    def __init__(self, organization, sessions, capacity=1000):
        if type(capacity) is not int or not 1 <= capacity <= 10000:
            raise ValueError("Invalid capacity")
        self._org = organization
        self._sessions = sessions
        self._capacity = capacity
        self._messages = []
        self._lock = RLock()

    def send(self, token, recipient, body):
        principal = self._sessions.authenticate(token)
        if principal.kind != "agent" or not (self._org.can_delegate(principal.id, recipient, "message") or self._org.can_delegate(recipient, principal.id, "message")):
            raise PermissionError("Messaging denied")
        if not isinstance(body, str) or not body.strip() or len(body) > 8192:
            raise ValueError("Invalid message")
        with self._lock:
            if len(self._messages) >= self._capacity:
                raise RuntimeError("Mailbox full")
            self._messages.append(Message(principal.id, recipient, body))

    def receive(self, token):
        principal = self._sessions.authenticate(token)
        if principal.kind != "agent" or principal.id not in self._org.agents:
            raise PermissionError("Messaging denied")
        with self._lock:
            result = tuple(m for m in self._messages if m.recipient == principal.id)
            self._messages = [m for m in self._messages if m.recipient != principal.id]
            return result
