# Providers

All providers return the same status envelope and collect a narrow data set.

## OS

Reads `/etc/os-release` and `/proc/meminfo`, plus Python's kernel and architecture interfaces.
It does not read a hostname unless the inventory command explicitly requests one.

## pacman

Supported on Arch Linux and derivatives identified by `ID` or `ID_LIKE`. The `native` and `foreign`
lists come from `pacman -Qqen` and `pacman -Qqem`, so they contain explicitly installed packages
only; packages installed as dependencies are not listed. Versions come from `pacman -Q`. A manifest
therefore records what the user chose to install, not every installed package. Recovery plans
install only the listed packages, and the package manager resolves their dependencies. Cyelm never
performs a sync, install, removal, or database refresh. For the two filtered queries only, pacman's
exit status 1 with empty standard output and standard error means that no packages matched and is
recorded as `ok` with an empty list. Plain `pacman -Q` failures, and filtered failures with output or
an error message, remain provider failures.

## Flatpak

Uses `flatpak list --app` and lists system and user applications separately, including application
ID, ref, and origin. Runtimes and extensions are not listed; Flatpak pulls them in as dependencies.
A row with an empty origin remains in inventory, but recovery skips that application with a warning
because it cannot construct an install command without an origin.

## systemd

Lists enabled unit files from `systemctl list-unit-files --state=enabled` in system and user scope.
This excludes `enabled-runtime` entries and enabled template instances such as
`name@instance.service`. The `timers` field contains enabled timer unit files from the same
`list-unit-files` query filtered by `--type=timer`; it is not output from `systemctl list-timers`.
A user manager that cannot be queried is reported as a provider failure rather than silently omitted.

## Receipts

Reads JSON receipt files only from `/var/lib/cyelm/receipts` and
`/usr/local/share/cyelm/receipts`. It never searches a home directory. A receipt has schema
version, name, version, relative path, and SHA-256 digest.

Malformed output records are skipped and counted through warnings. A missing executable is
`unavailable`; a valid command with no records is `ok` with empty data.

All provider commands receive standard input from `/dev/null` and an environment containing only
`LC_ALL=C`, fixed `PATH=/bin:/usr/bin`, and `HOME` and `XDG_RUNTIME_DIR` when they are set. Tools
installed only through NixOS, Guix, `/usr/local/bin`, or custom paths are not found. Custom
`XDG_DATA_HOME` is not passed, so Flatpak and systemd use default per-user data locations.

