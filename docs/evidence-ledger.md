# Persistent evidence ledger

Development preview 0.1.0b3.dev3 adds operator-controlled, task-linked evidence records. It is an **evidence reference ledger**, not a fact checker, a source authority, a new memory store, or an execution capability. No third-party dependencies, network requests, model calls or automatic memory writes are added.

## Operator workflow

1. Use the normal supervised workflow: delegate, independently approve, run, and inspect a completed task. Existing source-capture, literal-evidence matching and source-ranking skills are compatible.
2. Connect as the human reviewer. In a completed task's detail, select **Use task in evidence ledger** (or paste the complete task ID into the Evidence panel). Then select **Register evidence**. Only independently approved, completed managed tasks with their persisted result and full valid lifecycle can be registered. Missing historical lifecycle timestamps require a new independently approved task, not fabricated history.
3. Open the record. The application checks the stored record digest, review chain, task snapshot and lifecycle before displaying it. Study the corresponding task content and check underlying sources yourself. Registration is idempotent for a task; a duplicate does not create a second record.
4. Record a disposition and explicit note, plus any unresolved questions. The three dispositions are **retain as reference**, **exclude**, and **needs further review**. A retained reference is not a verified assertion, does not approve a task, and does not authorize re-use in agent memory.
5. Reopen a record to inspect the chronological review history. A later disposition appends a new revision; it does not erase the earlier one. At most 16 review revisions are permitted per record in this preview; a conflict or exhausted history is refused. There is no background retention/learning process.
6. If needed, explicitly export the private JSON manifest. It contains identifiers, source metadata, digests and review notes/questions, not copied raw task descriptions, results, quotations or source text. Supplied origins or human-authored notes can themselves be sensitive: inspect the file before sharing. The app does not upload or publish it.

Only the human reviewer with `evidence.read` and `task.read` can list or inspect records; creating and reviewing require `evidence.register` and `evidence.review` respectively. The standard host assigns these to its reviewer only. Agents are denied even if an embedded host mistakenly grants them these operation names. There is no agent evidence retrieval, no automatic promotion to memory, no skill or plan delegation permission for these control-plane operations, and no direct route from model output to the ledger.

## Storage and integrity

Two additive SQLite tables, `evidence_records` and `evidence_reviews`, share the existing task database. The original task is retained as the content source; the evidence ledger stores metadata and exact fingerprints, not another copy of the task body. A single record per task is enforced by a uniqueness constraint. Registration and revision updates use immediate transactions. The expected prior review head prevents stale concurrent writes. A record includes:

- Schema version 1; task ID, parent, sender, recipient, permission and task revision.
- SHA-256 of the canonical full task object and exact UTF-8 task description and result.
- The full four-event lifecycle (submitted, independently approved, started, completed), including actors, sequence IDs and UTC timestamps. Denied attempts are not substituted for lifecycle events.
- Registration actor and UTC time, type and source metadata, scope limitations and explicit false verification flags.
- The record ID is SHA-256 of the immutable canonical JSON record. Each review body contains the record ID, revision, previous digest, author, time, disposition, note and unresolved questions. Its digest links to the preceding review (or record ID for the first review). The stored review count and head detect accidental or partial deletion/reordering of review history.

Four artifact types:

| Type | Provenance |
| --- | --- |
| `task_result` | Task completion and exact input/result digests only. Arbitrary JSON output cannot promote itself to a source report. |
| `source_capture_report` | For the exact capture skill name, validate the existing report's shape, source URL and reported text digest without refetching. Retain reported origin, capture UTC, media type, raw/text digests and truncation flag. The raw bytes are not retained by this ledger, so their digest is reported, not recomputed. |
| `literal_match_report` | Match the stored result against deterministic recomputation using the supplied original task input. Retain source descriptors including provided origin and source content SHA-256, not quotations/text. |
| `source_ranking_report` | Match the stored report against deterministic lexical recomputation using the original supplied input. Retain source descriptors, never a credibility assessment. |

The capture report validation is not independent validation of the original network exchange. The recomputation of a literal or lexical report proves only the bounded offline operation against supplied content; changes to report contracts in a future upgrade may require explicit migration or a new task. The ledger cannot confer source authenticity even when all hashes match. Verification-gate and requirements-trace artifacts remain generic task result references; their supplied check digests are **not** automatically resolved or endorsed.

List pages check stored record and review chain integrity only, returning small metadata (up to 25 records per page). Full detail, repeat registration, export and review also compare the saved task snapshot and lifecycle with the current DB. Inconsistency is refused instead of silently re-registering a different task. The UI does not present an old detail as verified after a failed read.

### Canonical hash format

The immutable record and review bodies use Python standard-library JSON with sorted keys, compact separators, ASCII escapes, no non-finite numbers, and SHA-256 over the UTF-8 bytes. Review wrapper field `sha256` is excluded when recomputing the digest of a review. The manifest's top-level `record_id` is the digest of `record`; the first review's `previous_sha256` is that record ID; subsequent reviews reference the previous review's digest. The `review_head` matches the last digest or record ID when there are no reviews.

Example local check of an exported manifest (no claim about the linked task database, author identity or source truth):

```python
import hashlib, json
from pathlib import Path

def digest(body):
    text = json.dumps(body, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True, allow_nan=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()

data = json.loads(Path("evidence-manifest.json").read_text(encoding="utf-8"))
head = digest(data["record"])
if head != data["record_id"]:
    raise ValueError("Record digest mismatch")
for revision, item in enumerate(data["reviews"], 1):
    body = {key: value for key, value in item.items() if key != "sha256"}
    if (body["revision"] != revision or body["record_id"] != data["record_id"]
            or body["previous_sha256"] != head or digest(body) != item["sha256"]):
        raise ValueError("Review chain mismatch")
    head = item["sha256"]
if head != data["review_head"] or len(data["reviews"]) != data["review_count"]:
    raise ValueError("Review head/count mismatch")
print("Manifest digest chain matches; linked task and claims not checked.")
```

Rename the specific exported file or substitute its filename. These hashes are not digital signatures or an external trusted timestamp. A party able to rewrite the entire database (or manifest and all hashes) can manufacture a consistent alternate history or delete a record. Preserve a private, independently trusted backup or known digest to detect broader rewriting. Ordinary SQLite backup inspection checks structural integrity, not historical evidence authenticity.

## API (loopback, Bearer session)

Each POST takes exactly the indicated JSON fields:

| Route | Body |
| --- | --- |
| `/evidence/register` | `{"task_id":"32-character task ID"}` |
| `/evidence/list` | `{"limit":25,"before":null}`; use returned `next_before` for older pages |
| `/evidence/read` | `{"record_id":"64-character SHA-256"}` |
| `/evidence/review` | `{"record_id":"…","expected_head":"…","decision":"needs_review","note":"Further evidence required","open_questions":["Which source confirms it?"]}` |

The record ID is resolvable by the reviewer via detail API. Invalid identifiers, incomplete task lifecycles, malformed data and digest mismatches are rejected; stale review heads and unavailable records are conflicts. Note limit: 1,024 UTF-8 bytes; 0–8 questions, each at most 256 bytes. The service still binds loopback only and is experimental. Never provide secrets as input or notes.

## Compatibility and acceptance

The migration only adds tables; previous task records, presets, profile fingerprints and published Beta 2 are unchanged. Standard backup/restore includes both tables automatically, with a digest-checked snapshot as before. Existing task bodies and evidence review annotations remain private on disk, subject to the local host's access controls. New evidence APIs are unavailable to agents and do not modify budgets, memory, task status or plans.

The regression suite covers missing approval/lifecycle evidence, unauthorized roles, forged report data, source manifest recomputation, input limits, idempotency, concurrent registration, stale concurrent review, changed task content, changed record and review bodies, review deletion/head mismatch, pagination, restart, additive migration, backup/restore and authenticated HTTP schema. Browser smoke covers the actual review panel, rendering untrusted note text inertly and clearing reviewer data on role switch. Synthetic source capture is not a new live network test.
