# Development preview release checklist

Use an explicit release tag only after reviewing the selected commit. Do not mark this checklist complete merely because local mock tests pass.

## Reproducible checks

- Run `python -m unittest discover -s tests -v`; check all four Windows/Linux Python CI jobs.
- Build and install the wheel in an isolated environment. Confirm `python -m alumicitadel.demo` works and the packaged web assets load.
- Run the optional **Integration smoke** workflow for the actual Docker fixed-worker and Chrome browser checks; inspect job results and the screenshot if available.
- Review changes for plaintext credentials, personal data, unintended files, broad permissions and accidental external calls.
- Confirm README quick start, runtime notes, support expectations, license, and changelog are accurate.

## Candidate evidence

The 0.1.0a1 candidate passed 111 offline tests across [Windows/Linux CI](https://github.com/alucinous/alumicitadel/actions/runs/53043645984), [real Docker and Chrome smoke](https://github.com/alucinous/alumicitadel/actions/runs/53043254726), and [wheel/source distribution build and install](https://github.com/alucinous/alumicitadel/actions/runs/53043645976). [Live service CI](https://github.com/alucinous/alumicitadel/actions/runs/53043645931) passed real Ollama CPU inference, HTTPS capture, and n8n 3.7.9 credential/workflow import and supervised execution on disposable Linux. An earlier n8n initialization failure was fixed by waiting for database readiness before importing credentials. This does not validate separate-network Windows deployments. These are evidence for the tested commit, not a published release.

## Release hardening

- Confirm cooperative CLI workspace lock blocks overlapping snapshot/host operations.
- Confirm optional restore digest checking and refusal of unbound or unexpected database schema objects.
- Validate strict source report metadata, text digest and mandatory human review.
- Validate the installed package with the sanitized operator command.

## New operator flows

- Validate packaged setup and diagnostics, preset selection, direct mailbox and independently reviewed linked follow-ups.
- Review per-agent budget and model configuration, bounded resource samples, backup/restore, and no-overwrite behavior.
- Recheck the latest commit Actions before a release; previous candidate evidence is historical.

## Separate operator environment checks

- Use `python -m alumicitadel.demo --ollama-check qwen2.5:3b` before trying local inference. Review the real output and token counts; do not download models or select remote providers automatically.
- Use the installed dashboard, submit with lead, confirm an independent reviewer approves and the worker executes.
- Import the inactive n8n sample workflows in a compatible same-namespace instance; verify denial before approval and normal execution afterward. Do not expose the loopback API or reuse human credentials in automated workflows.
- If Docker is used on Windows, verify the local Linux-container endpoint and installed trusted Python image. Do not treat the restricted fixed mock as a sandbox for arbitrary plugins.

## Publication

Choose the preview version, create a matching Git tag and GitHub prerelease only after review, include known gaps and instructions, and attach only verified artifacts if desired. No claim of production security, verified facts, actual external adoption or sponsorship-program eligibility. Preserve real test evidence and avoid artificial engagement.
