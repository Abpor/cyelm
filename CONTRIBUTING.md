# Contributing

Thank you for helping make Cyelm dependable and unsurprising.

Use Python 3.11 or newer. Create a virtual environment, install `.[dev]`, and run:

```console
pytest -q
ruff check .
ruff format --check .
```

Changes must preserve the read-only contract, standard-library-only runtime, deterministic
default output, and absence of personal data in fixtures. New providers should be small,
registered in `cyelm.providers.PROVIDERS`, use the shared command runner, tolerate malformed
lines, and have synthetic tests for success, empty output, command absence, and failure.

Do not include real hostnames, user paths, credentials, command output from a personal system,
or identifying metadata. Explain user-visible changes in `CHANGELOG.md`. By contributing, you
agree that your contribution is licensed under Apache-2.0.

Maintainers may set `CYELM_PRIVATE_MARKERS_FILE` to a private file of case-insensitive regular
expressions when running the hygiene tests; the private list itself is never stored in this repository.

