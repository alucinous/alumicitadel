# Local operator guide / Guia do operador

This experimental preview is local-first. Keep each workspace in a private
directory outside shared folders and Git repositories. Do not use actual
credentials or sensitive records in test workspaces; SQLite backups are plaintext.

## Offline installer (next development preview)

Download a wheel and SHA256SUMS.txt from the same trusted GitHub release
or CI artifact. Keep the installer checkout and downloads outside shared
directories. Example for the published Alpha wheel:

```bash
python tools/install.py --wheel alumicitadel-0.1.0a1-py3-none-any.whl --checksums SHA256SUMS.txt --destination citadel-install --template sports_club
```

The destination must not exist, and its parent must already exist. The
installer verifies the checksum before writing, creates its own venv with
bundled pip, installs only the supplied wheel without index/dependencies,
runs synthetic offline validation and initializes a workspace without a database.
An interruption leaves an INSTALL_INCOMPLETE marker where possible; inspect
it, leave existing data untouched, and use a new directory for a retry.
A matching checksum does not authenticate an untrusted download.

Start separately from a private terminal:

Windows PowerShell:
```powershell
& ".\citadel-install\venv\Scripts\python.exe" -I -m alumicitadel serve ".\citadel-install\workspace"
```

Linux/macOS:
```bash
./citadel-install/venv/bin/python -I -m alumicitadel serve ./citadel-install/workspace
```

No Ollama, Docker, n8n, or network is needed for the default mock.
The installer does not configure OS startup, firewall, PATH or existing workspaces.
On Linux, Python must include its standard venv/ensurepip support; install
that prerequisite using your distribution's normal package manager if missing.

Em português: baixe o wheel e o SHA256SUMS.txt correspondentes de uma fonte
confiável. O instalador cria uma pasta nova, valida a integridade e inicializa
um ambiente independente. Não instala serviços externos nem modifica o Python
do sistema. Inicie o painel separadamente usando o comando acima.

## Upgrade an existing trusted workspace

Use [copy-only preparation](beta3-readiness.md) with the new installed version,
while the existing host is stopped. Preserve the old installation and profile.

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

In the development preview, a reviewer can save and export the draft, then
import that JSON into an independent workspace:

```bash
python -m alumicitadel init new-workspace --organization organization-draft.json
python -m alumicitadel serve new-workspace
```

The import validates the entire configuration and reserved identity before
creating the destination, refuses existing directories, and copies no database,
tasks, memory, or tokens. Use the new host's separately issued sessions.
The dashboard guide is role-specific and does not grant permissions.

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

## Runtime profiles (development preview)

In the reviewer-only organization editor, save the draft first. Select a
backend, global allowance, optional per-executor budgets and, for Ollama,
the installed default model and optional agent overrides. Docker fixed mock
requires a trusted installed immutable image ID; it is not arbitrary-code execution.
The server validates the saved draft revision, strict schema and organization
fingerprint. Validation is offline; it does not query providers, start services,
change the current model, or reserve any budget. Editing/reloading the draft
resets the form. Export both JSON files, then run:

```bash
python -m alumicitadel init new-workspace --organization organization-draft.json
python -m alumicitadel profile-check new-workspace runtime-profile.json
python -m alumicitadel serve new-workspace --profile runtime-profile.json
```

Use the same profile for restarts and retain it alongside backups. The
profile-bound database refuses a changed/omitted profile, and an existing
unprofiled database refuses profile activation. This is a cooperative
current-version guard, not cryptographic protection against local writers or
older runtimes. Keep databases and configurations private. Profile mode does
not accept competing CLI backend, budget, model or research options; explicitly
configured research remains available through the separate manual CLI workflow.
The profile does not guarantee installed models, usable images, hard token
limits, or that Ollama itself is configured offline. Verify services first and
configure Ollama with cloud functionality disabled before actual inference.

Em português: salve o rascunho, configure modelo e limites, exporte ambos os
JSONs e crie um espaço novo. Não altere um banco ativo; guarde o perfil original
para reiniciar ou restaurar. Os limites representam contabilidade estimada,
não uma garantia de limite rígido no provedor.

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
sessions or active OS execution leases. The profile binding is preserved in a snapshot; a restored profile-bound workspace requires its original JSON profile. A restored running task stays running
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

### Optional Docker diagnostics and recovery

```bash
python -m alumicitadel doctor --docker-check
python -m alumicitadel doctor --docker-image sha256:YOUR_INSTALLED_IMAGE_ID
python -m alumicitadel validate --docker-image sha256:YOUR_INSTALLED_IMAGE_ID --run-docker
```

Replace the placeholder with the exact locally installed 64-hex SHA-256
image ID from a trusted Python image. The first command checks the explicitly
local Linux-container engine; the second also inspects the specified image.
Only the third runs the fixed synthetic worker after both checks pass.
No image pull, remote context, container mount, or automatic retry. If Docker
Desktop uses a different endpoint than the configured standard local named
pipe, the diagnostic reports unavailable rather than trying other contexts.
On macOS/rootless Linux the expected default socket may be absent.

Workspace doctor output now counts failed/running tasks and outstanding
budget reservations without exporting task content. A reservation is not
necessarily orphaned: do not release it automatically. Recover interrupted
tasks only via the independent reviewer flow after confirming the execution
is no longer live, then submit a separately approved new task if appropriate.


### Pre-Beta recovery and session behavior

Before starting this preview on an existing workspace, stop all hosts and
create a backup with the previous version. The budget ledger adds nullable
task linkage and a unique index; use only the new host with the migrated
database. Restore the pre-migration snapshot and matching profile for rollback.

Human reviewers with read and recovery grants can inspect a separate
oldest-first list of up to 100 running tasks, even when they no longer appear
in the recent task list. Confirm the execution is interrupted before selecting
**Recover interrupted**. The lease blocks recovery of a live execution.
Linked open reservations become interrupted estimates atomically with the
failed task; the estimate remains charged. Legacy unlinked open reservations
remain unchanged and are reported separately. No automatic retry or refund
occurs. A terminal execution failure also closes any still-open linked
reservation as an interrupted estimate, without refund. For a disposable
operational acceptance report run `python -m alumicitadel resilience-check`
([scope and limitations](resilience.md)).

The dashboard clears task and configuration views when the session expires,
when a request returns HTTP 403, or when navigating away. Reconnect using a
valid host-issued token. Disconnecting the browser is not server-side
revocation; the host controls session expiry and revocation. See the
[internal review](prebeta-audit.md) for limitations.
