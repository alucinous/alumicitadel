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

## Published Alpha evidence

The final Alpha commit f07922c304a95d3789dcb790dfcc8e9f0904981e passed
[133 tests in four CI jobs](https://github.com/alucinous/alumicitadel/actions/runs/53079627652),
[browser and Docker checks](https://github.com/alucinous/alumicitadel/actions/runs/53079627634),
[real service checks](https://github.com/alucinous/alumicitadel/actions/runs/53079627602),
and [packaging](https://github.com/alucinous/alumicitadel/actions/runs/53079627653).
The [publication workflow](https://github.com/alucinous/alumicitadel/actions/runs/53079849781)
confirmed [v0.1.0a1](https://github.com/alucinous/alumicitadel/releases/tag/v0.1.0a1)
as a prerelease with the wheel, source distribution and checksum manifest.

## Published experimental Beta evidence

The Beta commit db022051805dedffcef14701e78e3bf0088db615 passed
[175 regression tests on Windows/Linux Python 3.11 and 3.12](https://github.com/alucinous/alumicitadel/actions/runs/53111014559),
[browser and restricted Docker checks](https://github.com/alucinous/alumicitadel/actions/runs/53111014538),
[Ollama, n8n and supervised HTTPS capture](https://github.com/alucinous/alumicitadel/actions/runs/53111014516),
and [packaging and independent offline installation](https://github.com/alucinous/alumicitadel/actions/runs/53111014524).
The [publication workflow](https://github.com/alucinous/alumicitadel/actions/runs/53111859018)
verified the exact candidate and published [v0.1.0b1](https://github.com/alucinous/alumicitadel/releases/tag/v0.1.0b1)
as a prerelease with the wheel, source archive and checksum manifest.
These are public automated results for the tagged commit, not proof of
production readiness, independent audit, universal deployment compatibility,
or registry publication.

## Review criteria for future previews

- [ ] Validate the next preview together with offline installer on Windows/Linux Python 3.11 and 3.12.
- [ ] Verify role-aware browser onboarding, keyboard navigation and independently approved tasks.
- [ ] Validate draft and runtime profile export/import in a brand-new workspace; verify profile restart/backup binding and no migration of live state.
- [ ] Confirm actual Ollama/n8n/Docker operation on an independent Windows operator machine.
- [ ] Review threat model, isolation limits, backup and recovery, and unresolved accessibility issues.
- [ ] Document any unsupported deployment or model, validate package and release notes, choose a new tag.
- [ ] Review registry account/authentication and publication readiness; no automatic PyPI publishing.
- [ ] Obtain genuine user feedback where available; do not imply external adoption or program eligibility.

## Pre-Beta candidate validation

- Verify the [candidate distributions](publishing.md) together; the packaging
  workflow runs the bounded archive, metadata, checksum, wheel RECORD and
  runtime equivalence checks before upload and on each installer matrix job.
- Run the real browser's targeted accessibility checks; these are not a
  substitute for the manual keyboard/screen-reader acceptance.
- Use the [Windows operator acceptance](operator-acceptance.md) checklist and
  retain only sanitized results. Do not mark independent Windows acceptance
  or registry authentication complete without direct evidence.

## Pre-Beta internal review

See [audit findings and remaining limits](prebeta-audit.md). Validate transactional
linked-reservation recovery, legacy ledger migration, oldest-running queue,
strict JSON, session expiry and revocation handling. The independent Windows
operator and assistive-technology checks remain explicit release gates.

## Release hardening

- Confirm cooperative CLI workspace lock blocks overlapping snapshot/host operations.
- Confirm optional restore digest checking and refusal of unbound or unexpected database schema objects.
- Validate strict source report metadata, text digest and mandatory human review.
- Validate the installed package with the sanitized operator command.

## New operator flows

- Validate packaged setup and diagnostics, preset selection, direct mailbox and independently reviewed linked follow-ups.
- Review per-agent budget and model configuration, bounded resource samples, backup/restore, and no-overwrite behavior.
- Run `python -m alumicitadel resilience-check` in the installed preview, check all ten synthetic cases and review [scope and limitations](resilience.md).
- Recheck the latest commit Actions before a release; previous candidate evidence is historical.

## Separate operator environment checks

- Use `python -m alumicitadel.demo --ollama-check qwen2.5:3b` before trying local inference. Review the real output and token counts; do not download models or select remote providers automatically.
- Use the installed dashboard, submit with lead, confirm an independent reviewer approves and the worker executes.
- Import the inactive n8n sample workflows in a compatible same-namespace instance; verify denial before approval and normal execution afterward. Do not expose the loopback API or reuse human credentials in automated workflows.
- If Docker is used on Windows, verify the local Linux-container endpoint and installed trusted Python image. Do not treat the restricted fixed mock as a sandbox for arbitrary plugins.

## Beta 3 candidate preparation

- [ ] Review [copy-only operation and compatibility](beta3-readiness.md).
- [ ] Check the pinned published Beta 2 upgrade matrix and current schema 3 fixture.
- [ ] Confirm the exact candidate's browser and live-model smoke gates after the
  preceding post-merge startup and incomplete-answer failures.
- [ ] Review the [draft release notes](release-notes/beta3-draft.md) and retain
  exact test/CI results separately from claims of operator readiness.

## Published Beta 3 evidence

[Beta 3](https://github.com/alucinous/alumicitadel/releases/tag/v0.1.0b3) was published on 2027-01-02 from exact commit `e8afcb816597f9df6eae8e2c227e34c0ba74ae82`. See [Beta 3 final acceptance](beta3-final-acceptance.md), [the explicit release manifest](../release/beta3.json), [release notes](../release/beta3-notes.md), and [successful publication workflow](https://github.com/alucinous/alumicitadel/actions/runs/53255808893). All six exact-candidate CI workflows passed; Windows service, recovery and manual accessibility acceptance came from separate operator observations, not assumed from CI. The tag and verified release assets remain unchanged.

## Publication

Choose the preview version, create a matching Git tag and GitHub prerelease only after review, include known gaps and instructions, and attach only verified artifacts if desired. No claim of production security, verified facts, actual external adoption or sponsorship-program eligibility. Preserve real test evidence and avoid artificial engagement.
