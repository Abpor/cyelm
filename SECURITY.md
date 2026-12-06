# Security policy

Cyelm 0.1 is pre-release software. Security fixes target the latest source version.

Please report suspected vulnerabilities with GitHub private vulnerability reporting for this
repository. Do not open a public issue for an unpatched vulnerability, and do not include real
secrets or machine inventories in a report.

Cyelm is intentionally read-only, does not elevate privileges, does not use a shell for external
commands, and does not access the network. A recovery plan is untrusted text for human review;
it is never executed. These properties are security boundaries and changes to them require
explicit design review.

Verification opens each path component relative to a directory descriptor without following
symlinks and hashes only regular files from the opened descriptor. It reports hashes rather than
providing tamper-proof storage: a process that can write below `--root` can replace regular files
between separate verification runs.

Writing `--output` briefly creates a hidden sibling temporary file with mode `0600` in the output
directory in addition to the final file. A crash or forced termination can leave the temporary file
behind. Cyelm does not fsync the containing directory and does not claim that output publication is
durable across a system crash.

