# AlumiCitadel

**Build. Organize. Orchestrate.**

Local-first, open-source multi-agent orchestration framework with customizable organizational hierarchies.

## Status

Early development (0.1.0.dev0). The current core validates organization trees and checks direct delegation permissions. An in-memory task manager supports approval, rejection, start, completion and failure transitions with event records. It does not yet execute tools, authenticate actors, call AI models, persist memory, or provide a security sandbox.

## Quick start

Requires Python 3.11+. No runtime dependencies.

```bash
git clone https://github.com/alucinous/alumicitadel.git
cd alumicitadel
python -m unittest discover -s tests -v
```

```python
import json
from pathlib import Path
from alumicitadel import Organization

org = Organization.from_dict(json.loads(Path("templates/corporation.json").read_text()))
print(org.can_delegate("leader", "supervisor", "research"))
```

Five example organizations: monarchy, corporation, sports club, research lab and game studio.

Delegation requires a direct reporting relationship and explicit permission for both agents. This is a policy primitive, not an authentication or execution boundary.

## Roadmap

- Persistent task lifecycle and audit events
- Human approval and tool authorization
- Local model adapters and optional external providers
- SQLite memory and organizational editor
- n8n integration

## Português

Framework de código aberto para organizar equipes de agentes de IA. A versão inicial valida hierarquias e permissões de delegação. Inclui gerenciamento de estados de tarefas em memória, mas ainda não executa ferramentas nem realiza chamadas a modelos. Os cinco exemplos JSON podem ser personalizados.

Contributions and feedback are welcome. MIT license.

## Security and messaging (experimental)

Use `Provisioner` to issue sessions for registered agents and separately configured human identities. Route task operations through `TaskGateway`, and configure a persistent security audit. `Mailbox` requires explicit `message` permission on both ends of a direct reporting relationship. Messages are bounded, in-memory text, and are removed on receipt.

**Trust boundary:** these Python objects are not a sandbox. Only trusted host code may access the manager, session issuer, database and provisioner. Do not execute untrusted agent code in the same process. OS-level isolation, durable messaging and production authentication are not implemented.

## Segurança e comunicação (experimental)

Use o Provisioner para emitir sessões de identidades cadastradas e o TaskGateway para operações autenticadas. A comunicação exige permissão explícita message e vínculo hierárquico direto. A caixa de mensagens é temporária e limitada. Os componentes internos devem permanecer sob controle do processo confiável; não constituem isolamento de código não confiável.

## Experimental model execution and storage

The ModelRouter assigns trusted adapters to agent IDs and reserves a process-local estimated budget before requests. Executor requires an approved task and authenticated gateway transitions; model output is text only. DurableMailbox persists messages in SQLite with destructive receipt. Memory supports human-approved private and shared records with explicit read permission. ProcessMockModel runs a fixed trusted mock in a separate Python process, not a security sandbox. These modules are experimental and are not all wired into SecureRuntime. Real Ollama inference, provider token accounting, durable budgets, reliable message acknowledgement and OS-level sandboxing remain pending.
