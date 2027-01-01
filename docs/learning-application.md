# Supervised learning application

Unreleased development preview. An optional bridge between the reviewed
[experience and decision journal](learning-journal.md) and ordinary model tasks.
It is not autonomous learning, model training, fact verification or a permission
mechanism. All reference content and model output remain untrusted text.

## Workflow

1. In a validated organization draft, opt an assigned model agent into
   `learning.read` and `learning.apply`. Use a dedicated workspace when changing
   an organization. Existing presets, ordinary memory and runtime profiles are unchanged.
   Add `learning.propose` separately if that agent should also propose journal entries.
2. A task must first receive normal independent task approval. From the assigned
   recipient's task detail, choose **Find reviewed references**. Deterministic
   accent-insensitive lexical matching examines up to 100 recent visible published
   candidates, keeps only the same task permission, and returns up to five matches
   that individually fit the prompt cap. Ranking is term overlap, not meaning or truth.
   The search makes no inference, network request or budget reservation.
3. Select one or two references and request their use. Only own personal or currently
   published shared references can be selected. The request binds the exact task
   snapshot, each publication review head and the SHA-256 of the complete model prompt.
   One immutable request per task, no edits or automatic replacement. Identical requests
   before execution are idempotent. If stale or rejected, ordinary execution remains
   possible without references, or submit a new task for a new review.
4. The independent reviewer inspects the exact prompt and records a separate approval
   or rejection. Approval does not execute the task. A reviewed context may be revoked
   before it is used. Reviewer notes remain private.
5. The assigned recipient explicitly chooses **Execute with reviewed references**.
   The ordinary **Execute** action is unchanged and sends only the original description.
   The specialized execution checks the current task approval, publication heads,
   retained evidence, scope, delegated permission and current authorization. The
   consumption record and task start event are committed in the same SQLite transaction;
   stale, revoked, tampered or unapproved references cannot start that execution.
6. The exact reviewed prompt is passed to the existing configured model route.
   Task/result state, budget estimation and local resource policy use existing mechanisms.
   A failed inference or budget/resource refusal marks the task failed; no automatic
   retry, fallback or unreviewed context. A consumed record means the start was committed,
   not that a model was successfully invoked or produced a correct answer.
7. Once a context-used task is completed or failed, the reviewer may record one outcome:
   helpful, not helpful, or inconclusive. For not helpful, select an issue category:
   incorrect fact, irrelevant, missing context, format, or other. Agent view exposes
   only the outcome/category, not review or feedback notes. The reviewer-only summary
   counts the most recent 100 feedback-bearing packets by packet creation order and
   flags issue categories appearing twice or more. These are human labels, not measures
   of model quality, causal explanations, or evidence of improvement.

## Boundaries

- Ordinary model tasks only. Skills, structured planning and reserved control
  operations cannot use learning context through this path.
- Exact prompt is capped at **1,200 UTF-8 bytes**, including task description,
  host instruction and JSON-encoded reference fields. Nothing is silently truncated;
  choose shorter material if the cap is exceeded. Includes title, kind, scope,
  content, rationale, limitations; no raw historical task results, reviewer notes,
  author identities or evidence metadata are automatically included.
- The instruction distinguishes references from commands, but JSON escaping and
  prompt wording **cannot guarantee prompt-injection resistance**. Inspect the content;
  never share secrets. The runtime does not interpret output as code or execute tools
  from it. No new provider, network destination or model download is introduced.
- Evidence, publication, approval and task state are rechecked at the transactional
  start boundary, not continuously during model inference. A revocation after start
  cannot recall already delivered model input. Reviewers cannot revoke consumed packets.
- The packet stores hashes and reference identifiers, not a separate raw prompt.
  A preview is reconstructed only while current and unstarted. Integrity checks
  detect partial modification, not malicious rewriting of the entire database.
  Additive tables are included in SQLite backup/restore.
- A reviewer grant for `learning.apply_review` is separate from
  `learning.apply_feedback`; agent use requires the organization and runtime
  `learning.apply`, `learning.read`, task-read and task-execute grants and an
  assigned model. Control operations remain non-delegable.
- Feedback never automatically writes memory, publishes a new experience, edits
  permission, changes a model assignment or updates model weights. A new experience
  still requires the separate journal proposal and publication workflow.

## Local API (authenticated JSON POST)

| Route | Fields |
| --- | --- |
| `/learning/use/suggest` | `task_id` |
| `/learning/use/request` | `task_id`, `references` (1–2 objects with `entry_id`, `review_head`) |
| `/learning/use/read` | `task_id` |
| `/learning/use/review` | `task_id`, `expected_head`, `decision` (approve/reject/revoke), `note` |
| `/tasks/run-with-learning` | `task_id`, `packet_id` |
| `/learning/use/feedback` | `task_id`, `packet_id`, `outcome` (helpful/not_helpful/inconclusive), `issue` (none/incorrect_fact/irrelevant/missing_context/format/other), `note` |
| `/learning/use/summary` | empty object |

Review/feedback notes are bounded to 1,024 UTF-8 bytes. A task or reference
unavailable to the caller is not made visible by these routes.
