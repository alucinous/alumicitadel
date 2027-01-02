# Registry publishing preparation

**No PyPI or TestPyPI publication has been made by this checklist.**
The [experimental Beta 3](https://github.com/alucinous/alumicitadel/releases/tag/v0.1.0b3), [Beta 2](https://github.com/alucinous/alumicitadel/releases/tag/v0.1.0b2), [Beta 1](https://github.com/alucinous/alumicitadel/releases/tag/v0.1.0b1) and [Alpha](https://github.com/alucinous/alumicitadel/releases/tag/v0.1.0a1) are on GitHub Releases. Beta 3 was published from the exact accepted candidate; see [the final evidence](beta3-final-acceptance.md). No registry workflow is enabled and no account credentials are stored here.

## Validate the chosen release candidate

Build from a clean checkout of the reviewed release commit, in an isolated
environment. The packaging job builds both wheel and source distribution, and checks metadata using Twine without publishing.
For a separate metadata check in a disposable build environment:

```bash
python -m pip install build twine
python -m build
python -m twine check dist/*
```

The candidate pipeline records SHA-256 digests of both distributions and runs
the standard-library verifier before artifact upload and again before each
independent installer check. From a trusted checkout, with the downloaded
artifact containing `dist/` and `SHA256SUMS.txt`, run:

```bash
python tools/verify_candidate.py candidate-artifact --version 0.1.0b1
```

Use the exact version declared in the candidate's `pyproject.toml` rather than
reusing the example for a later release. The verifier checks both file hashes,
name/version, license expression, Python requirement, no runtime dependencies,
wheel RECORD, required runtime and source files, safe bounded archive members,
and byte-for-byte equivalence of packaged runtime files. It reads archives
without extracting or executing them. This is not a signed provenance statement
or malicious-code scanner; trust the reviewed commit and artifact source.
The generated `candidate-report.json` is a verification receipt, not proof of
publication.

Check the version, MIT license, README, package contents, checksum manifest,
and independent wheel installation. Do not reuse an already released
version for different bytes. Confirm the Windows/Linux, browser, Docker,
Ollama, n8n and research checks for the exact candidate commit. Record
operator-specific limitations; initial Beta approval is distinct from
production readiness.

## Explicit registry setup (maintainer action required)

1. Confirm the normalized distribution name `alumicitadel` in the actual
   registry account. Availability cannot be assumed from an absent search result.
2. Create or use a maintainer-owned TestPyPI account and a separate PyPI
   account. Prefer testing publication and independent installation on TestPyPI
   before the production index. The test registry is separate and may prune projects.
3. Configure a pending Trusted Publisher for a new project, or add a Trusted
   Publisher to an existing project only if the maintainer controls it.
   Bind it to owner `alucinous`, repository `alumicitadel`, the exact future
   publishing workflow filename, and the dedicated protected GitHub environment.
4. Review and add the publishing workflow only after deciding the release
   version and environment approvals. Restrict OIDC `id-token: write` to
   the actual publication job; build and verify artifacts in separate jobs,
   and use only the reviewed candidate's distribution files. Do not store
   long-lived PyPI tokens in source, workflows, screenshots or issue text.
5. Publish to TestPyPI only after explicit setup and validation, then install
   from that separate registry in a clean environment. Publish to PyPI
   only after maintainer approval; verify package name, version and files.
   No fake downloads, reviews or adoption claims.

Official references:

- [Creating a project with a pending Trusted Publisher](https://docs.pypi.org/trusted-publishers/creating-a-project-through-oidc/)
- [Adding a Trusted Publisher](https://docs.pypi.org/trusted-publishers/adding-a-publisher/)
- [Publishing with a Trusted Publisher](https://docs.pypi.org/trusted-publishers/using-a-publisher/)
- [Using TestPyPI](https://packaging.python.org/en/latest/guides/using-testpypi/)

The planned registry destination is not verified or reserved. This checklist
does not claim name availability, account ownership, or sponsorship eligibility.
