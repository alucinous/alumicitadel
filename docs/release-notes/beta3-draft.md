# AlumiCitadel Beta 3 — draft release notes

**Unreleased.** These notes describe development-preview functionality; they
are not evidence of a published version or a production security audit.
The final release must name the exact verified version, commit and build
artifacts, with real CI results and outstanding operator gates.

## Highlights since Beta 2

- Bounded lexical and opt-in semantic/hybrid memory retrieval, with local model
  resource preflight and no automatic context injection.
- Human-reviewed manual and model-proposed dependency plans with separately
  approved step execution.
- Original deterministic operational skills and permission-scoped discovery.
- Versioned evidence ledger, supervised experience journal, explicit reviewed
  reference application and human feedback.
- Reviewer-only performance history and matched comparisons, with no automatic
  routing or factual-quality claims.
- Bounded offline operational resilience command, per-database cooperative
  low-memory slot and conservative interrupted accounting.
- Copy-only workspace upgrade preparation, preserving the source installation,
  existing budgets, profile binding and outstanding tasks.

## Upgrade and limitations

Use the separately installed verified candidate and
[copy-only preparation guide](../beta3-readiness.md). Preserve Beta 2 and
its backups before starting a new host. Do not expose the local API publicly.
No new runtime dependencies; Python 3.11+ required. Local generation/embedding
requires explicitly installed models and a trusted cloud-disabled Ollama daemon.
The optional fixed worker is not a general sandbox. Database and snapshot data
are plaintext. No automatic model download, task retry, budget refund, learning
publication, external tool execution, or registry publication. Test reports
are scoped to their exact version and environment.
