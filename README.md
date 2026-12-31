# AlumiCitadel

Local-first, open-source Python framework for organizing and supervising teams of AI agents. Customize a hierarchy for a company, sports club, game studio, research lab or monarchy.

**Development preview — not production-ready.** Python 3.11+; no third-party runtime dependencies.

## Quick start

```bash
git clone https://github.com/alucinous/alumicitadel.git
cd alumicitadel
python -m unittest discover -s tests -v
python -m alumicitadel.demo
```

The demo creates a temporary SQLite database, provisions three local identities, delegates a task, obtains independent human approval (simulated by trusted demo code), invokes a mock worker in a separate process, records the result, acknowledges a message and reads approved memory. No network connection or model download is required.

To explicitly try an already installed Ollama model on your own machine:

```bash
python -m alumicitadel.demo --ollama qwen2.5:3b
```

The adapter targets only `http://127.0.0.1:11434/api/generate`. Start Ollama and install the model separately. This smoke test requires a working local Ollama service; automated tests mock the HTTP response and do not prove real inference.

## Features

| Component | Current capability |
|---|---|
| Organization | Validated hierarchies, explicit direct delegation and immutable edits |
| Tasks | Authenticated submission, independent approval, persisted results, scoped listing and supervised interrupted-task recovery |
| Execution | Per-agent model routing; approved tasks only; text output, never automatic tool execution |
| Budget | SQLite reservations and provider-reported usage when available; estimated otherwise |
| Messaging | Persistent mailbox with recipient-only peek and acknowledgement |
| Memory | Human-approved private/shared records; agent-scoped reads and explicit policy |
| Skills and evidence | Opt-in deterministic skills with explicit grants, literal matching against supplied sources and mandatory human review |
| Process separation | Fixed mock subprocess; optional restricted Docker mock worker (command contract tested, live engine pending) |
| Local API | Loopback-only JSON transport with existing bearer sessions; no remote or provisioning endpoints |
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

See [runtime operational notes](docs/runtime.md) before deploying. The example deliberately uses a mock. Never expose the provisioner, router, SQLite database or internal Python objects to untrusted code. All database records are plaintext; no real secrets or sensitive information should be placed in demo databases.

## Roadmap

- Validate real local inference, improve token budgeting and extend supervised recovery.
- Validate the optional Docker worker on a real engine and design production isolation before introducing untrusted workers or plugins.
- Expand the initial offline evidence matching and approved deterministic skills; add safe source retrieval only after an isolation and provenance design.
- Expand the local API, validate n8n integration and build an organizational editor UI.
- Prepare an installable preview release with usage guides and contribution examples.

## Português

Framework de código aberto para organizar e supervisionar equipes de agentes de IA. Suporta hierarquias personalizáveis, autenticação local, aprovação humana, roteamento de modelos, orçamento persistente, mensagens com confirmação e memória individual/compartilhada. Execute `python -m alumicitadel.demo` para experimentar sem APIs externas. O projeto ainda é experimental; não constitui uma barreira de segurança para código não confiável.

Contributions and feedback are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md). MIT license.
