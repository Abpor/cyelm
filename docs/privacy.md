# Privacy and data handling

Cyelm is local-first and has no networking code. It never transmits inventory, diagnostics,
checksums, or filenames. When writing an explicit `--output` file, Cyelm also briefly creates a
hidden sibling temporary file with mode `0600` in the output directory; otherwise its output goes
to standard output. A crash or forced termination can leave the temporary sibling behind. Cyelm
does not fsync the output directory and makes no durability guarantee across a system crash. The
external tools it queries (`pacman`, `flatpak`, `systemctl`) are invoked read-only but may create
their own caches or take locks.

Default inventory excludes hostnames and timestamps. Cyelm never collects environment variables,
shell history, arbitrary home contents, user configuration trees, IP addresses, or machine IDs.
The optional hostname field requires `--include-hostname`. Receipt discovery is limited to two
documented system directories.

Collected package names, application IDs, enabled units, OS details, and receipt paths may still
be sensitive in context. User-scope Flatpak applications and systemd units reveal software used by
the current user. Provider error strings can contain absolute paths; error handling redacts the
current `$HOME` prefix to `~`, but other absolute paths can remain. Output files are created with
mode `0600`, but users should review and redact a spore before sharing it. `--force` replaces only
an existing regular file and refuses symlinks, directories, devices, and FIFOs. Without `--force`,
publishing is atomic no-clobber on filesystems that support hard links. Where hard links are not
supported, Cyelm falls back to exclusive creation and direct writing; this still does not overwrite
an existing path, but readers may observe a partial file while it is being written. With `--force`,
replacement uses an atomic rename but inherently overwrites the existing regular file.

