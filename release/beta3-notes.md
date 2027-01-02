# AlumiCitadel 0.1.0b3 — Experimental Beta 3

Local-first supervised orchestration for teams of AI agents. This is an
experimental GitHub prerelease, not a production-ready service, a general
sandbox, an independent security certification or a Python registry release.
The prior Beta 2, Beta 1 and Alpha remain available.

## Highlights since Beta 2

- Bounded lexical and opt-in local semantic/hybrid memory retrieval with
  scoped records, resource preflight and no automatic context injection.
- Manual and model-proposed dependency plans requiring human review and
  separately approved step execution.
- Original deterministic operational skills and permission-scoped discovery.
- Versioned evidence ledger, supervised experience journal, explicit reviewed
  reference application and human feedback.
- Reviewer-only performance history and matched comparisons with no automatic
  routing or factual-quality claims.
- Offline operational resilience checks, shared per-database cooperative
  low-memory model slot and conservative interrupted accounting.
- Copy-only workspace preparation that preserves the original installation,
  profile binding, budgets, pending/completed tasks and outstanding estimates.

## Exact candidate verification

Source: [reviewed main commit e8afcb816597f9df6eae8e2c227e34c0ba74ae82](https://github.com/alucinous/alumicitadel/commit/e8afcb816597f9df6eae8e2c227e34c0ba74ae82).

All six push workflows completed successfully for that exact commit:

- [Tests: 398 regressions in each Windows/Linux Python 3.11/3.12 job](https://github.com/alucinous/alumicitadel/actions/runs/53253085427)
- [Package verification, independent offline installation and published Beta 2 upgrade matrix](https://github.com/alucinous/alumicitadel/actions/runs/53253085454)
- [Real browser and restricted Docker worker](https://github.com/alucinous/alumicitadel/actions/runs/53253085404)
- [Real Ollama, n8n and supervised HTTPS source capture](https://github.com/alucinous/alumicitadel/actions/runs/53253085419)
- [Local CPU semantic-memory evaluation](https://github.com/alucinous/alumicitadel/actions/runs/53253085506)
- [Local CPU supervised-planning evaluation](https://github.com/alucinous/alumicitadel/actions/runs/53253085407)

The exact [candidate artifact](https://github.com/alucinous/alumicitadel/actions/runs/53253085454/artifacts/18447403382)
has ZIP SHA-256 `bea393cb710bdec92c81465582dbf41bada1427bff24b8af69aa3ab663adf46e`.
Verification covers both distributions, metadata, the wheel RECORD, file
hashes, 53 runtime files and runtime equivalence. The publication workflow
re-verifies the selected candidate, rather than building new release bytes.

### Independent local Windows acceptance

The operator supplied sanitized-result observations on 2027-01-02 for this
exact artifact: Windows 11, Python 3.12.10; offline installation, installed
local Ollama inference (69 reported tokens for a synthetic fixture), fixed
Docker worker and isolated real n8n workflow all passed. Governance 6/6 and
resilience 10/10 passed. The final local report confirmed backup/restore,
copy-only upgrade, one completed synthetic task, and unchanged original
database bytes.

Separately, the operator reported that the supervisor could not execute
before approval, the completed task survived stopping/restarting the server,
and keyboard navigation, agent-editor fields, zoom, narrow-window layout
and Windows Narrator worked. These are operator-reported observations, not
claims of exhaustive accessibility or security certification. The automatic
report deliberately leaves manual fields as `not tested`; manual acceptance
is recorded separately in the release manifest. No screenshots containing
session credentials or private data are published.

## Install and upgrade

Python 3.11+; no third-party runtime dependencies. Obtain the wheel, source
archive and `SHA256SUMS.txt` from this release. Put both distributions in
`dist/` next to the checksum manifest and verify them with the trusted
[package verifier](https://github.com/alucinous/alumicitadel/blob/e8afcb816597f9df6eae8e2c227e34c0ba74ae82/tools/verify_candidate.py).
The checksum verifies integrity, not publisher authenticity.

From a trusted checkout of the exact source, with the verified files:

```bash
python tools/verify_candidate.py candidate-artifact --version 0.1.0b3
python -m venv citadel-beta3-env
# Activate this new environment before installation.
python -m pip install --no-index --no-deps candidate-artifact/dist/alumicitadel-0.1.0b3-py3-none-any.whl
python -m alumicitadel validate
python -m alumicitadel init new-workspace --template corporation
python -m alumicitadel serve new-workspace
```

For an existing trusted local workspace, stop the old host and retain its
installation, backup and exact launch/profile settings. Follow the
[copy-only upgrade guide](https://github.com/alucinous/alumicitadel/blob/e8afcb816597f9df6eae8e2c227e34c0ba74ae82/docs/beta3-readiness.md);
never migrate the original in place or open the migrated copy with old
binaries. See the [operator guide](https://github.com/alucinous/alumicitadel/blob/e8afcb816597f9df6eae8e2c227e34c0ba74ae82/docs/operator-guide.md).

## Boundaries

The host is loopback-only. Keep sessions private; do not expose the API
publicly. Local model inference and embeddings require already-installed
models and a trusted cloud-disabled Ollama daemon. The optional fixed worker
is not a sandbox for arbitrary code. Database and backup contents are
plaintext. Resource estimates do not guarantee hard token, RAM or GPU caps.
No automatic download, task retry, budget refund, learning publication,
model promotion, external tool execution or registry publication. See
[SECURITY.md](https://github.com/alucinous/alumicitadel/blob/e8afcb816597f9df6eae8e2c227e34c0ba74ae82/SECURITY.md).
No adoption, sponsorship eligibility or universal deployment claim is made.
