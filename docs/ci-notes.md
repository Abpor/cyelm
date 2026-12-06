# CI notes

CI grants only `contents: read`, disables persisted checkout credentials, and cancels superseded
runs on the same ref. Pull requests and pushes to `main` run separate lint, supported-Python test,
and distribution-package qualification jobs. The package job builds both distribution formats,
checks their metadata and contents, and smoke-tests the installed wheel in a clean virtual
environment.

The workflow uses only these official actions, pinned to reviewed full commit SHAs:

- `actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1` (`v7.0.1`)
- `actions/setup-python@6d4fd22b20465ccc0f7354476588e8df7c9ca0e0` (`v7.1.0`)

To re-pin an action, review the upstream release and changelog, resolve its release tag to the
immutable 40-character commit SHA from the action's official repository, replace every occurrence
of the old SHA in `.github/workflows/ci.yml`, and update both the trailing version comments there
and this list. Review the diff, confirm that every `uses:` value is a full SHA, then run the local
test, lint, format, shell-syntax, and package checks before merging.

There is no publish workflow. CI does not publish to PyPI or any other registry, and it uses no
publishing credentials or secrets.
