# AlumiCitadel 0.1.0b1 — Experimental Beta

This is the first experimental Beta prerelease of a local-first open-source
framework for supervised teams of AI agents. It is not production-ready,
not a general-purpose sandbox, and not a release to a Python package registry.
The existing Alpha release is preserved.

## Highlights since 0.1.0a1

- Offline checksum-verified installer and an independent Windows/Linux
  installation matrix.
- Validated organization drafts and reviewer-controlled runtime profiles,
  including per-agent local model routing and budget limits.
- Conservative interrupted-task recovery with persistent linked estimates,
  reviewer visibility and no automatic retry or budget release.
- More robust dashboard sessions, keyboard and responsive controls,
  targeted accessibility regressions, and predictable dashboard entry URLs.
- Expanded operator validation, including isolated n8n workflow import,
  denial before approval, execution after independent approval and listing.
- Candidate wheel/source verification, including archive bounds, metadata,
  wheel RECORD and byte-for-byte equivalence of packaged runtime files.

The project includes customizable organizations, supervised tasks,
persistent messages, individual/shared memory, resource monitoring and
opt-in evidence capture. Optional local integrations require separately
configured services; the default demonstration is a synthetic offline mock.

## Verification for this release

Source: [reviewed commit](https://github.com/alucinous/alumicitadel/commit/db022051805dedffcef14701e78e3bf0088db615).

- [175 regression tests on Windows/Linux, Python 3.11 and 3.12](https://github.com/alucinous/alumicitadel/actions/runs/53111014559)
- [Browser and restricted Docker mock integration checks](https://github.com/alucinous/alumicitadel/actions/runs/53111014538)
- [Disposable live Ollama inference, n8n and HTTPS capture checks](https://github.com/alucinous/alumicitadel/actions/runs/53111014516)
- [Wheel/source verification and independent offline installer matrix](https://github.com/alucinous/alumicitadel/actions/runs/53111014524)

These are automated checks for the selected commit in configured test
environments, not proof of security, universal compatibility, or adoption.

## Try the prerelease

Download the wheel and checksum manifest from this release. Place the wheel
(and source archive if verifying both distributions) in a directory named
`dist`, alongside `SHA256SUMS.txt`. Check the hashes from the same parent
directory, or use the standard-library candidate verifier in the source.
Hashes verify integrity, not publisher authenticity.

In a dedicated virtual environment, install the verified wheel without
dependency resolution:

```bash
python -m pip install --no-index --no-deps dist/alumicitadel-0.1.0b1-py3-none-any.whl
python -m alumicitadel validate
python -m alumicitadel templates
python -m alumicitadel init citadel-workspace --template corporation
python -m alumicitadel serve citadel-workspace
```

Keep sessions private, use a new workspace and do not expose the loopback API
publicly. Back up before any upgrade. See the
[operator guide](https://github.com/alucinous/alumicitadel/blob/v0.1.0b1/docs/operator-guide.md)
and [security policy](https://github.com/alucinous/alumicitadel/blob/v0.1.0b1/SECURITY.md).

## Known limits

- Trusted local hosts only, expiring local sessions, plaintext SQLite and backups.
- Docker isolates a fixed trusted mock worker, not arbitrary untrusted code.
- Token budgets are conservative accounting, not guaranteed external-provider quotas.
- Research captures source text for human review; facts are not guaranteed verified.
- Accessibility regression checks do not establish WCAG conformance.
- No production SLA, independent security audit or verified adoption claims.

Report ordinary issues with synthetic reproductions; report vulnerabilities
privately. Do not publish session tokens, private task content or credentials.
