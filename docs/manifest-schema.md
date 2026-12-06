# Spore manifest schema 1

A spore is a UTF-8 JSON object with `schema_version: 1`, the producing `cyelm_version`, and a
`providers` object. Each provider entry contains:

- `status`: `ok`, `unavailable`, `failed`, or `unsupported`;
- `data`: provider-specific JSON, present for every status;
- optional `error`: a human-readable explanation;
- optional `warnings`: sorted descriptions of malformed records that were skipped.

`unavailable` means a required executable is missing. An empty successful query is `ok` with an
empty collection. `failed` means a command or collection operation failed. `unsupported` means
the host platform is outside that provider's declared support.

The optional `generated_at` is included only with `--timestamp`; optional `hostname` is included
only with `--include-hostname`. Their omission makes default output reproducible for the same
system state. Object keys and provider collections have deterministic ordering.

The shipped [JSON Schema](../src/cyelm/schemas/spore-1.json) is documentation and package data. The
CLI uses a small hand-written validator so Cyelm has no runtime dependency on a schema package. The
two descriptions may drift and must be reviewed together when the format changes. Unknown schema
versions are rejected instead of guessed.

