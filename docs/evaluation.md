# Evaluation (unreleased development preview)

From the source checkout or an independently installed development wheel:

```bash
python -m alumicitadel evaluate
```

This command runs six synthetic governance scenarios using separate temporary
SQLite databases and the existing mock worker. It does not accept a workspace
path, start a service, make network requests or modify operator data.

| Scenario | Expected outcome |
|---|---|
| Independent approval and trace | Worker denied before reviewer approval; ordered execution trace |
| Rejected task | No execution and no token reservation |
| Recipient and memory scope | Private memory separated; mailbox acknowledgment restricted |
| Budget refusal | Insufficient budget blocks execution |
| Linked task | Follow-up requires its own reviewer approval |
| Restart | Completed results and token accounting persist; no automatic replay |

Optional local-model checks:

```bash
python -m alumicitadel evaluate --ollama-model qwen2.5:3b
```

Start the trusted loopback Ollama daemon separately and install the desired
model in advance. Configure the daemon to disable cloud access for offline
operation. The command will not pull models, try other providers, or proceed
if the governance checks fail or the specified local inventory entry cannot
be confirmed. Every model check also uses the runtime's normal approval and
budget lifecycle in a separate temporary database. The trusted synthetic
harness simulates reviewer approval; this is not a user approval bypass for
existing workspaces.

Three fixed prompts test a single word, arithmetic and an exact short code.
Outputs are compared after trimming surrounding whitespace. This is an
instruction-following smoke test, not a measure of general model quality.
Model nondeterminism may cause an expected-output mismatch.

The versioned JSON report contains individual case outcomes, elapsed
milliseconds, aggregate governance results, accounted tokens (actual when
known, otherwise reserved), reported tokens (zero contribution when unknown),
and a final requested-checks status. It excludes actual prompts, model
responses, session secrets and filesystem paths. A nonzero exit status means
at least one requested check failed or was skipped. A failed or mismatched
model case does not change the independently measured governance outcomes.
No result certifies production safety. Timings vary across machines.

## Bilingual local-model audit

```bash
python -m alumicitadel audit-models --ollama-model qwen2.5:3b --ollama-model nemotron-3-nano:4b
```

Specify one or two distinct installed local tags. After the six governance
checks, each selected model receives three English and three Portuguese
synthetic checks through a disposable independently approved runtime.
Requests ask for a 2,048-token context, a 512-token output cap, thinking
disabled, and immediate unload after each case. These are requests to the
trusted daemon, not proof of its enforcement. Timings include model loading
and task execution. No fallback, pull, cloud use or custom prompt input is
allowed. Model responses and thinking are not included in the report. Empty
or explicitly truncated final responses are failures. Language-specific
exact-match counts are not general intelligence or translation benchmarks.
See [NVIDIA model audit](nvidia-model-audit.md).
