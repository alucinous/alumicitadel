# Local operator guide / Guia do operador

This experimental alpha is local-first. Keep each workspace in a private
directory outside shared folders and Git repositories. Do not use actual
credentials or sensitive records in test workspaces; SQLite backups are plaintext.

## Start without external services

Python 3.11+ is required. From a checkout (or after installing the alpha wheel):

```bash
python -m alumicitadel templates
python -m alumicitadel init citadel-workspace --template corporation
python -m alumicitadel doctor --workspace citadel-workspace
python -m alumicitadel serve citadel-workspace
```

Open http://127.0.0.1:8765/ and keep the private terminal open. Use separate
role-specific tokens (never paste them in an issue, screenshot, chat or log).
The setup command creates **only** a new directory and organization JSON.
The database is created upon serving. No model is downloaded, no service is
started by setup, and no network is accessed by the default diagnostic.
The installed package also provides the `alumicitadel` command.

Presets: `corporation`, `sports_club`, `research_lab`, `game_studio`,
`monarchy`, and `custom`. The generic roles are fictional and can be edited
in the reviewer-only draft panel. Save before exporting; use a **new** dedicated
workspace/database for an exported organization. Do not overwrite an active
organization file if its database is already in use.

## Collaboration

A manager submits tasks only to direct reports with a shared permission.
The recipient of an approved or completed task can submit a linked follow-up
to their own direct report. Each follow-up has its own pending review, and
the reviewer must approve it independently. A link is provenance, not a
dependency scheduler: it does not auto-execute tasks, copy their contents,
grant their visibility or wait for completion. A participant still sees only
their own incoming and outgoing tasks; the reviewer may see all.

The mailbox supports explicit messages between direct reports and their
managers. The recipient acknowledges delivery manually. It is not a retained
chat transcript, autonomous meeting, or cross-department broadcast. Use a
common manager to coordinate across branches.

## Optional installed-model routing and budgets

```bash
python -m alumicitadel doctor --workspace citadel-workspace --ollama-model qwen2.5:3b --n8n-check
python -m alumicitadel serve citadel-workspace --ollama qwen2.5:3b --model-for specialist=qwen2.5:3b --budget 8192 --agent-budget specialist=2048
```

The flags are examples; use models already installed on your own local
Ollama server. For offline use configure Ollama to disable cloud features.
The diagnostic checks the loopback inventory and/or n8n readiness on its
default port, never downloads models, and does not prove inference or workflow
execution. CLI availability alone does not establish Docker daemon readiness.
Use `--model-for AGENT=MODEL` only with explicit `--ollama`. Trusted host
configuration selects models; agents and drafts cannot change routing.
The global and optional per-agent budget estimates reserve before inference,
then settle with provider-reported usage when available. A provider can report
more than reserved: subsequent requests are blocked rather than retroactively
rejected. Restart with the same global and per-agent budget settings. New
budget policies should use a new dedicated database; older databases can
initialize the new agent-limit policy once. The CLI does not set monetary
quotas or GPU limits.

## Backup and restore

Stop the host with Ctrl+C and ensure no other host process uses the source.
Use a private directory and keep a copy of the exact `organization.json` and
the trusted host configuration (model names and budget flags, not tokens).
For example:

```bash
python -m alumicitadel backup citadel-workspace/citadel.sqlite3 snapshot.sqlite3
python -m alumicitadel init restored-workspace --template corporation
python -m alumicitadel restore snapshot.sqlite3 restored-workspace/citadel.sqlite3 --sha256 YOUR_SAVED_SHA256
python -m alumicitadel doctor --workspace restored-workspace
```

Use the original organization configuration in the restored workspace, not
a changed preset. Restart with the original budget settings. Backup and restore
both use the SQLite snapshot API, verify database integrity, report SHA-256,
and refuse to overwrite any existing file. Replace YOUR_SAVED_SHA256 with the digest from the backup report; a mismatch leaves the destination untouched. New CLI hosts and snapshot commands also coordinate via a cooperative lock, but older or embedded runtimes must still be stopped manually. They do not copy authorization
sessions or active OS execution leases. A restored running task stays running
until independently recovered as failed; it is never automatically retried.
Do not run the original and a restored copy concurrently with real workloads.
A snapshot is not an encrypted archive, automatic backup schedule, or proof
of provenance. Store it securely, and retain the digest separately.

## Monitoring

Reviewers can view host CPU time, current/peak memory where supported, disk
usage, task and message counts, token usage and per-agent caps. The host keeps
up to 100 snapshots (taken on authorized refresh), not a background monitoring
service. No GPU, Docker child-process, Ollama-server or system-wide telemetry is
collected. The activity history is mutable local SQLite data, not forensic
logging.

## Resumo em português

1. Execute `python -m alumicitadel templates` para listar as estruturas.
2. Crie uma pasta nova com `init`, valide com `doctor` e inicie com `serve`.
3. Entre no painel usando tokens separados de gestor, executor e revisor.
4. Cada tarefa e subtarefa precisa de aprovação independente. Mensagens são
   persistentes até a confirmação pelo destinatário.
5. Pare o host antes de copiar ou restaurar o banco. Guarde também o JSON da
   organização e os parâmetros de configuração originais, sem senhas ou tokens.
6. Valide Ollama/n8n no seu próprio ambiente antes de usar integrações reais.
   O diagnóstico de inventário/prontidão não substitui essa validação.

Esta é uma versão experimental, não uma solução de produção para dados
confidenciais ou execução de código não confiável.


## Operator validation report (Windows, Linux, macOS)

```bash
python -m alumicitadel validate
python -m alumicitadel validate --ollama-model qwen2.5:3b --n8n-check
```

The first command is completely offline, using a disposable synthetic database.
The second checks the explicitly named model in local inventory and n8n
readiness. If you have configured Ollama for fully local operation and want
to run one real synthetic inference, add `--run-ollama` (the model must already
be installed). No model download is performed. The JSON summary omits session
tokens, task content, and raw errors. n8n readiness is **not** workflow execution;
validate that independently in a disposable compatible instance.
