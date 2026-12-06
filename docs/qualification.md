# System qualification

Run `bash scripts/qualify-system.sh [--outdir DIR]` on a real Linux host after installing `cyelm` on
`PATH`. Using `bash` is robust when an archive loses the executable bit. If the console script is
unavailable, the script falls back to `python3 -m cyelm`. It never uses `sudo` and writes only to its
qualification output directory.

```console
bash scripts/qualify-system.sh
```

By default, the script creates a private `cyelm-qualification.*` directory below `${TMPDIR:-/tmp}`
and prints that directory as `OUTDIR`. To choose an empty or not-yet-created directory instead:

```console
bash scripts/qualify-system.sh --outdir ./qualification-evidence
```

The script refuses an existing non-empty directory. Its terminal output is deliberately limited
to provider statuses, item counts, exit codes, per-step results, and the final qualification
result. Detailed command output and the two spores remain in `OUTDIR`; treat these files as
sensitive because real inventory evidence can contain package, application, and unit names.

For a release qualification record, retain:

- the script's complete terminal output, including `QUALIFICATION RESULT`;
- the Cyelm version and Linux distribution/release used for the run;
- the date, architecture, and whether the host was a disposable test system;
- the private `OUTDIR` evidence, or its approved secure-storage reference;
- any provider failures, inventory differences, or deviations investigated by the maintainer.

Do not publish raw spores without reviewing them according to the privacy guidance. A passing run
shows that the read-only command sequence worked on that host; it does not broaden the support
claims in the README.

## Qualification evidence (2026-12-06)

The procedure was run once, as a non-root user, on a real CachyOS (Arch derivative) x86_64
workstation running KDE Plasma on Wayland and Python 3.14. The result was PASS. The `os`, `pacman`,
`flatpak`, and `systemd` providers returned `ok`; systemd system and user scopes were collected.
The `receipts` provider also returned `ok`, with an empty result because no receipts were present.
Non-empty receipts parsing is therefore covered by mock tests only.

Validation, diffing two inventories, recovery planning, and verification all passed. Verification
covered both a match and a deliberate mismatch returning exit 1.

This is a single-host result, not a distribution support claim. Other Arch derivatives and other
distributions remain unqualified. Systemd and Flatpak parsing on other hosts also remains
unqualified.

## Provider qualification matrix

Cyelm 0.1 remains a development preview.

| Provider | Status |
| --- | --- |
| `flatpak` | Mock-tested; smoke-qualified on 1 real host (CachyOS x86_64, KDE/Wayland, 2026-12-06) |
| `os` | Mock-tested; smoke-qualified on 1 real host (CachyOS x86_64, KDE/Wayland, 2026-12-06) |
| `pacman` | Mock-tested; smoke-qualified on 1 real host (CachyOS x86_64, KDE/Wayland, 2026-12-06) |
| `receipts` | Mock-tested; real-host run returned an empty result |
| `systemd` | Mock-tested; smoke-qualified on 1 real host (CachyOS x86_64, KDE/Wayland, 2026-12-06) |
