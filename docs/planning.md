# Supervised planning (experimental)

A plan is an immutable proposal with up to eight steps and explicit
dependencies. All assignments remain within the coordinator's direct reporting
line. The planner does not obtain elevated permissions or make decisions
on behalf of a human reviewer.

## Enable in a separate workspace

The feature is opt-in for organization roles. In the dashboard editor add
`plan.manage` to the coordinator, and add `plan.propose` to both that coordinator
and a chosen direct-report planning agent if AI proposals are desired. Both
sender and recipient still need every task permission delegated to the recipient.
Save and export the organization, then initialize a new dedicated workspace
from the JSON export. Existing profiles, organization bindings and presets
remain unchanged; do not edit the organizational fingerprint of a live database.

Example configuration:

| Agent | Manager | Permissions |
| --- | --- | --- |
| lead | none | plan.manage, plan.propose, research, skill.word_count |
| worker | lead | plan.propose, research, skill.word_count |
| analyst | lead | research, skill.word_count |

Run the host as usual; for AI plans choose an explicitly installed local Ollama
model and a trusted daemon with cloud access disabled. Use an appropriate
profile and accounting allowance, e.g. 24,000 tokens for a disposable evaluation.
The default mock model does not generate useful structured proposals. Manual
planning works with the offline mock.

## Lifecycle

1. The coordinator connects with their own agent session and opens **Plans**.
   They can create a manual plan with up to eight steps, or request an AI
   proposal from an authorized direct report. Select explicitly allowed
   recipient/permission pairs for the proposal.
2. For an AI proposal, the request creates an ordinary **pending** planning
   task. The independent human reviewer approves that task and the assigned
   planner explicitly executes it. Model inference uses existing model routing,
   token reservations, RAM preflight and serialized generation when configured.
   No inference is triggered by creating a plan request.
3. The coordinator explicitly imports a completed planning task's result.
   The result must be a bounded JSON object with only a `steps` field; model
   proposals are limited to three steps. The model selects short assignment IDs; the host resolves those IDs to the exact per-request recipient/permission pairs. The Ollama adapter requests structured JSON with temperature zero for planning only. Invalid JSON, extra fields, forbidden
   assignments, cycles or unknown dependencies are rejected. A malformed
   proposal remains an unimported draft and can be discarded. Discard does
   **not** cancel the separate planning task, which has its own lifecycle.
4. Review the pending **plan** with the human reviewer session. Reject or
   approve it. Approval does not create or run a step.
5. The coordinator submits a ready step explicitly. A step becomes eligible
   only when all prerequisite tasks are independently approved and completed.
   SQLite creates the pending task, its submitted event and its unique
   plan/step link in one transaction. Duplicate requests are rejected.
6. Inspect and approve that task independently, then execute it as its own
   assigned agent. Repeat for later steps. A failed or rejected prerequisite
   blocks dependent steps; no automatic retry, reassignment, budget release
   or plan mutation. Independent branches remain eligible.

Plan details and history are visible only to the owning coordinator and
trusted reviewer. Recipients continue to see their assigned ordinary tasks.
No automatic injection of previous results, private memory, credentials or
external sources into the proposal or step descriptions occurs. Dependencies
express ordering, not transfer of data. Use existing authorized communication
and approved memory mechanisms when needed.

## Limits and security

- Objective: up to 512 UTF-8 bytes. Step description: up to 1,200 UTF-8 bytes.
  Up to eight manual steps, three model steps and sixteen explicitly allowed
  proposal assignments. The entire generated planning prompt fits the existing
  1,200-byte low-memory input limit; reduce objective/assignments if it does not.
- Every step ID is unique and every dependency must exist in an acyclic graph.
  No task permission can be expanded by model output. Control namespaces
  (`plan.*`, `task.*`, `org.*`, `memory.*`, `mail.*`, `budget.*`, etc.)
  are not executable plan steps. Skills must be registered and granted.
- The plan definition cannot be edited after submission. Propose a new plan
  if the objective or steps change. The reviewer can reject a pending plan,
  and the owner can discard an unimported proposal. Approved plans do not
  support cancellation or rerun in this version.
- The list is limited to the latest 100 visible plans, with no pagination yet.
  Plan events are bounded in API output; persisted data remains in SQLite.
- All model text remains untrusted and must be inspected by the reviewer.
  Valid structure and a successful task do not establish factual correctness.
  The trusted local host is not an operating-system sandbox.

## Local synthetic model acceptance

From this development source directory, with a trusted cloud-disabled Ollama
daemon and the exact installed model:

```powershell
python -m tools.live_planning_smoke --ollama-model qwen2.5:3b
```

The tool uses two synthetic bilingual objectives, fresh disposable databases,
independent sessions, bounded token accounting, a strict dependency quality gate,
and deterministic text-only word-count tasks. It reports outcomes and
timing without logging proposal text or credentials. The CI workflow downloads
the public model only on its disposable runner; the application never does.
The small evaluation is not a general benchmark, and does not validate
performance on an individual user's hardware.

Initial CI found two temporary SQLite test connections left open on Windows and two real model proposals selecting unauthorized assignments. The import correctly refused both ([first evaluation](https://github.com/alucinous/alumicitadel/actions/runs/53206008862)). The follow-up closes fixture connections and uses constrained JSON plus host-resolved assignment IDs; acceptance criteria remain unchanged. See [Ollama structured outputs](https://docs.ollama.com/capabilities/structured-outputs).
