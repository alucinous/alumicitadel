# Operational resilience — development preview

Run with the same Python environment used for AlumiCitadel:

```powershell
python -m alumicitadel resilience-check
```

The command requires no workspace, credentials, service, model download or network.
It creates disposable databases in a temporary directory, runs fixed synthetic
fixtures, cleans up, and emits JSON with individual pass/fail outcomes and an
overall `requested_checks_passed` gate (nonzero exit on failure). It does not
modify an operator workspace. The largest thread pool has four workers; the
crash fixture uses one fixed Python child with a 20-second timeout. The mock
adapter returns synthetic text; plan scenarios use the existing trusted
process-mock worker. No arbitrary commands or tools are executed from model text.

| Scenario | Required outcome |
| --- | --- |
| Parallel task execution | 24 independently approved tasks across four trusted runtime objects, one database, four observed overlapping mock calls, exactly one start/complete and accounted usage per task |
| Duplicate execution | Four attempts on one task, exactly one model invocation |
| Budget contention | Six attempts, three admitted and three denied; global and agent estimate ceilings enforced |
| Mail/restart | 40 concurrent deliveries with unique IDs, correct recipient, explicit acknowledgement and private/shared memory isolation after restart |
| Business plan | Company leadership, two parallel prerequisites and a final dependent task |
| Research plan | Research lab, same independently supervised dependency pattern |
| Development plan | Game studio, technical lead and developer/quality roles |
| Sports club plan | Coaching lead, performance analyst and scout roles |
| Hostile model proposal | Out-of-scope assignment denied, no derived task submitted |
| Crash/recovery | Child exits after reserving usage, human recovery closes the reservation conservatively, backup restores the failed task and retained charge |

All plan fixtures exercise competing step submission, independent planning and
task approval, blocked dependencies, explicit execution and a runtime restart.
They use original synthetic task descriptions, not actual company, research,
game or sports data. A completed plan means the lifecycle completed, not that
its advice is factually correct.

## Hardening and boundaries

- Low-memory generation and semantic embeddings now share a nonblocking
  cooperative file lease **per resolved database path**. The in-process lock
  remains, and the RAM preflight occurs while holding both. Lease contention
  refuses the model call without creating a reservation. If an approved task
  already entered execution, the existing terminal-failure behavior remains.
  Embedding requests fail without creating a task. No automatic retry or fallback.
- Different database files, unrelated software, direct model-server callers,
  non-cooperating older versions, and aliases such as hard-linked DB paths are
  not covered by this lock. The CLI host still takes its exclusive workspace
  lease. These locks are not OS isolation or an Ollama-wide scheduler.
- On terminal failure, any still-open reservation linked to that task and agent
  becomes an interrupted estimate in the same transaction as the failure event.
  Settled rows and unrelated reservations are not altered. Unknown usage is
  never refunded. If the terminal database write itself fails, the task remains
  running and the existing independent reviewer recovery applies. Historical
  failed-task reservations from older versions are not silently rewritten.
- Budget totals, per-agent caps and recovery counts are taken in a single SQLite
  read snapshot. Monitor task/mail/memory counts and read-only backup inspection
  counts likewise share a read transaction. RAM, disk bytes and CPU remain
  advisory observations, not atomic system-wide measurements.
- Estimates are not hard model token caps. Actual reported usage can exceed a
  reservation; future calls are then blocked according to the existing policy.
- Model output remains untrusted data. Structural proposal validation and
  workflow authorization are tested; no claim of general resistance to prompt
  injection or protection against arbitrary code in a trusted host adapter.

## Interpreting results

The CLI reports per-case wall-clock duration, operation counts, host-process
peak RSS (where available), and database size for the parallel workload. These
are diagnostic observations, not SLOs or a benchmark of Ollama, GPU, n8n or
Windows operator performance. The HTTP server remains deliberately serial;
the bounded parallel workload invokes trusted runtime APIs directly, not
concurrent HTTP requests. Existing live integrations and installed-wheel tests
are separate CI gates. Re-run the command on the target machine before making
an operator-acceptance claim. Avoid running real workloads on this preview or
exposing the local API publicly.
