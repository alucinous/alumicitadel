# Beta 3 operational preparation and upgrade

This is an internal engineering review and candidate checklist, not an
independent security certification or a completed production deployment.
The published [Beta 2](https://github.com/alucinous/alumicitadel/releases/tag/v0.1.0b2)
remains unchanged. [Beta 3](https://github.com/alucinous/alumicitadel/releases/tag/v0.1.0b3) is now published as an experimental prerelease; these procedures describe the verified copy-only upgrade and historical preparation. Upgrade only trusted local experimental workspaces.

## Copy-only upgrade

1. Stop the existing AlumiCitadel host. Retain the original installation,
   organization JSON, original runtime profile (if used), and launch settings.
   Make a verified backup with the old version. Do not delete SQLite sidecars
   or lease files to force the check to pass.
2. Install the new verified candidate wheel in a separate virtual environment
   using the [offline installer](operator-guide.md#offline-installer-next-development-preview).
3. From the **new** environment, prepare a separate destination that does not
   exist. An example for a Windows PowerShell operator (replace paths with the
   actual local paths):

```powershell
& "E:\Citadel-new\venv\Scripts\python.exe" -I -m alumicitadel prepare-upgrade "E:\Citadel-old\workspace" "E:\Citadel-upgraded"
```

For a profile-bound workspace provide exactly the original runtime profile:

```powershell
& "E:\Citadel-new\venv\Scripts\python.exe" -I -m alumicitadel prepare-upgrade "E:\Citadel-old\workspace" "E:\Citadel-upgraded" --profile "E:\Citadel-old\original-profile.json"
```

The command requires a regular, closed `citadel.sqlite3` and
`organization.json` in the source directory. It checks the organization
fingerprint, original profile binding, global and per-agent budgets. It
refuses an existing destination, a destination nested in the source, a
cooperatively locked workspace, or remaining SQLite WAL/journal sidecars.
If the old system cannot be cleanly closed, investigate with the old version;
do not bypass the check. Source locking may create a small adjacent lease
file, but the source database and organization are not migrated or overwritten.

The new directory receives a copied database, normalized organization JSON,
the validated original profile when applicable, and an `upgrade.json` receipt
with hashes, integrity/recovery counts and budget settings. It initializes
additive schemas only on the copy. The receipt is an operation-time observation,
not a permanent integrity seal. Running/pending/rejected tasks, historical
usage, and unresolved reservations are preserved, never automatically executed,
recovered, or refunded. Existing historical model labels remain unknown where
no metadata was originally collected. The command starts no service, issues no
model request, and transfers no saved session token.

If preparation fails after creating the destination, `UPGRADE_INCOMPLETE`
remains. The CLI host refuses that directory. Keep the original, inspect the
failure, and use a different new destination to retry. Do not just remove the
marker. Trusted low-level Python embedding APIs are not protected by the CLI
marker; their operator must manage lifecycle explicitly.

4. Read the receipt and run `doctor --workspace` against the new directory.
   Confirm the original is intact. For a profile-bound copy, launch explicitly:

```powershell
& "E:\Citadel-new\venv\Scripts\python.exe" -I -m alumicitadel serve "E:\Citadel-upgraded" --profile "E:\Citadel-upgraded\runtime-profile.json"
```

   For an unbound copy, **reuse the original launch configuration** including
   `--budget`, all `--agent-budget` values, any `--ollama` or
   `--docker-image`, model overrides and research allowlist. Budget values
   are recorded in the receipt; unbound backend/route/URL settings were never
   stored in the database and cannot be reconstructed. The mock used during
   schema initialization does not change a persistent model assignment.
   Do not start both old and new environments against the same external
   automation workflow: separate workspaces have independent state.

5. Issue fresh role sessions, review the recovery queue with an independent
   human, and validate several synthetic tasks before switching any workflow.
   Rollback is simply stopping the new host and returning to the unchanged
   old installation. Do not open the migrated copy in older binaries, merge
   databases, or assume work completed on the new copy exists in the old one.

## Consolidated threat review

| Boundary | Current control and test evidence sought | Remaining limitation |
| --- | --- | --- |
| API and browser | IPv4 loopback, exact host/origin, bounded strict JSON, content security policy, volatile sessions; regression and real browser gate | Not a public service or enterprise authentication system; local denial of service is possible |
| Identity and execution | Independent human approval, recipient-scoped operations, immutable terminal state, cooperative task leases; concurrency and refusal fixtures | Trusted host process and local OS permissions remain mandatory |
| Model transport | Fixed loopback, no proxies/redirects, exact installed non-remote inventory; reject blank, explicit error, or non-final termination | Trusted daemon must disable cloud use; no universal prompt-injection or weights attestation |
| Resource limits | Estimate reservation, per-agent/global ceilings, common per-database low-memory slot, bounded monitoring | Actual reported tokens may exceed estimates; different DBs and external clients are independent; no GPU quota |
| Memory, evidence, learning | SQL visibility, explicit review, scoped approved references, revision/hash checks | Hashes prove consistency, not provenance; SQLite and backups are plaintext |
| Workflow and tools | Fixed registry, exact research allowlist, no automatic execution of model text; separate review and dependency checks | Fixed mock containers are not isolation for arbitrary plugins or user code |
| Snapshot and upgrade | Cooperative host lease, verified new destination, original binding and budget checks, partial-copy marker | Trusted local filesystem required; older/noncooperating hosts and malicious local writers are not excluded |
| Distribution | Bounded archive/RECORD verification, wheel checksum, offline installer, old-wheel pinned digest | Checksum is not a signature; trust official release source and candidate |

The earlier post-merge real-browser job timed out during ChromeDriver session
creation; the actual live Ollama job rejected an incomplete final answer.
The next candidate keeps that fail-closed rule, separates the bounded browser
startup timeout, and uses an exact short synthetic prompt with explicitly
requested fixed sampling on the already exercised Qwen CPU model. The smoke
still fails on missing/truncated final output and does not retry inference,
weaken authorization, or claim quality. A fixed seed is not a cross-version
reproducibility guarantee. The evaluation metadata records the test settings.

## Release readiness gates

- All source regression tests, installed-wheel tests and ten offline resilience
  scenarios (not real inference throughput).
- Exact wheel/source equivalence, metadata, RECORD and checksum verification;
  no release tag or registry upload during preparation.
- Historical compatibility: CI downloads the **published** 0.1.0b2 universal
  wheel and verifies its pinned SHA-256
  `3333fd370bb6be9afe9dc22c0549b83ac093a50215dbdbebf44db31aa295ce41`
  before executing the synthetic fixture. The regression creates unbound,
  schema 1 and schema 2 workspaces in the old wheel, prepares the copies using
  the independently installed candidate, compares original task/event/usage/
  mail/memory/draft/binding rows, verifies source database bytes are unchanged,
  then exercises independent recovery on the copy. A current schema 3 fixture
  covers offline profile preservation separately.
- Windows/Linux Python 3.11 and 3.12 CI; browser, real Ollama, n8n and Docker
  checks; semantic and planning live evaluation workflows.
- Performance review is limited to diagnostic synthetic counts, bounded RAM
  observations and real-service smoke. Do not infer real concurrent Ollama
  throughput, GPU resources, or operator PC latency from CI timings.
- Independent Windows operator acceptance of **this exact candidate** and
  manual assistive-technology checks remain separate from hosted CI.
- Release decision: verify the selected commit and candidate artifact again,
  prepare a new immutable release tag and review the release notes. No PyPI
  publication, automatic repository changes, or sponsorship eligibility claim.

See [operational resilience](resilience.md), [operator acceptance](operator-acceptance.md),
[security policy](../SECURITY.md), and [release checklist](release-checklist.md).

The final version-numbered candidate and publication gate are described in
[Beta 3 final acceptance](beta3-final-acceptance.md).
