# AlumiCitadel 0.1.0a1 — Experimental Alpha

AlumiCitadel is a local-first, MIT-licensed Python framework for organizing and supervising teams of AI agents. This is the first experimental GitHub prerelease, intended for evaluation with synthetic data and real-world contributor feedback — not production use.

## What's included

- Six configurable organization presets (company, sports club, research lab, game studio, monarchy, custom).
- Local dashboard with task review, independent approval, linked follow-up tasks, scoped messages and draft organization editor.
- Persistent task state, individual/shared memory, token accounting and optional per-agent model/budget configuration.
- Explicit supervised HTTPS source capture, bounded local resource samples and a fixed mock worker with optional restricted Docker execution.
- Guided setup, a sanitized operator validation report, cooperative workspace locks, SQLite backup/restore with optional checksum verification.
- Optional local Ollama and inactive n8n workflow examples.

## Try it safely

Python 3.11 or 3.12 is recommended. Download the wheel attached to this prerelease and install it in a virtual environment:

```bash
python -m pip install --no-deps alumicitadel-0.1.0a1-py3-none-any.whl
python -m alumicitadel validate
python -m alumicitadel init citadel-workspace --template corporation
python -m alumicitadel serve citadel-workspace
```

Open http://127.0.0.1:8765/ and authenticate using the role-specific tokens shown only in your private terminal. The default backend is offline. See the [operator guide](https://github.com/alucinous/alumicitadel/blob/v0.1.0a1/docs/operator-guide.md).

## Verified evidence

The release assets come from the exact candidate commit `f07922c304a95d3789dcb790dfcc8e9f0904981e` and are accompanied by SHA-256 checksums.

- [133 automated regression tests — Linux/Windows Python 3.11 and 3.12](https://github.com/alucinous/alumicitadel/actions/runs/53079627652)
- [Actual Chrome and Docker fixed-worker smoke checks](https://github.com/alucinous/alumicitadel/actions/runs/53079627634)
- [Real disposable Linux Ollama, n8n and HTTPS capture checks](https://github.com/alucinous/alumicitadel/actions/runs/53079627602)
- [Wheel/sdist build and independent installation](https://github.com/alucinous/alumicitadel/actions/runs/53079627653)

Hosted Linux integration checks do not validate every Windows operator deployment, model, or network topology.

## Known limitations

Experimental local-only data and trust model. Plaintext databases and backups; no production identity system, arbitrary-code sandbox, distributed scheduling, automatic backup schedule, GPU/container/service resource telemetry, or automatic verification of factual claims. Only trusted local folders and code; do not expose the current API publicly. The optional research capture supports vetted public IPv4 HTTPS URLs explicitly chosen by the trusted host.

n8n workflows were validated in a disposable same-network-namespace Linux setup, not an arbitrary Windows Docker network. Operator-side validation remains a separate check. No claim of third-party security audit or external adoption is made.

## Contribute

Open a focused issue or pull request using synthetic data. See the [contribution guide](https://github.com/alucinous/alumicitadel/blob/v0.1.0a1/CONTRIBUTING.md) and [security policy](https://github.com/alucinous/alumicitadel/blob/v0.1.0a1/SECURITY.md). Do not publish session tokens or private data.

MIT license.
