# Contributing

Thanks for trying AlumiCitadel. The project is an experimental local-first,
MIT-licensed Python framework. Feedback and small reproducible fixes are welcome.

1. Fork the repository and make a focused branch.
2. Use Python 3.11 or 3.12. No third-party runtime dependency is needed.
3. Run `python -m unittest discover -s tests -v` and
   `python -m alumicitadel validate` from the checkout.
4. Include a regression test for a behavioral change. Explain what was tested
   and whether an optional integration was real or simulated.
5. Open a pull request; describe scope, rationale, and limitations.

Use synthetic task text and temporary databases. Do not commit credentials,
private logs, real data, SQLite files or model output containing personal
information. Do not change the default offline behavior or weaken approval,
routing or storage boundaries for convenience. Discuss significant architectural
changes in an issue first. See [Security](SECURITY.md) for private reporting.

## First contributions

Useful items include making the onboarding clearer, validating documentation
on Windows/macOS/Linux, accessibility feedback, and regression coverage for
the local dashboard. Check [open issues](https://github.com/alucinous/alumicitadel/issues)
before starting. Please report only validation actually performed.
