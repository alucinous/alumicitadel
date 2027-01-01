# AlumiCitadel 0.1.0b2 — Experimental Beta 2

This experimental GitHub prerelease preserves the previous Beta and Alpha.
It is not production-ready, a general-purpose sandbox, a semantic-search
certification, or a Python registry publication.

## Highlights

- Opt-in schema 2 local Ollama profiles: explicit per-agent/per-permission
  assignment, one generation at a time, available system RAM preflight,
  bounded prompt/context and requested unload. No automatic fallback.
- Reviewer-only comparison of distinct independently approved completed
  tasks with the same input and permission. Exact agreement is not verification.
- Scoped sparse lexical-vector memory retrieval, approved ranking of
  supplied sources, fingerprint checks and duplicate-text detection.
- Dashboard controls for these features and system-wide RAM snapshots.
- Extended bilingual audits, strict JSON validation, advisory provider
  timing and token telemetry; compatibility with schema 1 profiles.

See [the operator guide for supervised intelligence](https://github.com/alucinous/alumicitadel/blob/ae73e12df14037e968f2bd74acfad3b31a11e4d8/docs/supervised-intelligence.md).
Learned semantic embeddings, automatic memory injection, autonomous approval,
truth/contradiction verification, hosted provider routing and registry
publication are not enabled. RAM sampling is not a model memory guarantee.
Use a new profile-bound workspace and back up existing workspaces first.

## Candidate verification

Source: [reviewed main commit](https://github.com/alucinous/alumicitadel/commit/ae73e12df14037e968f2bd74acfad3b31a11e4d8).

- [Tests](https://github.com/alucinous/alumicitadel/actions/runs/53153982193)
- [Live service integrations](https://github.com/alucinous/alumicitadel/actions/runs/53153982217)
- [Nemotron local CPU smoke](https://github.com/alucinous/alumicitadel/actions/runs/53153982188)
- [Preview package](https://github.com/alucinous/alumicitadel/actions/runs/53153982220)
- [Integration smoke](https://github.com/alucinous/alumicitadel/actions/runs/53153982214)

The test matrix covers Python 3.11/3.12 on Windows and Linux. The package
workflow verifies the wheel, source archive, checksums, runtime file
equivalence and independent offline installs. Real-service CI covers
disposable Ollama, n8n and bounded source capture; browser checks are
targeted, not full accessibility certification. The Nano CPU workflow
separates successfully executed transport/accounting from strict output
quality. In this exact candidate run, Nano completed all 12 cases (11 exact passes, one Portuguese JSON value mismatch), and all six governance checks passed. A quality mismatch is still a failed audit and does not promote
a model. These are synthetic configured tests, not operator-specific
acceptance of the new Beta on a physical Windows computer.

## Try the prerelease

Download the wheel, source archive and SHA256SUMS.txt from this release,
keep the distribution files in a `dist` directory alongside the checksum
manifest, and verify against the reviewed source before installing.
Hashes establish integrity, not publisher authenticity.

```bash
python tools/verify_candidate.py candidate-artifact --version 0.1.0b2
python -m pip install --no-index --no-deps candidate-artifact/dist/alumicitadel-0.1.0b2-py3-none-any.whl
python -m alumicitadel validate
python -m alumicitadel init new-workspace --template corporation
python -m alumicitadel serve new-workspace
```

The default demo remains offline. Keep local sessions private and never
expose this service publicly. See [SECURITY.md](https://github.com/alucinous/alumicitadel/blob/ae73e12df14037e968f2bd74acfad3b31a11e4d8/SECURITY.md)
for disclosure guidance. No adoption, production SLA or independent
security certification is asserted.
