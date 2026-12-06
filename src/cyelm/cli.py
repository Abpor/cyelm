from __future__ import annotations

import argparse
import sys

from cyelm import SCHEMA_VERSION, __version__
from cyelm.diffing import diff_manifests, diff_text
from cyelm.manifest import (
    ManifestError,
    collect_inventory,
    inventory_text,
    json_bytes,
    load_manifest,
)
from cyelm.output import OutputError, write_private
from cyelm.providers import PROVIDERS
from cyelm.recovery import RecoveryError, recovery_plan
from cyelm.text import escape_controls, safe_error
from cyelm.verification import VerifyError, load_entries, verification_text, verify_entries


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="cyelm",
        description="Infrastructure that remembers.",
        epilog="Exit codes: 0 success, 1 findings/differences, 2 usage/input error, "
        "3 provider failure, 70 internal error, 130 interrupted.",
    )
    parser.add_argument("--version", action="version", version=f"cyelm {__version__}")
    parser.add_argument("--json", action="store_true", help="machine-readable output where supported")
    sub = parser.add_subparsers(dest="command", required=True)

    inventory = sub.add_parser("inventory", help="collect a read-only environment manifest")
    inventory.add_argument("--provider", action="append", choices=sorted(PROVIDERS))
    inventory.add_argument("--output")
    inventory.add_argument("--format", choices=("json", "text"), default="json")
    inventory.add_argument("--force", action="store_true")
    inventory.add_argument("--timestamp", action="store_true")
    inventory.add_argument("--include-hostname", action="store_true")

    validate = sub.add_parser("validate", help="validate a spore manifest")
    validate.add_argument("manifest")
    validate.add_argument("--json", action="store_true", default=argparse.SUPPRESS)

    difference = sub.add_parser("diff", help="compare two manifests")
    difference.add_argument("a")
    difference.add_argument("b")
    difference.add_argument("--format", choices=("json", "text"), default="text")

    verify = sub.add_parser("verify", help="verify files below a root")
    verify.add_argument("input")
    verify.add_argument("--root", required=True)
    verify.add_argument("--format", choices=("json", "text"), default="text")

    doctor = sub.add_parser("doctor", help="report provider usability")
    doctor.add_argument("--json", action="store_true", default=argparse.SUPPRESS)
    schema = sub.add_parser("schema-version", help="print the current manifest schema version")
    schema.add_argument("--json", action="store_true", default=argparse.SUPPRESS)

    recovery = sub.add_parser("recovery", help="produce non-executing recovery guidance")
    recovery_sub = recovery.add_subparsers(dest="recovery_command", required=True)
    plan = recovery_sub.add_parser("plan")
    plan.add_argument("manifest")
    source = plan.add_mutually_exclusive_group(required=True)
    source.add_argument("--against")
    source.add_argument("--live", action="store_true")
    return parser


def _print_json(value) -> None:
    sys.stdout.buffer.write(json_bytes(value))


def _inventory(args) -> int:
    manifest = collect_inventory(args.provider, include_hostname=args.include_hostname, timestamp=args.timestamp)
    content = json_bytes(manifest) if args.format == "json" or args.json else inventory_text(manifest).encode()
    if args.output:
        write_private(args.output, content, force=args.force)
    else:
        sys.stdout.buffer.write(content)
    return 3 if any(item["status"] == "failed" for item in manifest["providers"].values()) else 0


def _doctor(machine: bool) -> int:
    manifest = collect_inventory()
    report = {
        name: {key: value for key, value in result.items() if key in ("status", "error", "warnings")}
        for name, result in manifest["providers"].items()
    }
    if machine:
        _print_json(report)
    else:
        for name, result in report.items():
            detail = f" - {escape_controls(result['error'])}" if result.get("error") else ""
            print(f"{escape_controls(name)}: {result['status']}{detail}")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.command == "inventory":
            return _inventory(args)
        if args.command == "validate":
            load_manifest(args.manifest)
            _print_json({"schema_version": SCHEMA_VERSION, "valid": True}) if args.json else print("valid")
            return 0
        if args.command == "diff":
            result = diff_manifests(load_manifest(args.a), load_manifest(args.b))
            _print_json(result) if args.format == "json" or args.json else print(diff_text(result), end="")
            return 1 if result["different"] else 0
        if args.command == "verify":
            result = verify_entries(load_entries(args.input), args.root)
            _print_json(result) if args.format == "json" or args.json else print(verification_text(result), end="")
            return 1 if result["findings"] else 0
        if args.command == "doctor":
            return _doctor(args.json)
        if args.command == "schema-version":
            _print_json({"schema_version": SCHEMA_VERSION}) if args.json else print(SCHEMA_VERSION)
            return 0
        if args.command == "recovery":
            expected = load_manifest(args.manifest)
            current = collect_inventory(expected["providers"]) if args.live else load_manifest(args.against)
            print(recovery_plan(expected, current), end="")
            return 0
    except (ManifestError, VerifyError, RecoveryError, OutputError) as exc:
        print(f"cyelm: error: {safe_error(exc)}", file=sys.stderr)
        return 2
    except BrokenPipeError:
        return 2
    except KeyboardInterrupt:
        return 130
    except Exception as exc:
        print(f"cyelm: internal error: {type(exc).__name__}", file=sys.stderr)
        return 70
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
