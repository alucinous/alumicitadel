# Security policy — experimental preview

AlumiCitadel is a local-first supervised orchestration preview, **not** a
production authentication system or a sandbox for arbitrary untrusted code.
Use synthetic, non-sensitive data in all experimental builds and private workspace folders.

## Supported version and scope

The published Alpha, published Beta 0.1.0b1 and 0.1.0b2, and subsequent development previews
are experimental builds, not supported production deployments. Security fixes are applied to the current development branch.
There is no security response SLA. Do not expose the loopback API publicly.

## Trust boundaries and controls

- Trusted host code provisions independent, expiring in-memory bearer sessions.
  The API does not provision identities, bind externally, or use browser storage.
- Direct delegation, explicit policy grants, independent human approval,
  per-task execution leases and transactional state changes supervise actions.
  Linked tasks do not inherit approval or access.
- Models return text only. No automatic shell, filesystem or network tool
  execution from model output. The default runtime uses a fixed mock.
- Optional Docker isolation is for a fixed trusted mock, not arbitrary code.
  The optional research skill accepts an explicit host URL allowlist and
  vetted public IPv4 HTTPS; it validates the returned text fingerprint and
  mandatory human review. Content is untrusted and claims are not verified.
- SQLite files and backups are plaintext. Keep the folder private; do not
  open untrusted database files, delete lease files while in use, or use
  network/shared filesystems. Current CLI hosts and snapshot commands
  coordinate through an exclusive cooperative lease; this is not a defense
  against malicious same-user processes or older/non-cooperating hosts.
  Back up before schema upgrades; never reuse older binaries on a migrated
  workspace. Use the [copy-only upgrade preparation](docs/beta3-readiness.md)
  instead of modifying the original database. Interrupted task estimates are retained; legacy unlinked
  reservations are not refunded or automatically resolved.
- Local Ollama inference is explicitly selected by the operator. Configure
  the Ollama server itself to disable cloud features if offline operation is
  required. Inventory preflight rejects missing, ambiguous and explicitly
  remote entries, but cannot prove a daemon never proxies a request. Token
  estimates are not guaranteed hard provider quotas.

See [runtime notes](docs/runtime.md) and [operator guide](docs/operator-guide.md)
for current limits. The host, local model service, OS and installed code must
be trusted. No claim of third-party security audit, XSS-proofing under arbitrary
configuration, production sandboxing or confidentiality from the local OS user.

## Report privately

Use GitHub's private vulnerability reporting if enabled, or contact the
maintainer privately. Include the affected version/commit, a minimal synthetic
reproduction, expected vs observed behavior, and impact. Never post credentials,
real task data or exploit details in public issues. Do not test against other
people's systems without authorization. Ordinary bugs and documentation
feedback can use public issues with redacted synthetic details.

## Optional NVIDIA trial validation (development preview)

The separate `nvidia-trial` operator command submits exactly one fixed synthetic
chat request to the official NVIDIA hosted trial endpoint only after explicit
confirmation and a credential in the current environment. It is not an agent
backend, does not read any workspace, and does not execute or preserve the
provider's text or reasoning. No redirects, proxies, automatic retries,
arbitrary endpoints, or provider fallback are supported. It cannot confirm
trial eligibility, a zero-cost account, or remaining credits; the operator must
verify those in the NVIDIA console before confirmation. Never use any paid
credential or subscription for a zero-spend experiment. Trial terms are limited
to internal experimentation; do not submit confidential or personal data,
publish provider-generated content or perform security testing of the service.
See [NVIDIA model audit](docs/nvidia-model-audit.md).
