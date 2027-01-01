"""Local, ephemeral bearer sessions for trusted administrator provisioning."""
from dataclasses import dataclass
import hashlib
import secrets
import time
from threading import RLock

@dataclass(frozen=True)
class Principal:
    id: str
    kind: str

class Sessions:
    def __init__(self):
        self._sessions = {}
        self._lock = RLock()

    def issue(self, principal, ttl=900):
        # Only trusted application administrators may call this method.
        if not isinstance(principal, Principal) or not isinstance(principal.id, str) or not principal.id.strip() or principal.kind not in ("human", "agent"):
            raise ValueError("Invalid principal")
        if type(ttl) is not int or not 1 <= ttl <= 3600:
            raise ValueError("Invalid session lifetime")
        token = secrets.token_urlsafe(32)
        with self._lock:
            now = time.monotonic()
            self._sessions = {k:v for k,v in self._sessions.items() if v[1] > now}
            if len(self._sessions) >= 4096:
                raise RuntimeError("Session capacity reached")
            self._sessions[self._digest(token)] = (principal, now + ttl)
        return token

    @staticmethod
    def _digest(token):
        if not isinstance(token, str) or not 1 <= len(token) <= 128:
            raise PermissionError("Invalid session")
        try:
            return hashlib.sha256(token.encode("ascii")).digest()
        except UnicodeEncodeError:
            raise PermissionError("Invalid session") from None

    def authenticate(self, token):
        with self._lock:
            key = self._digest(token)
            entry = self._sessions.get(key)
            if entry is None or entry[1] <= time.monotonic():
                self._sessions.pop(key, None)
                raise PermissionError("Invalid session")
            return entry[0]

    def remaining_ms(self,token):
        with self._lock:
            key=self._digest(token)
            entry=self._sessions.get(key)
            now=time.monotonic()
            if entry is None or entry[1]<=now:
                self._sessions.pop(key,None)
                raise PermissionError("Invalid session")
            return max(0,int((entry[1]-now)*1000))

    def revoke(self, token):
        with self._lock:
            self._sessions.pop(self._digest(token), None)

