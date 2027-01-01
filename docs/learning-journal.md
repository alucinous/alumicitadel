# Supervised experience and decision journal

Unreleased development preview. This local, SQLite-backed journal records structured
lessons and decision rationales as references, not verified facts or executable instructions.
It is distinct from ordinary and semantic memory. No model calls, automatic proposals,
memory writes, model context injection, retries, network calls, or new runtime dependencies
are introduced.

## Operator workflow

1. In the organization editor, explicitly grant selected agents `learning.read` and
   `learning.propose` (read-only agents need only the former). Export the validated
   organization and initialize a separate workspace using the documented organization
   draft workflow. Existing presets and active organization profiles remain unchanged.
2. Complete a task through independent human task approval and normal supervised execution.
   Only an authorized sender or recipient of such a task can propose a reference.
   From the completed task, choose **Use task for learning** or enter its identifier.
3. Choose experience or decision, personal or shared scope, a title, content, rationale
   and one or more limitations. Submit the proposal. Repeating an identical normalized
   request for the same task snapshot returns the same proposal. Nothing is published yet.
4. In the independent reviewer session, register the completed task in the
   [evidence ledger](evidence-ledger.md) and review it. Retain the matching
   evidence reference only after inspecting it. A retained record is not proof.
5. Inspect the proposed content, rationale, limitations and candidate evidence.
   Record a review: request revision, reject, or publish as reference. Publication
   requires the exact retained evidence identifier and current review head in addition
   to the current learning review head. Shared publication requires a separate
   reviewer grant and explicit confirmation in the dashboard.
6. Agents may retrieve currently published references in the journal: their own personal
   entries and shared entries if they have opted in. The reviewer can see all proposals
   and the private learning review history. Agents cannot see others' pending proposals,
   private review notes or supporting evidence identifiers through this API.
7. If evidence changes or its task snapshot no longer matches, the next journal read
   suppresses the entry; its author and reviewer can see the suspended status. Republish
   only after inspecting the current retained evidence and recording another explicit
   human review. A reviewer can revoke a publication. Already delivered content cannot
   be recalled, and open pages require a refresh; there are no live invalidation pushes.

Scope is fixed in the proposal. Agents cannot edit existing proposal text; submit a new
proposal for a correction (subject to the bounded quota). Review notes stay private,
but **shared proposal content is not automatically sanitized**: never include secrets,
private task details, credentials, or personal data that is not authorized for sharing.

## Authorization and limits

- Read/propose requires both the applicable agent organization permission and runtime
  grant, plus task-read access. The managed host provisions reviewer permissions for
  `learning.read`, `learning.review`, `learning.publish` and
  `learning.publish_shared`. Publication also requires evidence-read access.
- Learning permissions are reserved control operations, not delegable tasks, planning
  steps, or model routing keys. Task approval alone cannot publish a reference.
- Every proposal links to the immutable snapshot of an independently approved,
  completed task; result and lifecycle metadata are hashed instead of copying the raw
  task result automatically into the journal.
- Limits: eight distinct proposals per author/task; 16 review revisions per proposal,
  with the final slot reserved against publication; at most 25 records per requested
  page. Title 128, content 2,048, rationale and review note 1,024 UTF-8 bytes each;
  one to eight nonblank limitations of at most 256 UTF-8 bytes each.
- Proposal and review digests, ordered review revisions and checked prior heads detect
  partial corruption and stale/concurrent reviews. They are not digital signatures
  and cannot prove authenticity against an administrator who can rewrite the database
  and all hashes. Missing or corrupted evidence fails closed for journal retrieval.
- Additive tables are initialized in managed workspaces. Use the documented backup
  and restore procedures; the journal is part of the SQLite database. Do not overwrite
  an active workspace or use an older runtime as a migration tool.

## Local API

The same role-specific authenticated loopback API serves these JSON POST operations.
Use the existing session authentication mechanism; never share session tokens.

| Endpoint | Fields |
| --- | --- |
| `/learning/propose` | `task_id`, `kind` (experience/decision), `scope` (personal/shared), `title`, `content`, `rationale`, `limitations` (array of strings) |
| `/learning/proposals` | `limit` (1–25), `before` (null or previous cursor) |
| `/learning/read` | `proposal_id` |
| `/learning/journal` | `limit`, `before` (agent-only; follow the cursor even when a page is empty because some entries can be suspended) |
| `/learning/review` | `proposal_id`, `expected_head`, `decision` (needs_revision/reject/publish/revoke), `note`, `evidence_id`, `evidence_head` (both null unless publishing) |

No publication changes permissions, routing, task state, ordinary memory, or model prompts.
The separate opt-in [supervised application workflow](learning-application.md) can explicitly request and use a published reference for one independently reviewed model task. Publication alone does not authorize that use.
Publication means a human retained a bounded reference under the indicated scope, not
that the reference is true, safe as an instruction, or suitable for autonomous execution.
