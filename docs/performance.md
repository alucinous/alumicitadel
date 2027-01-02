# Agent performance and supervised improvement

Unreleased development preview. The reviewer-only dashboard **Performance** section
uses existing independently approved terminal model tasks and durable task-linked
accounting; it never invokes a model, spends tokens, edits a route, or verifies a claim.
Existing Beta 2, presets and runtime profiles remain unchanged.

## Inspect and score

1. Execute an ordinary approved model task (with or without separately approved
   [learning references](learning-application.md)).
2. In the reviewer session, refresh Performance. The report scans at most 100 recent
   terminal tasks by **task creation order**, excluding skills and reserved operations.
   Missing/inconsistent records are reported; no historical model tag is reconstructed.
3. Inspect a performance record and the original task/result before recording a private
   human rubric. Each of correctness, relevance and completeness is scored **0 (not met),
   1 (partial), or 2 (met)**. Scores are human judgments, not automatically verified facts.
   Failed tasks are counted operationally but cannot be scored.
4. A score has a task, lifecycle, accounting and learning-use snapshot hash. Revision
   history is append-only through the API, with an expected prior head and a maximum
   of eight revisions (last slot reserved for withdrawal). A subsequent snapshot change
   invalidates the current score until a new independent review. A withdrawal keeps
   history but removes the score from aggregates. Private notes (1,024 UTF-8 bytes)
   appear only in reviewer detail, never in model inputs or aggregate history.
5. Compare two independently completed **root tasks** from the same sender with
   identical description and permission. Learning-context comparisons additionally
   require the same recipient and declared adapter/settings. Ordinary model-label
   comparisons require distinct Ollama tags and matching declared settings. Ordinary
   same-agent, same-adapter repeats are also supported. A rubric difference requires
   current scores for both tasks; a token/time difference is available only if the
   corresponding measurements exist on both. Output equality is not verification.

## Dashboard measurements

Group by agent, permission, execution mode and historical adapter metadata.

- **Completed / failed** outcomes are lifecycle counts, not correctness measures.
- **Rubric mean** is the mean of independently scored completed tasks on each 0–2
  dimension, with the sample count. Unreviewed or withdrawn results do not score zero.
- **Reported tokens** are provider-reported input+output accounting when available.
  Nonreported accounted tokens are conservative reservations/estimates, explicitly
  separate from actual consumption. Missing linked usage is shown separately.
- **Adapter elapsed time** is monotonic wall time around the configured adapter call
  (including transport, local inventory and response validation). It excludes budget
  reservation and model-slot preflight. **Task elapsed time** is UTC start-to-terminal
  elapsed time, which includes host overhead and possibly interruption recovery delay.
  The report shows medians of completed tasks and corresponding sample counts.
  Neither represents pure GPU inference time, peak RAM, or throughput. Historical
  missing timestamps or measurements remain unavailable.
- New task-linked model reservations record a bounded descriptor in an additive
  `model_execution_metrics` table, in the same transaction as accounting.
  Known Ollama tags and selected settings are recorded at reservation time. Tags are
  not immutable weights/version identifiers; the settings hash does not capture
  hardware, daemon state, all defaults or model weights. Mocks are identified as
  simulations; custom adapters without a known identity remain unknown. No prompts,
  generated results, credentials or URLs are copied into these metrics.
  Adapter duration is settled in the same transaction as usage. Interrupted or legacy
  reservations can lack duration. No retrospective label is assigned.

## Observational comparisons and recommendations

Matched learning observations group ordinary vs reviewed-reference execution with the
same sender, recipient, permission, declared adapter/settings and exact input. Only
current scored completed pairs count. Repeated equal prompts are counted only once per
group, using the latest terminal attempt per mode and input. Report the count, rubric
total differences and token differences when both were reported; do not interpret these
as a causal learning benefit.

For routing review candidates, group ordinary root tasks by sender, permission and
settings. Match exact input text across distinct Ollama model labels; use the latest
terminal attempt per label/input, including failures or unrated attempts, and count a
pair only when both have current human scores. A candidate needs at least **three distinct
matched inputs**, a strictly higher total rubric score on every included pair, and no
lower correctness score on any included pair. At most 20 candidates are returned, and
detected inconsistent sample records suppress candidate recommendations. A candidate is
a reason to inspect those observations, not proof of better model performance. Selection
bias, hardware differences, stochastic sampling, model tag updates, reviewer subjectivity,
failed/unreviewed runs outside pairs, and differing agents can confound the comparison.
Never rank models from unrelated tasks or automatically change the active profile.

To evaluate Qwen and Nemotron, install the models separately on a trusted local
cloud-disabled Ollama daemon, assign their declared tags to two agents using a validated
profile in a dedicated workspace, and submit matching synthetic tasks with separate
approvals. Independently score outputs; inspect reported/estimated usage, latency and
matched pairs. The existing `audit-models` CLI remains a separate synthetic model
comparison, not a universal benchmark. No model download or paid provider is introduced
by Performance itself.

## API (authenticated JSON POST)

Reviewer operations require human membership and `task.read` + `performance.read`.
Writing a rubric additionally requires `performance.review`. Control permissions
cannot be delegated as tasks or model routing keys.

| Endpoint | Fields |
| --- | --- |
| `/performance/summary` | empty object |
| `/performance/read` | `task_id` |
| `/performance/review` | `task_id`, `expected_head` (null for first review), `scores` (object with correctness/relevance/completeness integers 0–2, or null to withdraw), `note` |
| `/performance/compare` | `first_task_id`, `second_task_id` |

The integrity scope is local consistency checking, not signatures or protection against
a database administrator rewriting all data. The tables are included in normal SQLite
backup and restore. No automatic rubric, memory update, provider selection, additional
task execution, score-based permission changes or model training.
