# Practical walkthroughs

All examples use fictional tasks and the default offline mock. They do not
represent external adopters, verified business results, actual matches or
real research findings. Python 3.11+ and a checkout or installed package are
sufficient. Never paste private tokens into screenshots or issue reports.

## Company: independent delegation

Create a new demo workspace in a private directory:

```bash
python -m alumicitadel init company-demo --template corporation
python -m alumicitadel doctor --workspace company-demo
python -m alumicitadel serve company-demo
```

Open http://127.0.0.1:8765 and use the corresponding role-specific tokens
from the local terminal. Use one role at a time:

1. Connect as `leader` (CEO). In **Delegate a task**, choose `supervisor`
   (Operations Manager), permission `research`, and description
   “Draft a fictional onboarding checklist for a three-person team.”
2. Disconnect and connect as the independent `reviewer`. Open the pending
   task, read its description, and explicitly approve it.
3. Disconnect and connect as `supervisor`. Select the approved task and
   execute it. The offline backend returns a simulated response, not a real plan.
4. While still connected as `supervisor`, create a linked follow-up assigned
   to `specialist` (Business Analyst), using the completed parent task and
   description “Review the fictional checklist for missing steps.”
5. Switch to reviewer and approve the follow-up separately. Switch to
   `specialist` and execute it. Review the result and activity as reviewer.

The lead and the specialist do not automatically inherit access to both
tasks. Every follow-up has its own authorization and approval. The model
output is text only and never becomes a shell command or tool invocation.

## Sports club and research lab

Use a **different** new workspace rather than overwriting the company:

| Preset | Folder | Example first task |
|---|---|---|
| `sports_club` | `club-demo` | Plan a fictional training-week checklist |
| `research_lab` | `lab-demo` | Draft a synthetic literature-review outline |
| `game_studio` | `studio-demo` | Outline an original game prototype |
| `monarchy` | `kingdom-demo` | Draft a fictional council meeting agenda |

For the club:

```bash
python -m alumicitadel init club-demo --template sports_club
python -m alumicitadel serve club-demo
```

Repeat the same supervisor/reviewer/specialist flow. The role labels change
with the preset. Stop the previous host before using the same port; use
distinct workspaces and never reuse sessions or databases across organizations.
The examples do not retrieve sources, install Ollama models, or contact
external providers.

## Custom organization and model profile

In the current development preview, connect as reviewer, use the organization
editor to select or edit a preset, save the draft, and export its JSON.
Configure an optional runtime profile, keeping **Offline mock** until you
have verified local services. Export the profile and create another workspace
using the commands in the [operator guide](operator-guide.md#runtime-profiles-development-preview).
An exported profile is not a deployment, and the active organization is unchanged.

## Real interface preview

The following screenshots are **actual synthetic browser-test captures**
from the [development preview integration run](https://github.com/alucinous/alumicitadel/actions/runs/53082331193),
not mockups or customer installations. The Ollama model labels shown in the
editor are synthetic validation fixtures; they are not installed model recommendations.

![Reviewer operations panel showing onboarding and a completed synthetic task](images/prebeta-operations.png)

![Organization editor and a runtime profile using synthetic model labels](images/prebeta-editor.png)

[Mobile viewport screenshot](images/prebeta-mobile.png)

## Português

Comece com uma estrutura genérica. O gestor envia uma tarefa ao subordinado,
o revisor aprova, e o executor realiza a tarefa. O mock retorna uma resposta
simulada. Uma subtarefa vinculada também exige aprovação independente.
Para usar sua própria hierarquia, exporte o rascunho validado e o perfil,
crie uma pasta nova e siga o guia do operador.
