# AlumiCitadel

Local-first, open-source Python framework for organizing and supervising teams of AI agents. Customize a hierarchy for a company, sports club, game studio, research lab or monarchy.

**Experimental — not production-ready.** [Download Beta 3 (0.1.0b3)](https://github.com/alucinous/alumicitadel/releases/tag/v0.1.0b3) — published January 2, 2027 after exact-candidate CI and independent Windows operator acceptance. Previous [Beta 2](https://github.com/alucinous/alumicitadel/releases/tag/v0.1.0b2), [Beta 1](https://github.com/alucinous/alumicitadel/releases/tag/v0.1.0b1), and [Alpha](https://github.com/alucinous/alumicitadel/releases/tag/v0.1.0a1) remain available. Python 3.11+; no third-party runtime dependencies. See [acceptance and publication evidence](docs/beta3-final-acceptance.md). Use release assets for the exact verified build, rather than rebuilding from the evolving main branch.

**New experimental features:** [supervised manual and AI planning](docs/planning.md) with immutable dependency graphs, separate approvals and durable step links; and [optional local semantic and hybrid memory retrieval](docs/semantic-memory.md) with scoped records, local-only Ollama, and shared resource accounting. Existing lexical search stays available.

## Quick start

```bash
git clone https://github.com/alucinous/alumicitadel.git
cd alumicitadel
python -m unittest discover -s tests -v
python -m alumicitadel.demo
python -m alumicitadel validate
python -m alumicitadel evaluate
```

The demo creates a temporary SQLite database, provisions three local identities, delegates a task, obtains independent human approval (simulated by trusted demo code), invokes a mock worker in a separate process, records the result, acknowledges a message and reads approved memory. No network connection or model download is required.

To explicitly try an already installed Ollama model on your own machine:

```bash
python -m alumicitadel.demo --ollama qwen2.5:3b
```

The operator validation command produces a sanitized report with synthetic inputs; optional service checks are explicit. The adapter uses only fixed loopback Ollama inventory/generation endpoints. Before each inference it checks for a unique matching inventory entry without remote-model markers. Configure the trusted Ollama daemon to disable cloud access when offline operation is required. Start Ollama and install the model separately. This smoke test requires a working local Ollama service; offline regression tests use a synthetic loopback HTTP server; separate live-service CI verified real CPU inference.

## Reproducible evaluation (development preview)

Run `python -m alumicitadel evaluate` for six disposable, deterministic
governance scenarios without network access. Optionally run
`python -m alumicitadel evaluate --ollama-model qwen2.5:3b` for three fixed
synthetic local-model checks after governance passes. The report separates
policy checks from model output checks, reports timing and accounted/reported
token totals, and does not include prompts, answers or credentials.
See [evaluation guide](docs/evaluation.md) for scope and limitations.

For an explicit bilingual comparison of two separately installed local models:

```bash
python -m alumicitadel audit-models --ollama-model qwen2.5:3b --ollama-model nemotron-3-nano:4b
```

For the opt-in extended suite (12 cases per model, including strict JSON
and Portuguese source/fact selection), append `--extended`:

```bash
python -m alumicitadel audit-models --ollama-model qwen2.5:3b --ollama-model nemotron-3-nano:4b --extended
```

The extended report uses schema 2 and separates mismatch categories, local
daemon-reported load/evaluation durations, and system-wide memory snapshots.
These snapshots are not peak model RAM or VRAM. The six-case default remains
schema 1. Any failed or mismatched case still makes the CLI exit nonzero.
No raw model response is included; no automatic provider/model routing change.

See the [NVIDIA/Nemotron engineering audit](docs/nvidia-model-audit.md) for
hardware, licensing, trial terms, and the isolated, opt-in hosted Ultra
evaluation command. The hosted trial is not a runtime backend, does not read
organization data, and is not enabled by default. No model weights are bundled.

## Supervised intelligence — Beta 2 candidate

The [operator guide for the new features](docs/supervised-intelligence.md)
covers opt-in task-specific model assignments and a serial low-memory
profile, independent result comparison, scoped sparse-vector memory
search, approved source ranking and dashboard controls. No model is
automatically promoted, no new online provider is configured, and existing
schema 1 profiles and Beta 1 release assets remain unchanged.

## Offline installation (development preview)

Download a trusted wheel and its matching SHA256SUMS.txt from the release or
the selected preview CI artifact. From this checkout, run the standalone
installer with explicit paths (the example uses the published Beta):

```bash
python tools/install.py --wheel alumicitadel-0.1.0b1-py3-none-any.whl --checksums SHA256SUMS.txt --destination citadel-install --template corporation
```

The installer verifies the wheel digest, creates a new virtual environment,
installs without network dependency resolution, runs synthetic validation and
initializes a new workspace. It does not start services, overwrite data,
download models or modify system Python. The JSON receipt contains launch
arguments. Only use checksums obtained from a trusted source: hashes establish
integrity, not publisher authenticity. See [operator guide](docs/operator-guide.md).

## Guided setup

From the checkout or installed Beta wheel:

```bash
python -m alumicitadel templates
python -m alumicitadel init citadel-workspace --template corporation
python -m alumicitadel doctor --workspace citadel-workspace
python -m alumicitadel serve citadel-workspace
```

Six packaged presets (company, sports club, research lab, game studio, monarchy
and custom starter), safe setup, explicit local diagnostics, per-agent model
overrides and budgets, plus operator backup/restore are documented in the
[operator guide / guia do operador](docs/operator-guide.md).
No service or network access occurs during default initialization.

## Local dashboard

Start the sample host from a private interactive terminal, using a dedicated local database:

```bash
python -m alumicitadel.host --db citadel-demo.sqlite3
```

Open http://127.0.0.1:8765/ and connect with a role-specific token shown in the private terminal. The lead submits tasks, the reviewer approves them, and the worker executes them. The dashboard lists visible tasks, results, organization, reviewer-only model budget, resource metrics, bounded resource samples, operational history and a reviewer-only per-task timeline. Agents can send/acknowledge direct messages and attach independently reviewed follow-ups to eligible parent tasks. Independent reviewers can load presets, add, edit, reassign or remove agents in a validated organization draft and export JSON. Drafts do not mutate the active runtime. In the development preview, create a separate workspace with `python -m alumicitadel init new-workspace --organization organization-draft.json` and then `python -m alumicitadel serve new-workspace`. For the published alpha, use the dedicated host database option documented in its operator guide. Reviewers can also validate and export a runtime profile for the saved organization draft, including a backend, global budget, optional per-agent limits and local model overrides. Activate only in a new compatible workspace using `serve --profile runtime-profile.json`; subsequent starts require the same profile. Sessions expire after one hour or when the host restarts. Never share or commit them. The default backend is the offline mock.

Three [inactive n8n workflow examples](integrations/n8n/README.md) exercise the same API. The [live integration CI](https://github.com/alucinous/alumicitadel/actions/runs/53079627602) verified real Ollama CPU inference, an approved public HTTPS capture, and n8n 3.7.9 workflow import and supervised execution in a disposable Linux same-network-namespace instance. These historical CI results do not establish validation on other deployments or for a later candidate. The [Linux CI browser and Docker integration smoke](https://github.com/alucinous/alumicitadel/actions/runs/53079627634) passed; Cross-platform operator acceptance remains separate from CI.

## Examples and interface

Follow the [practical walkthroughs](docs/examples.md) for a company, sports club,
research lab or other generic organization. The screenshot below is from the
actual automated browser test of the development preview with synthetic data.

![AlumiCitadel reviewer operations panel with a completed synthetic task](docs/images/prebeta-operations.png)

[Organization editor and mobile preview](docs/examples.md#real-interface-preview).
See [registry publication preparation](docs/publishing.md) for the explicit
maintainer-controlled PyPI process; the package is not published there by this checkout.

## Features

| Component | Current capability |
|---|---|
| Organization | Six bundled presets, validated hierarchies, explicit direct delegation and revisioned drafts |
| Tasks | Authenticated submission, independent approval, persisted results, scoped listing and supervised interrupted-task recovery |
| Execution | Per-agent model routing; approved tasks only; text output, never automatic tool execution |
| Budget | SQLite global and optional per-agent reservations; provider-reported usage when available |
| Messaging | Persistent mailbox with recipient-only peek and acknowledgement |
| Memory | Human-approved private/shared records; agent-scoped reads and explicit policy |
| Agent performance | [Human-reviewed task evaluation](docs/performance.md), historical adapter labels, reported versus estimated usage, matched-input observations and routing review candidates |
| Supervised learning application | [Task-specific prior reference use](docs/learning-application.md), separate human approval, atomic start-time revalidation, bounded model prompts and human-labeled outcome feedback |
| Experience and decision journal | [Opt-in supervised learning journal](docs/learning-journal.md), task-linked proposals, independent review, retained evidence revision and personal/shared publication; no automatic ordinary-memory or model-context writes |
| Persistent evidence | [Reviewer-only task-linked ledger](docs/evidence-ledger.md), content digests, explicit source metadata and append-only review decisions; not a fact checker or memory writer |
| Skills and evidence | [Role-scoped catalog](docs/skills-catalog.md), opt-in deterministic research, verification, traceability and data analysis with independent approval; [upstream audit](docs/repository-skills-audit.md) |
| Process separation | Fixed mock subprocess; optional restricted Docker mock worker (actual Linux CI run passed) |
| Local API | Loopback-only JSON transport with existing bearer sessions; no remote or provisioning endpoints |
| Dashboard | Scoped tasks and linked follow-ups, mailbox, preset draft editor, resource samples and operational history |
| Operator tools | Setup, local diagnostics and explicit SQLite backup/restore to new files |
| Evaluation | Six offline governance scenarios and explicit optional local-model acceptance checks |
| Research | Explicit host allowlist for supervised HTTPS source capture with fingerprints; disabled by default |
| n8n | Three inactive manual workflow examples with separate credentials; real Linux import and supervised execution passed |
| CI | Linux and Windows; Python 3.11 and 3.12 |

## Integrate the trusted runtime

```python
from alumicitadel import Agent, Organization
from alumicitadel.models import MockModel
from alumicitadel.runtime import SecureRuntime

org = Organization([
    Agent("lead", "Lead", permissions={"research"}),
    Agent("analyst", "Analyst", "lead", {"research"}),
])
runtime = SecureRuntime(
    org, "example.sqlite3",
    grants={
        "lead": {"task.submit", "task.read"},
        "analyst": {"task.execute"},
        "reviewer": {"task.approve"},
    },
    human_ids={"reviewer"},
    models={"mock": MockModel()},
    assignments={"analyst": "mock"},
    budget=8192,
)

# Only trusted host code issues sessions.
lead = runtime.provisioner.issue_agent("lead")
analyst = runtime.provisioner.issue_agent("analyst")
reviewer = runtime.provisioner.issue_human("reviewer")

task = runtime.gateway.submit(lead, "analyst", "research", "Review the proposal")
runtime.gateway.transition(reviewer, task.id, "approve")
runtime.executor.run(analyst, task.id)
print(runtime.gateway.get(lead, task.id).result)
```

See [runtime operational notes](docs/runtime.md) before deploying and the [release checklist](docs/release-checklist.md) for validation status. The example deliberately uses a mock. Never expose the provisioner, router, SQLite database or internal Python objects to untrusted code. All database records are plaintext; no real secrets or sensitive information should be placed in demo databases.

## Roadmap

- Validate additional local models and operator machines, improve token budgeting and extend supervised recovery.
- Extend Docker validation to Windows and design production isolation before introducing untrusted workers or plugins.
- Validate and expand the opt-in research capture, improve provenance and evidence review.
- Expand browser coverage, expand n8n deployment validation, and improve the draft editor and operator onboarding.
- Validate preview installation and onboarding on additional operator machines; gather feedback on the experimental Beta and prepare later registry publication.

## Português

Framework de código aberto para organizar e supervisionar equipes de agentes de IA. Suporta hierarquias personalizáveis, autenticação local, aprovação humana, roteamento de modelos, orçamento persistente, mensagens com confirmação e memória individual/compartilhada. Execute `python -m alumicitadel.demo` para experimentar sem APIs externas. O projeto ainda é experimental; não constitui uma barreira de segurança para código não confiável.

For an existing trusted, stopped workspace, [prepare a separate upgrade copy](docs/beta3-readiness.md). The published Beta 2 installation is preserved.

Run `python -m alumicitadel resilience-check` for ten bounded offline operational scenarios, including concurrent tasks and recovery. See [operational resilience](docs/resilience.md) for the exact scope and limitations.

See [engineering references and roadmap decisions](docs/engineering-references.md) for upstream projects reviewed.

Contributions and feedback are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md). MIT license.
