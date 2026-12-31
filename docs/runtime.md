# Experimental runtime: operational notes

## Permission model

Organization delegation grants and runtime policy grants are separate. Delegation requires a direct reporting relationship and permission on both agents; runtime policy denies any operation that lacks an explicit grant.

| Operation | Required runtime grant | Additional check |
|---|---|---|
| Submit task | task.submit | Registered agent and delegation rule |
| Approve/reject | task.approve / task.reject | Independent configured human |
| Execute | task.execute | Assigned recipient, approved task and valid delegation |
| Read task/result | task.read | Sender, recipient or configured human |
| Send message | mail.send | Both agents have message permission and a direct reporting relation |
| Peek mail | mail.read | Registered recipient with message permission |
| Acknowledge | mail.ack | Own existing delivery |
| Write memory | memory.write | Configured independent human; known owner or shared |
| Read memory | memory.read | Agent also has organization permission; own and shared records only |

When models are configured, the gateway rejects manual start/complete/fail transitions even if legacy grants exist. The trusted executor starts and finalizes the task; expiration or revocation after start does not interrupt an already authorized inference. This avoids losing a result due solely to session expiry. If the host crashes mid-inference or SQLite fails during finalization, a running task may require manual repair; never automatically retry an ambiguous request.

The runtime without models maintains the earlier manual task API; do not expose that mode alongside managed execution against the same database. Use one trusted configuration per database. All identity/session provisioning is host-only, and sessions are ephemeral.

## Accounting

A reservation is the UTF-8 prompt byte count plus 512 for output. SQLite reservations serialize concurrent requests and persist across runtime restarts. Ollama reports prompt_eval_count and eval_count when available; validated counts replace the reservation. Failed, interrupted, or unmetered requests retain the estimated charge. If the reported charge exceeds available budget, subsequent requests are blocked.

This is **not a strict provider token ceiling or financial accounting system**: tokenizers, model templates, system prompts and server behavior can differ from the estimate. The configured shared budget cannot be silently changed by restarting; use a fresh database for a new isolated experiment. Usage summaries are host-only and contain agent/model identifiers and counts, not prompts or credentials.

## Messaging and memory

Peek persists messages until the recipient acknowledges them. Messages may be delivered more than once, so consumers should treat delivery IDs as idempotency keys. Acknowledgement removes the message; there is no retained message-history table. The policy-controlled runtime disables destructive receive. The queue is limited to 1,000 records; message and memory text are limited to 8,192 characters. Memory reads return up to 100 recent records; memory storage itself is not yet capped or encrypted. Memory is not automatically inserted into model prompts.

## Trust boundary

Model adapters are installed and selected exclusively by trusted host code. Output is data, not instructions for shell, browser, filesystem or arbitrary tools. The fixed mock subprocess has a timeout, reduced environment and temporary working directory; it still runs with the same OS user privileges and can access resources permitted to that user. It is not approved for arbitrary untrusted scripts. The Ollama adapter communicates with a local service, not a sandboxed worker.

Keep SQLite files accessible only to the trusted host, back up before upgrading, and do not reuse agent IDs across unrelated organizations in an existing database. Audit events currently cover task lifecycle and gateway denials, not every mailbox/memory action. Production credential management, multi-tenant authorization, encrypted storage, crash recovery and enforced network/filesystem isolation remain open.

## Validation

The offline demo and regression suite run on Python 3.11+. A real Ollama smoke test is optional, explicitly selected by the operator, and not part of CI.

## Optional deterministic skills and evidence checking

Skills are disabled by default. To opt in, pass `skills=builtin_skills()` (from `alumicitadel.skills`) when creating the managed runtime. A skill is selected by the approved task's permission, not by text returned from a model. Both ends of the delegation must have that exact organization permission, the worker must have `task.execute` and an explicit runtime grant for the skill, and the human must approve the task. Unregistered or disabled skills fail without falling back to inference.

The initial built-ins are `skill.word_count` and `skill.verify_evidence`. The latter accepts JSON containing `sources` (1–8 objects of the form `{"id":"s1","text":"supplied source text"}`) and `evidence` (1–32 objects of the form `{"source_id":"s1","quote":"source text"}`). It checks literal presence in the provided source, reporting offsets in Python Unicode characters, and explicitly marks source authenticity and claim truth as unverified. Human review is always required; no external fetching or memory writing is performed. Deterministic skills do not consume model budget.

A custom registry accepts only host-provided trusted Python callables. It does not discover packages, accept executable code from users, launch tools based on model output, or impose an OS sandbox on registered callables. Do not register arbitrary untrusted plugins.

## Experimental local JSON API

The trusted host can use `alumicitadel.local_api.create_server(runtime, port=8765)` with a managed runtime. Run the server explicitly:

```python
from alumicitadel.local_api import create_server

# runtime must be configured by trusted host code as above.
with create_server(runtime, port=8765) as server:
    server.serve_forever()
```

The default binding is strictly IPv4 loopback, `127.0.0.1`; it is intentionally single-threaded and accepts only JSON requests with a body of at most 65,536 bytes. It does not provision sessions. Agents and reviewers must get separate sessions from the trusted host. No request payload or bearer token is logged by the default handler.

GET `/health` returns only service status. All other routes are POST with `Content-Type: application/json` and `Authorization: Bearer [session token]`. Fields must match exactly:

| Route | JSON fields |
|---|---|
| /tasks/submit | recipient, permission, description |
| /tasks/approve, /tasks/reject, /tasks/read, /tasks/run | task_id |
| /mail/send | recipient, body |
| /mail/peek, /memory/read | empty object |
| /mail/ack | delivery_id (integer) |
| /memory/write | owner (agent ID or null), body |

Successful operations return JSON with a `data` field. Permission denials return a generic 403; invalid requests return a generic 400; unavailable operations return a generic 409. The transport delegates authorization to the runtime. The model output is returned as text without execution.

For n8n on the same host and network namespace, an HTTP Request node can target these local endpoints using role-specific bearer credentials issued by the host. Do not share the reviewer credential with an agent workflow. The trusted reviewer must approve independently. This is only an integration contract; n8n has not been tested against it. Docker-based n8n may run in a separate network namespace and cannot use this loopback endpoint directly without a separately designed trusted transport. Do not change the server to bind to all interfaces or add a public tunnel. TLS, rate limiting, concurrent request scheduling, production authentication and remote access are not implemented.
