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
