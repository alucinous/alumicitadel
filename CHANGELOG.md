# Changelog

## Unreleased — development preview

- Validated organizational templates, direct delegation and explicit policy grants.
- Authenticated tasks with independent human approval, durable results/event records, per-agent routing and SQLite token reservation/accounting.
- Persistent messages with acknowledgement and scoped human-approved memory.
- Trusted deterministic skills and literal evidence matching with source-text fingerprints.
- Per-task local OS execution leases and explicit human recovery of interrupted tasks, without automatic retry.
- Optional restricted fixed mock Docker worker; no automatic image pull or fallback; actual Linux Docker CI smoke passed. Explicit Ollama inventory check and loopback transport tests.
- Loopback-only JSON API and web dashboard with task review, execution, hierarchy and reviewer usage.
- Inactive n8n sample workflows with separate roles.
- Regression tests, installable wheel smoke check and actual [Linux browser/Docker integration smoke](https://github.com/alucinous/alumicitadel/actions/runs/53040809364).

### Limitations

A preview is not production security software. No arbitrary untrusted code, external source fetching, remote API exposure, automatic factual verification, encrypted storage, or production identity system. Real Ollama and n8n environment checks are separate from the offline regression suite. See [release checklist](docs/release-checklist.md) and [runtime notes](docs/runtime.md).

No release tag is implied by this unreleased section.
