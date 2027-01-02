# Beta 3 final acceptance and release evidence

[Beta 3 (0.1.0b3)](https://github.com/alucinous/alumicitadel/releases/tag/v0.1.0b3) was published on 2027-01-02 as an experimental GitHub prerelease.
The immutable release tag points to `e8afcb816597f9df6eae8e2c227e34c0ba74ae82`. The [publication workflow](https://github.com/alucinous/alumicitadel/actions/runs/53255808893)
verified all six exact-candidate workflows and the candidate distributions before
publishing. The [release manifest](../release/beta3.json) records the separate
operator-reported gates; [release notes](../release/beta3-notes.md) document
the evidence and remaining limits. The automatic local report leaves manual
fields not tested by design; those fields are supported by distinct operator
observations. Earlier releases remain unchanged.

The procedure below records the gate used for this release, not instructions to
re-publish the existing version or replace any existing tags/assets.
The preceding 0.1.0b3.dev8 main commit
[527b2162d300a492a03be3d17c6dd026e5e88b4c](https://github.com/alucinous/alumicitadel/commit/527b2162d300a492a03be3d17c6dd026e5e88b4c)
passed all six push workflows: [tests](https://github.com/alucinous/alumicitadel/actions/runs/53234566719),
[package and historical upgrade](https://github.com/alucinous/alumicitadel/actions/runs/53234566683),
[browser/Docker](https://github.com/alucinous/alumicitadel/actions/runs/53234566728),
[live services](https://github.com/alucinous/alumicitadel/actions/runs/53234566665),
[semantic memory](https://github.com/alucinous/alumicitadel/actions/runs/53234566742)
and [planning](https://github.com/alucinous/alumicitadel/actions/runs/53234566756).
Those results are historical, not evidence for a different candidate build.

## Exact version-numbered candidate

1. Select the reviewed main commit with package version 0.1.0b3 and all six
   successful **push** workflows for that exact commit. No use of branch or
   historical results as main-candidate results.
2. Obtain the single unexpired `alumicitadel-preview-candidate` ZIP artifact
   from its Preview package workflow. Record artifact ID, SHA-256 archive
   digest, selected commit and workflow IDs. Verify the downloaded ZIP
   digest independently before extracting into a new directory.
3. Run the trusted checkout's `tools/verify_candidate.py candidate-artifact
   --version 0.1.0b3` (as one command); compare the verification report
   with `candidate-report.json` included in the artifact. The verifier checks
   both distributions, wheel RECORD and runtime equivalence. It is not
   a signature or malicious-code scanner.
4. Install the exact verified wheel offline in a new virtual environment.
   Run the installed CLI using isolated Python. Preserve the old installation
   and never install over the existing workspace.

## Independent Windows and accessibility gates

Follow [independent Windows acceptance](operator-acceptance.md) with the
exact candidate artifact and the [copy-only upgrade procedure](beta3-readiness.md).
Use only synthetic tasks and new directories, an already installed trusted
cloud-disabled Ollama daemon/model and explicitly selected installed Docker
image IDs; no model or image pulls, paid/hosted API, existing n8n database,
public port or production credentials. Keep the CLI host on loopback.

Record only candidate commit, artifact digest, version, environment versions
and pass/fail/not-tested results. The release gate requires observed pass
results for offline installation and resilience/evaluation, local inference,
fixed Docker worker, isolated real n8n workflow, independent role approval
and persistence over restart, backup/recovery, and copy-only upgrade of a
disposable workspace with its original database unchanged. Test keyboard
navigation, zoom/narrow viewport and an actual screen reader using the
documented acceptance checklist. Hosted CI is not a substitute for these
manual gates. Do not publish on a failure or not-tested status.

## Historical explicit prerelease publication gate

The dedicated workflow `.github/workflows/publish-beta3.yml` triggers only
on a main push changing `release/beta3.json`. This file and the final notes
`release/beta3-notes.md` were deliberately absent at candidate preparation.
After actual acceptance they were reviewed and committed separately. The manifest must
contain version, exact main target, all six successful workflow run IDs
(keys tests, browser, live, package, semantic, planning), the exact artifact
ID/digest, and explicit operator gate observations:

- acceptance.windows: offline, ollama, docker, n8n, role_restart,
  backup_recovery, upgrade_copy.
- acceptance.accessibility: keyboard, narrow_zoom, screen_reader.

Every listed status was required to be the string "passed", based on actual evidence,
not an assumed result. The workflow validates declared gates and exact CI
and artifact identity, not the truth of human observations. It re-verifies
the candidate distributions and report, compares target version, requires
release notes naming the target, and refuses to modify an existing release
or inconsistent tag. Publication creates a new GitHub **prerelease** only,
not a PyPI release. Do not change the published Beta 2 or claim production
readiness, independent certification or sponsorship eligibility.

The gate cannot be bypassed by treating a healthy CI as operator or manual
accessibility acceptance. The release manifest was created only after these checks were completed. The
publication workflow refuses to overwrite the existing release or inconsistent tag.
