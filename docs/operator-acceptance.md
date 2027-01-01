# Independent operator acceptance (Windows)

This is a manual acceptance checklist for an operator's actual Windows 11
machine, not evidence of completion. Keep it separate from the disposable
GitHub CI and any other projects. Use a new directory, synthetic task text,
separate host sessions, and no production credentials. Do not install packages
or overwrite an existing workspace without first checking the candidate.

## Package and local service readiness

From the installed candidate's Python environment:

```powershell
python -m alumicitadel validate
ollama list
python -m alumicitadel validate --ollama-model qwen2.5:3b --n8n-check --docker-check
```

Replace the example model with one already installed. If Ollama is not running,
record that limitation; do not pull a model automatically. With the service
configured for local-only inference, explicitly add `--run-ollama` to the
validation command to run a synthetic inference. The n8n check reports readiness
only; the Docker check reports the local engine only. For the fixed Docker
worker, use the trusted immutable ID of an already installed compatible Python
image and the documented `--docker-image sha256:...` and `--run-docker`
options. See [operator guide](operator-guide.md).

## Independent workflow acceptance

- [ ] Offline validation passes and the wheel is the chosen candidate version.
- [ ] Ollama inventory and one expressly permitted local synthetic inference pass.
- [ ] Docker engine and the fixed trusted worker pass (if Docker is in scope).
- [ ] A disposable same-network n8n instance imports the inactive sample
  workflows and uses distinct local credentials. Execution before approval is
  denied; execution after independent approval completes. See
  [n8n integration guide](../integrations/n8n/README.md).
- [ ] A fresh workspace preserves the role boundaries, profile and task history
  across a deliberate restart. Do not reuse the older production database.
- [ ] A disposable backup restores correctly; recovery preserves token estimates
  and requires independent human review.

## Keyboard and assistive-technology acceptance

Use Windows Narrator or another installed screen reader in a fresh browser
session. Do not enter genuine secrets into recordings or issue submissions.
Test at normal size and with browser zoom, then narrow the window.

- [ ] Tab reaches the skip link; Enter moves to main content. Navigation links
  take focus to their sections, and focus remains visible.
- [ ] Connect as lead, reviewer and worker independently. Headings, labels,
  task state and status feedback are understandable; hidden controls are
  omitted and forbidden actions are unavailable.
- [ ] Submit, independently approve, and execute a synthetic task using only
  the keyboard. Tab to task description/result and scroll if needed.
- [ ] In the reviewer draft, choose an agent by keyboard; focus moves to the
  editor heading. Each profile token allowance and model override is announced
  with its matching agent ID.
- [ ] Review operational history, including keyboard scrolling. Disconnect and
  confirm that the dashboard no longer exposes task or configuration content.
- [ ] Test enlarged text and a narrow viewport; report clipped content,
  unreadable contrast, focus traps, ambiguous announcements or inaccessible
  controls. Automated checks alone do not certify accessibility.

Record candidate version, Windows/Python versions, service readiness and each
test's pass/fail/not-tested status. Do not include session tokens, prompts,
private paths, screenshots containing secrets, or actual task content.
