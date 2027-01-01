# Pre-Beta internal engineering review

Scope: the local API, dashboard session lifecycle, task recovery and persistent
estimated token ledger. This is a maintainer engineering review, not an
independent security audit or WCAG conformity assessment.

| Finding | Mitigation | Remaining boundary |
| --- | --- | --- |
| Interrupted inference could leave an open reservation | New supervised reservations carry a task ID; recovery closes the associated still-open reservation as interrupted in the same transaction as task state. | Provider usage is unknown; the full estimate stays counted. Legacy unlinked reservations are reported, never guessed or refunded. |
| Old running tasks may fall out of the recent list | Authorized human reviewers get a separate oldest-first queue (up to 100). | Running does not mean abandoned; a per-task cooperative OS lease still blocks recovery of an active execution. |
| Expired dashboard state may remain visible | Conservative monotonic countdown, clearing on expiry, HTTP 403, and page lifecycle events; stale responses are discarded. | A disconnected dashboard does not revoke the server session; host revocation or expiration controls the bearer credential. A browser timer may be throttled while hidden; returning to the page rechecks it. |
| Non-standard or malformed JSON values | Reject duplicate keys, non-finite numbers (including exponent overflow), invalid UTF-8 and unpaired surrogate strings. Apply restrictive response headers. | Local trusted process, bounded request size and explicit grants still required. |
| Selected row and focus were not sufficiently explicit | Selected task semantics, detail heading focus, busy state, visible focus and mobile targets. | Manual screen-reader and assistive-technology testing is still needed. |

Before first use of this preview on an existing database, stop all hosts and
take an offline backup with the previous version. The additive schema change
introduces an optional task association and a unique partial index; do not
run older versions against the migrated database. To roll back use the
pre-migration snapshot and its matching profile, not the migrated database.

Recovery never resubmits the task, executes queued work, releases the budget
estimate, or restores an approval. Investigate the underlying failure and obtain
new independent approval for any new task. Reviewers should recover only
confirmed interrupted work. Snapshots and task data remain plaintext.

Remaining release gates: run all CI jobs for the exact candidate; validate
real Ollama/n8n/Docker on the independent Windows operator machine; review
accessibility with assistive technology; confirm registry/account readiness
before any publishing; collect genuine user feedback where available. Do not
label a candidate Beta merely because mock tests pass.

See [operator guide](operator-guide.md), [security policy](../SECURITY.md)
and [release checklist](release-checklist.md).


## Targeted accessibility regression coverage

The real Chromium smoke checks visible navigation targets and keyboard skip
activation, section heading order, duplicate IDs, named exposed controls in
Chromium's accessibility tree, per-agent distinct profile controls, computed
text contrast on solid backgrounds, and horizontal overflow in the tested
states. Keyboard focus moves to the selected draft form; description, result
and event history can be reached by keyboard. Mobile controls have larger
targets and form borders are more visible.

These checks sample only the synthetic fixture, not all possible data, browser
versions, contrast modes or assistive technologies. They do not certify WCAG
conformance. See [operator acceptance](operator-acceptance.md) for the remaining
manual checks on Windows.
