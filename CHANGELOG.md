# Changelog

All notable changes use this file. The project follows semantic versioning once stable.

## 0.1.0.dev0 - Unreleased

### Changed

- Make output publication atomically no-clobbering where hard links are supported, with an
  exclusive-create fallback for filesystems without hard-link support.
- Treat pacman's empty filtered-query exit as a successful empty result, preserve Flatpak rows with
  empty origins, and skip recovery sections whose target provider is not usable.
- Harden terminal escaping, checksum line parsing, and command execution with closed standard input.
- Pin CI qualification tools, bound every CI job, and include the qualification script in source
  distributions.
- Clarify provider semantics, command environment limits, schema validation, and temporary output
  file behavior.

### Qualification

- Record one successful real-host smoke qualification on 2026-12-06; this is single-host evidence,
  not a distribution support claim.

### Fixed

- Qualification script now ships executable.

### Added

- Add deterministic schema-1 environment inventory.
- Add OS, pacman, Flatpak, systemd, and standalone receipt providers.
- Add validation, diff, confined checksum verification, diagnostics, and plan-only recovery.
- Establish privacy, read-only execution, packaging, documentation, and CI foundations.

