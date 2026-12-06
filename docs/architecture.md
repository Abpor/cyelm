# Architecture

Cyelm uses a deliberately small pipeline:

```text
CLI -> inventory coordinator -> provider registry -> shared command runner
    -> schema-1 manifest -> validate / diff / verify / recovery plan
```

Providers are functions registered in one dictionary, not plugins. Every external command goes
through `runner.run_command`, which accepts an argument list, never enables a shell, sets a
deterministic locale, passes only `HOME` and `XDG_RUNTIME_DIR` from the caller environment, captures
output with invalid bytes replaced, enforces a timeout, and distinguishes an absent executable from
a failing command. No code invokes privilege elevation.

The coordinator catches provider exceptions so a partial inventory can still be emitted. JSON
serialization sorts object keys; providers sort collections. Output is first written to a same-
directory temporary regular file with mode `0600`, then atomically replaced; explicit replacement
refuses non-regular targets.

Validation is hand-written for the stable envelope while the published JSON Schema is format
documentation. Verification is a separate filesystem operation confined to an explicit root.
Recovery planning is a pure comparison and rendering function. Live planning may collect current
read-only facts, but generated commands are never passed to the runner.

