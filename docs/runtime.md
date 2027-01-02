# Experimental runtime: operational notes

The reviewer-only `POST /history/task` endpoint accepts `task_id` and requires both `history.read` and `task.read`. The dashboard shows up to 100 recent lifecycle events for that task in chronological order, including actor, action and recorded timestamp (null for legacy events). It never returns task descriptions, model responses, memory bodies or session tokens. Truncation is explicit. This is local diagnostic metadata, not tamper-proof auditing.

## Permission model

Organization delegation grants and runtime policy grants are separate. Delegation requires a direct reporting relationship and permission on both agents; runtime policy denies any operation that lacks an explicit grant.

| Operation | Required runtime grant | Additional check |
|---|---|---|
| Submit task | task.submit | Registered agent and delegation rule |
| Approve/reject | task.approve / task.reject | Independent configured human |
| Execute | task.execute | Assigned recipient, approved task and valid delegation |
| Read/list tasks | task.read | Sender, recipient or configured human |
| Recover interrupted task | task.recover | Configured human, running state and exclusive execution lease |
| Send message | mail.send | Both agents have message permission and a direct reporting relation |
| Peek mail | mail.read | Registered recipient with message permission |
| Acknowledge | mail.ack | Own existing delivery |
| Write memory | memory.write | Configured independent human; known owner or shared |
| Read memory | memory.read | Agent also has organization permission; own and shared records only |

When models are configured, the gateway rejects manual start/complete/fail transitions even if legacy grants exist. The trusted executor starts and finalizes the task; expiration or revocation after start does not interrupt an already authorized inference. This avoids losing a result due solely to session expiry. If the host crashes mid-inference or SQLite fails during finalization, an authorized human may recover an orphaned running task as failed. Never automatically retry an ambiguous request.

The runtime without models maintains the earlier manual task API; do not expose that mode alongside managed execution against the same database. Use one trusted configuration per database. All identity/session provisioning is host-only, and sessions are ephemeral.

## Accounting

A reservation is the UTF-8 prompt byte count plus 512 for output. SQLite reservations serialize concurrent requests and persist across runtime restarts. Ollama reports prompt_eval_count and eval_count when available; validated counts replace the reservation. Failed, interrupted, or unmetered requests retain the estimated charge. If the reported charge exceeds available budget, subsequent requests are blocked.

This is **not a strict provider token ceiling or financial accounting system**: tokenizers, model templates, system prompts and server behavior can differ from the estimate. The configured shared budget cannot be silently changed by restarting; use a fresh database for a new isolated experiment. Usage summaries are host-only and contain agent/model identifiers and counts, not prompts or credentials.

## Messaging and memory

Peek persists messages until the recipient acknowledges them. Messages may be delivered more than once, so consumers should treat delivery IDs as idempotency keys. Acknowledgement removes the message; there is no retained message-history table. The policy-controlled runtime disables destructive receive. The queue is limited to 1,000 records; message and memory text are limited to 8,192 characters. Memory reads return up to 100 recent records; memory storage itself is not yet capped or encrypted. Memory is not automatically inserted into model prompts.

## Trust boundary

Model adapters are installed and selected exclusively by trusted host code. Output is data, not instructions for shell, browser, filesystem or arbitrary tools. The fixed mock subprocess has a timeout, reduced environment and temporary working directory; it still runs with the same OS user privileges and can access resources permitted to that user. It is not approved for arbitrary untrusted scripts. The Ollama adapter communicates with a local service, not a sandboxed worker.

Keep SQLite files accessible only to the trusted host, back up before upgrading, and do not reuse agent IDs across unrelated organizations in an existing database. Audit events currently cover task lifecycle and gateway denials, not every mailbox/memory action. Production credential management, multi-tenant authorization, encrypted storage, automated crash reconciliation and production isolation remain open.

## Validation

The offline demo and regression suite run on Python 3.11+. A real Ollama smoke test is optional, explicitly selected by the operator, and not part of the offline suite. The [separate Linux live-service CI](https://github.com/alucinous/alumicitadel/actions/runs/53043645931) verified real CPU inference using a small test model; this does not establish support for any particular operator machine or model.

## Optional deterministic skills and evidence checking

Skills are disabled by default. To opt in, pass `skills=builtin_skills()` (from `alumicitadel.skills`) when creating the managed runtime. A skill is selected by the approved task's permission, not by text returned from a model. Both ends of the delegation must have that exact organization permission, the worker must have `task.execute` and an explicit runtime grant for the skill, and the human must approve the task. Unregistered or disabled skills fail without falling back to inference.

The initial built-ins are `skill.word_count` and `skill.verify_evidence`. The latter accepts JSON containing `sources` (1–8 objects of the form `{"id":"s1","text":"supplied source text"}`) and `evidence` (1–32 objects of the form `{"source_id":"s1","quote":"source text"}`). It checks literal presence in the provided source, reporting offsets in Python Unicode characters. Source entries may optionally contain `origin` (a supplied label or locator, never fetched) and `expected_sha256` (a lowercase SHA-256 digest of exact UTF-8 source text). The report includes computed source fingerprints and whether a supplied digest matched; mismatched digests and duplicate JSON keys are rejected. It explicitly marks source authenticity and claim truth as unverified. A fingerprint proves consistency with supplied bytes, not external authenticity. Human review is always required; no external fetching or memory writing is performed. Deterministic skills do not consume model budget.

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

GET `/health` returns only service status; GET `/` and two fixed asset routes serve the local dashboard. API operations are POST with `Content-Type: application/json` and `Authorization: Bearer [session token]`. Fields must match exactly:

| Route | JSON fields |
|---|---|
| /tasks/submit | recipient, permission, description |
| /tasks/approve, /tasks/reject, /tasks/read, /tasks/run, /tasks/recover | task_id |
| /tasks/list, /session, /organization/list, /budget/status | empty object |
| /mail/send | recipient, body |
| /mail/peek, /memory/read | empty object |
| /mail/ack | delivery_id (integer) |
| /memory/write | owner (agent ID or null), body |

Successful operations return JSON with a `data` field. Permission denials return a generic 403; invalid requests return a generic 400; unavailable operations return a generic 409. The transport delegates authorization to the runtime. The model output is returned as text without execution.

For n8n on the same host and network namespace, an HTTP Request node can target these local endpoints using role-specific bearer credentials issued by the host. Do not share the reviewer credential with an agent workflow. The trusted reviewer must approve independently. The HTTP contract is tested; [live n8n 3.7.9 Linux CI](https://github.com/alucinous/alumicitadel/actions/runs/53043645931) passed credential/workflow import, submission, denial before approval, independent approval, execution and listing on a disposable same-network-namespace instance. Docker-based n8n may run in a separate network namespace and cannot use this loopback endpoint directly without a separately designed trusted transport. Do not change the server to bind to all interfaces or add a public tunnel. TLS, rate limiting, concurrent request scheduling, production authentication and remote access are not implemented.

## Execution leases and recovery

Managed runtimes keep a per-task OS file lock from just before starting until finalization. A second worker or reviewer cannot claim a live task. If the worker process exits, the operating system releases the lock; an independently authenticated reviewer with `task.recover` may mark a running task failed, recording an `interrupted` event. Recovered tasks cannot run again and any ambiguous model reservation remains charged. The reviewer must submit a new task for a deliberate retry.

Stop all pre-lease versions before upgrading. Keep the SQLite database and its adjacent `.leases` directory together on a trusted **local** filesystem (not NFS or a sync folder). Never delete lease files while any runtime may be active. Locks coordinate cooperating runtimes only; they are not a security boundary against an untrusted OS user. A hung but still running process retains its lease. There is no automatic expiry or re-execution.

## Optional Docker mock isolation

If you already have a trusted Python Linux image in a local Docker engine, find its immutable image ID using `docker image ls --no-trunc`. Explicitly opt into the fixed mock worker:

```bash
python -m alumicitadel.demo --docker-image sha256:YOUR_64_HEX_IMAGE_ID
```

The adapter uses the local daemon, an immutable local image ID and `--pull never`. It requests no network, no host mounts, read-only root, nonroot user, dropped capabilities, no-new-privileges, limited CPU/memory/PIDs and a small temporary filesystem. It refuses to fall back to an ordinary process if Docker is unavailable. A failed or timed-out run attempts cleanup of only its own uniquely named container; check the local engine if cleanup fails. It runs a fixed mock, not Ollama or arbitrary registered skills. Container isolation depends on engine/kernel/image integrity; Docker is not a guarantee against malicious code. The [Linux GitHub Actions integration smoke](https://github.com/alucinous/alumicitadel/actions/runs/53043254726) ran the restricted worker against a real Docker engine and a public CI test image. Your Windows Docker engine and arbitrary workloads remain unvalidated.

## Ollama inventory and transport

```bash
python -m alumicitadel.demo --ollama-check qwen2.5:3b
python -m alumicitadel.demo --ollama qwen2.5:3b
```

The first action checks only the local daemon inventory and exits nonzero when unavailable or the exact model name is absent. The second deliberately requests inference. Neither downloads a model. The daemon is trusted; check its own configuration to ensure it does not forward to a remote provider. Automated tests exercise the actual loopback HTTP contract using a local synthetic server, including usage metrics, not an installed language model.

## Local dashboard

Run `python -m alumicitadel.host --db citadel-demo.sqlite3` in a private interactive terminal. It creates a dedicated sample organization with lead, worker and reviewer identities and prints separate ephemeral bearer sessions to that terminal. They expire after one hour. Do not record the terminal or paste credentials into issue reports. Closing/restarting the host invalidates sessions, but the dedicated database and leases persist.

Open http://127.0.0.1:8765/ in a local browser. The dashboard accepts only explicitly issued tokens, retains the active token in volatile page memory rather than browser storage, and renders user/model text via text nodes. A same-host origin is allowed; cross-origin requests, unexpected Host headers, framing, arbitrary asset paths and credential issuance over HTTP remain blocked. The lead can submit to direct reports, human reviewers can approve/reject or recover interrupted tasks, and assigned workers can execute approved tasks. The reviewer can inspect the budget. The task view is capped at 100 recent entries; the separate draft editor does not modify active organizations; the service is not a production identity system or complete observability service.

`org.read` grants access to basic hierarchy metadata; `budget.read` additionally requires a configured human account. The dashboard's buttons are convenience controls, never the authorization boundary. The HTTP contract and security headers are regression-tested. The same Linux CI integration smoke used a real Chrome browser to submit, approve, execute, inspect results, check literal rendering of untrusted text and check responsive width; a screenshot is available in the run artifacts.

Use the inactive sample workflows in [integrations/n8n](../integrations/n8n/README.md) for a same-namespace n8n preview. Import/run passed in disposable same-namespace Linux CI; the operator installation is not yet validated. The Docker engine, Docker-based n8n networking and Ollama model execution require separate runtime validation.

## Organization drafts and custom hosts

A configured human reviewer with `org.edit` can read and save the persistent draft via `/organization/draft` and `/organization/draft/save` (revision and organization fields). Save validates the hierarchy, IDs, reserved reviewer identity, role/permission bounds and optimistic revision. The browser editor adds, edits, reassigns and removes draft agents; it can export a saved JSON. Neither a draft nor an export changes active agent identities, assignments, policies, tasks or sessions. Start a new dedicated database with the export and `--organization`. The sample host fingerprints the organization and prevents opening its database with a different one. Unbound nonempty databases are now refused, even for the default host. Keep old files unchanged and use a new dedicated database unless a separate migration has been reviewed. Unexpected SQL triggers/views are refused by the sample host. The host derives conservative operation grants from configured hierarchy and known permissions; it does not authorize arbitrary plugins.

## Opt-in external research

Example startup:

```bash
python -m alumicitadel.host --db research-demo.sqlite3 --research-url https://example.com/
```

The exact URL must be configured by the trusted host. The organization must permit `skill.fetch_source` at both ends of delegation; the worker additionally needs its explicit runtime grant (the sample host grants it only when research is enabled). Submit a task with this permission and the exact URL as its description. A configured human must review and approve it before the worker executes it. There is no automatic search, URL expansion, model-selected browsing, redirect, proxy, cookie, credential, query-string or arbitrary port support. The fixed subprocess has a 20-second wall timeout. The downloader rejects non-public DNS results, pins the numeric address, verifies TLS for the hostname, restricts MIME types and bounds response bytes. HTML is reduced to basic text (not a rendered webpage); the report includes raw and extracted-text SHA-256 fingerprints, a capture timestamp and truncation flag. Source and claim authenticity remain unverified; external content is untrusted data and must never be treated as executable instructions. No source is automatically written to memory. The host's exact allowlist is deliberately limited; this is not a general-purpose browser or complete SSRF security boundary. Public retrieval can fail due to DNS, certificates, server response, or network policy. Review and respect source terms.

## Resource monitoring and operational history

Reviewer-only `monitor.read` and `history.read` grants enable dashboard resource samples and the latest 100 task events plus 100 security events. Metrics include cumulative host-process CPU time since runtime start, peak host-process RSS where supported, database/sidecar bytes, free volume space, task states, pending mail and memory count. They do not measure child/container or Ollama CPU/RAM, GPU utilization or system-wide load. Existing task events retain an unknown timestamp; newly recorded events carry UTC timestamps. History omits task descriptions, results, credentials and source contents. It is ordinary local SQLite history, not immutable forensic logging.


## Operator setup, follow-ups and snapshots

See [operator guide](operator-guide.md). Packaged presets are generic, never
automatically activated by the draft editor. Linked follow-up tasks use
`/tasks/delegate` with the normal submission fields plus `parent_id`. The
sender must be the recipient of an approved or completed parent task and
still hold the direct delegation permission. Approval is independent; no
parent data, visibility, automatic scheduling or execution is inherited.

`/organization/presets` requires an independent human with `org.edit`.
`/monitor/samples` requires an independent human with `monitor.read`. Host
snapshots are bounded at 100, collected only on authorized refresh. No
external-process, container, GPU, or remote monitoring is implied.

The optional persistent per-agent estimate ceiling is checked within the same
SQLite reservation transaction as the global ceiling. A cap does not guarantee
a provider's reported count stays below it; overage blocks later reservations.
Agent/session/model configuration remains trusted host-controlled. Backup and
restore are explicit operator commands, not HTTP operations. Use a stopped
host, a new destination, and the original organization and budget settings.


## Alpha hardening

The CLI host and explicit snapshot commands acquire a cooperative workspace
lease. They cannot overlap for the same resolved database when all processes
use this version. Existing per-task execution leases are unchanged.
Do not remove lock files while in use. The low-level trusted embedding API
does not automatically hold a host lease: embedders must manage lifecycle,
and backups must be made while their runtimes are stopped.

Snapshots from trusted databases can be restored with an independently saved
SHA-256; the command denies mismatch and existing destinations. It refuses
unexpected triggers/views and unbound database files. No integrity mechanism
authenticates data from an untrusted producer.

The source-capture alpha uses only vetted public IPv4 connections (DNS results
are checked for non-public addresses, including IPv6; IPv6-only sources are
unsupported). The parent process revalidates exact report fields, the UTC
timestamp, the text digest and all mandatory unverified/review flags.
The raw digest records capture-time bytes, not a claim of source authenticity.
Persistent task mode holds task bodies in SQLite rather than duplicating them
indefinitely in the process; the in-process event cache is limited to 1,000.
The on-disk task/security history remains unbounded; monitor storage and
archive workspaces intentionally. No production DoS protections are implied.

## Bounded resilience acceptance

Use [the offline resilience check](resilience.md) for disposable parallel task,
message, plan and interruption scenarios. The low-memory model lease protects
cooperating runtimes sharing the same resolved database; it does not schedule
other databases or external model callers. The HTTP host remains serial.
Unknown linked usage is retained on terminal failure or independent recovery.
