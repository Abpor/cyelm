# Cyelm

**Infrastructure that remembers.**

Cyelm is an independent, open-source, local-first Linux environment inventory and
verification tool. It records a deterministic JSON “spore” describing selected parts of a
machine, compares spores, verifies standalone files, and writes recovery plans that a human
can review. Cyelm is read-only: it does not install, remove, enable, start, or alter software.

Cyelm is for people responsible for Linux workstations and small groups of machines who want
a transparent record of what was present without adopting a configuration-management system.
It uses the Python standard library at runtime and never transmits data.

## What it is—and is not

Cyelm complements rather than replaces Ansible, Chezmoi, backup software, and NixOS. Those
tools respectively converge systems, manage selected configuration files, preserve data, or
define a system declaratively. Cyelm observes a deliberately narrow set of environment facts,
detects change, verifies files, and explains possible recovery actions. It is not a backup,
package manager, compliance scanner, or remediation engine.

## Install

Python 3.11 or newer is required.

```console
python3 -m pip install .
cyelm --version
```

For development:

```console
python3 -m venv .venv
.venv/bin/pip install -e '.[dev]'
.venv/bin/pytest -q
```

## Quick start

The commands below are safe to run: they only read system state. An output path must not
already exist unless `--force` is supplied, and created output files have mode `0600`.

```console
cyelm inventory --output example-host.json
cyelm validate example-host.json
cyelm inventory --provider os --format text
cyelm diff baseline.json example-host.json
cyelm doctor
cyelm verify checksums.txt --root /opt/example-app
cyelm recovery plan baseline.json --against example-host.json
```

Typical text inventory output:

```text
Cyelm spore schema 1
flatpak: unavailable: flatpak executable not found
os: ok
pacman: ok
receipts: ok
systemd: ok
```

Recovery output always begins with `PLAN ONLY - nothing executed`. Commands shown in a plan
are suggestions for a human; Cyelm never runs them.

## Commands and exit codes

- `inventory`: provider selection, JSON or text output, optional timestamp and hostname.
- `validate`: validate schema version 1 without a third-party schema library.
- `diff`: report added, removed, and changed provider data.
- `verify`: check a sha256sum-format list or standalone receipt below an explicit root.
- `doctor`: explain provider availability.
- `recovery plan`: compare a desired spore with another spore or live read-only inventory.
- `schema-version`: print the supported schema version.

Exit code 0 means success or no findings; 1 means verification findings or manifest
differences; 2 means usage or input error; 3 means at least one inventory provider failed.
Exit code 70 means an unexpected internal error, and 130 means the process was interrupted.
Unavailable and unsupported providers are recorded but do not make inventory fail. The global
`--json` option selects JSON output for `inventory`, `diff`, and `doctor`; `doctor` is
informational and always exits 0. The global option does not apply to `validate`, `verify`, or
`schema-version`; use `verify --format json` when JSON verification output is needed.

## Support matrix

Cyelm 0.1 is a development preview.

| Capability | Status | Notes |
| --- | --- | --- |
| `os` | Mock-tested; smoke-qualified on 1 real host (CachyOS x86_64, KDE/Wayland, 2026-12-06) | `/etc/os-release`, kernel, architecture, memory |
| pacman | Mock-tested; smoke-qualified on 1 real host (CachyOS x86_64, KDE/Wayland, 2026-12-06) | Explicitly installed native and foreign packages with versions |
| `flatpak` | Mock-tested; smoke-qualified on 1 real host (CachyOS x86_64, KDE/Wayland, 2026-12-06) | System and user applications only, with origin |
| systemd | Mock-tested; smoke-qualified on 1 real host (CachyOS x86_64, KDE/Wayland, 2026-12-06) | System and user enabled unit files, including enabled timer unit files |
| `receipts` | Mock-tested; real-host run returned an empty result | Fixed system receipt directories only; non-empty parsing is mock-tested only |
| Other package managers | planned | No collection in 0.1 |
| Non-Linux systems | unsupported | Providers return an explicit status |

“Mock-tested” means parsing against deterministic synthetic command and filesystem fixtures is
exercised in CI; it is not by itself a claim that a provider works against the real tool.
When `cyelm doctor` is run on a Linux host it provides a real-system availability smoke check only;
it does not turn synthetic parser coverage into field verification.

Maintainers can run the read-only [system qualification procedure](docs/qualification.md) and
record real-host evidence without changing these support claims.

On 2026-12-06, the qualification procedure passed once on one real CachyOS x86_64 workstation
running KDE Plasma on Wayland. This single-host result is not a distribution support claim. Other
Arch derivatives and distributions remain unqualified, as do systemd and Flatpak parsing on other
hosts.

The pacman `native` and `foreign` lists contain only explicitly installed packages, from
`pacman -Qqen` and `pacman -Qqem`; dependencies installed as dependencies are omitted. Versions
come from `pacman -Q`. A manifest therefore records what the user chose to install, not every
installed package, and recovery plans install only those listed packages while pacman resolves
dependencies. Flatpak collection uses `--app`: applications are listed, but runtimes and extensions
are omitted and are pulled in as dependencies.

## Privacy and safety

Cyelm never transmits anything. By default it records no hostname or timestamp, and it never
collects environment variables, shell history, arbitrary home-directory contents, or secrets.
Hostname collection requires `--include-hostname`. See [docs/privacy.md](docs/privacy.md).

For an explicit `--output` file, Cyelm briefly creates a hidden sibling temporary file with mode
`0600` in the output directory. A crash or forced termination can leave that temporary file behind.
Cyelm does not fsync the output directory and makes no claim of durability across a system crash.
The external tools it queries (`pacman`, `flatpak`, `systemctl`) are invoked read-only but may create
their own caches or take locks. All external commands are invoked without a shell, receive standard
input from `/dev/null`, run with `LC_ALL=C`, and time out. Their environment contains only `LC_ALL`,
a fixed `PATH=/bin:/usr/bin`, and `HOME` and `XDG_RUNTIME_DIR` when set. Tools installed only through
NixOS, Guix, `/usr/local/bin`, or another custom path are not found, and custom `XDG_DATA_HOME` is not
passed; user-scope Flatpak and systemd queries use their default locations.
Cyelm never invokes `sudo` or implicitly elevates privileges. Verification is confined below
`--root`; each component is opened without following symlinks, and absolute paths, parent traversal,
and symlinks are rejected or reported. Verification reports hashes only; a writer with access to
`--root` can still replace regular files between separate verification runs. Review a
manifest before sharing it: package and application names can still disclose how a system is
used.

## Limitations and roadmap

Version 0.1 inventories a small, explicit surface and does not preserve application data or
configuration. Future work may add more Linux package providers, richer receipt tooling, and
signed spores without weakening the local-first or read-only model.

The packaged `schemas/spore-1.json` file is documentation and package data. Runtime validation is
implemented separately by hand to avoid a runtime schema dependency, so the two descriptions may
drift and should be reviewed together when the format changes.

Brief glossary: a **spore** is one manifest; a **strain** is a related sequence of spores;
**hypha** may describe a recovery relationship; a **colony** may describe several machines.
Only “spore” is part of the 0.1 file format.

Licensed under Apache-2.0. Published by nCrypt Labs. Built by [Rob Parkes](https://robertparkes.com/).

