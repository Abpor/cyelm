#!/usr/bin/env bash
# Invoke as: bash scripts/qualify-system.sh [--outdir DIR]
set -euo pipefail

export PYTHONDONTWRITEBYTECODE=1

overall=0
outdir=""

result_line() {
    local step=$1
    local code=$2
    local expected=$3
    if [[ "$code" -eq "$expected" ]]; then
        printf '%s: exit %d PASS\n' "$step" "$code"
    else
        printf '%s: exit %d FAIL\n' "$step" "$code"
        overall=1
    fi
}

finish() {
    if [[ "$overall" -eq 0 ]]; then
        printf 'QUALIFICATION RESULT: PASS\n'
    else
        printf 'QUALIFICATION RESULT: FAIL\n'
    fi
    exit "$overall"
}

if [[ "$#" -eq 0 ]]; then
    if ! outdir=$(mktemp -d "${TMPDIR:-/tmp}/cyelm-qualification.XXXXXX" 2>/dev/null); then
        result_line "outdir create" 1 0
        finish
    fi
elif [[ "$#" -eq 2 && "$1" == "--outdir" && -n "$2" ]]; then
    outdir=$2
    if [[ -L "$outdir" || ( -e "$outdir" && ! -d "$outdir" ) ]]; then
        printf 'OUTDIR: %s\n' "$outdir"
        result_line "outdir check" 1 0
        finish
    fi
    if [[ -d "$outdir" ]]; then
        if [[ -n "$(find "$outdir" -mindepth 1 -maxdepth 1 -print -quit 2>/dev/null)" ]]; then
            printf 'OUTDIR: %s\n' "$outdir"
            result_line "outdir check" 1 0
            finish
        fi
    elif ! mkdir -m 0700 -- "$outdir" 2>/dev/null; then
        printf 'OUTDIR: %s\n' "$outdir"
        result_line "outdir create" 1 0
        finish
    fi
else
    result_line "arguments" 2 0
    finish
fi

if ! chmod 0700 -- "$outdir" 2>/dev/null; then
    printf 'OUTDIR: %s\n' "$outdir"
    result_line "outdir mode" 1 0
    finish
fi
printf 'OUTDIR: %s\n' "$outdir"
result_line "outdir check" 0 0

if command -v cyelm >/dev/null 2>&1; then
    cyelm_command=(cyelm)
elif python3 -m cyelm --version >"$outdir/command-check.stdout" 2>"$outdir/command-check.stderr"; then
    cyelm_command=(python3 -m cyelm)
else
    result_line "cyelm command" 127 0
    finish
fi
result_line "cyelm command" 0 0

run_cyelm() {
    "${cyelm_command[@]}" "$@"
}

run_step() {
    local step=$1
    local stdout_file=$2
    local stderr_file=$3
    local expected=$4
    shift 4
    local code=0
    if run_cyelm "$@" >"$stdout_file" 2>"$stderr_file"; then
        code=0
    else
        code=$?
    fi
    result_line "$step" "$code" "$expected"
    return 0
}

run_step "doctor" "$outdir/doctor.json" "$outdir/doctor.stderr" 0 doctor --json

provider_file="$outdir/providers.tsv"
parse_code=0
if python3 - "$outdir/doctor.json" >"$provider_file" 2>"$outdir/providers.stderr" <<'PY'
import json
import re
import sys

with open(sys.argv[1], encoding="utf-8") as handle:
    report = json.load(handle)
if not isinstance(report, dict):
    raise ValueError("doctor report is not an object")
for name, result in sorted(report.items()):
    if not re.fullmatch(r"[a-z0-9_-]+", name) or not isinstance(result, dict):
        raise ValueError("unsafe provider report")
    status = result.get("status")
    if status not in {"ok", "unavailable", "failed", "unsupported"}:
        raise ValueError("invalid provider status")
    print(f"{name}\t{status}")
PY
then
    parse_code=0
else
    parse_code=$?
fi
result_line "doctor parse" "$parse_code" 0

if [[ "$parse_code" -eq 0 ]]; then
    while IFS=$'\t' read -r provider status; do
        [[ -n "$provider" ]] || continue
        printf 'provider %s status: %s\n' "$provider" "$status"
    done <"$provider_file"
fi

run_step "inventory 1" "$outdir/inventory1.stdout" "$outdir/inventory1.stderr" 0 \
    inventory --output "$outdir/spore.json"
run_step "validate" "$outdir/validate.stdout" "$outdir/validate.stderr" 0 \
    validate "$outdir/spore.json"
run_step "inventory 2" "$outdir/inventory2.stdout" "$outdir/inventory2.stderr" 0 \
    inventory --output "$outdir/spore2.json"

count_file="$outdir/counts.tsv"
count_code=0
if python3 - "$outdir/spore.json" >"$count_file" 2>"$outdir/counts.stderr" <<'PY'
import json
import re
import sys


def item_count(value):
    if isinstance(value, list):
        return len(value)
    if isinstance(value, dict):
        return sum(item_count(item) for item in value.values())
    return 1


with open(sys.argv[1], encoding="utf-8") as handle:
    manifest = json.load(handle)
providers = manifest.get("providers")
if not isinstance(providers, dict):
    raise ValueError("providers is not an object")
for name, result in sorted(providers.items()):
    if not re.fullmatch(r"[a-z0-9_-]+", name) or not isinstance(result, dict):
        raise ValueError("unsafe provider data")
    print(f"{name}\t{item_count(result.get('data', {}))}")
PY
then
    count_code=0
else
    count_code=$?
fi
result_line "item count" "$count_code" 0
if [[ "$count_code" -eq 0 ]]; then
    while IFS=$'\t' read -r provider count; do
        [[ -n "$provider" ]] || continue
        printf 'provider %s item count: %d\n' "$provider" "$count"
    done <"$count_file"
fi

diff_code=0
if run_cyelm diff "$outdir/spore.json" "$outdir/spore2.json" --format json \
    >"$outdir/diff.json" 2>"$outdir/diff.stderr"; then
    diff_code=0
else
    diff_code=$?
fi
result_line "diff" "$diff_code" 0
if [[ "$diff_code" -eq 1 ]]; then
    difference_count=0
    if difference_count=$(python3 - "$outdir/diff.json" 2>"$outdir/diff-count.stderr" <<'PY'
import json
import sys

with open(sys.argv[1], encoding="utf-8") as handle:
    result = json.load(handle)
providers = result.get("providers", {})
if not isinstance(providers, dict):
    raise ValueError("providers is not an object")
print(len(providers))
PY
    ); then
        printf 'diff provider count: %d\n' "$difference_count"
    else
        result_line "diff count" 1 0
    fi
fi

if [[ "$parse_code" -eq 0 ]]; then
    while IFS=$'\t' read -r provider status; do
        [[ -n "$provider" ]] || continue
        run_step "provider $provider inventory" "$outdir/provider-$provider.stdout" \
            "$outdir/provider-$provider.stderr" 0 inventory --provider "$provider" --format text
    done <"$provider_file"
fi

run_step "recovery plan" "$outdir/recovery-plan.stdout" "$outdir/recovery-plan.stderr" 0 \
    recovery plan "$outdir/spore.json" --against "$outdir/spore2.json"

if ! verify_root=$(mktemp -d "$outdir/verify.XXXXXX" 2>"$outdir/verify-setup.stderr"); then
    result_line "verify setup" 1 0
    finish
fi
if ! chmod 0700 -- "$verify_root" 2>>"$outdir/verify-setup.stderr"; then
    result_line "verify setup" 1 0
    finish
fi
printf 'cyelm qualification fixture\n' >"$verify_root/fixture.txt"
checksum_code=0
if (
    cd "$verify_root"
    sha256sum fixture.txt >checksums.txt
) 2>>"$outdir/verify-setup.stderr"; then
    checksum_code=0
else
    checksum_code=$?
fi
result_line "verify setup" "$checksum_code" 0
if [[ "$checksum_code" -ne 0 ]]; then
    finish
fi
run_step "verify match" "$outdir/verify-match.stdout" "$outdir/verify-match.stderr" 0 \
    verify "$verify_root/checksums.txt" --root "$verify_root"
printf 'deliberate mismatch\n' >"$verify_root/fixture.txt"
run_step "verify mismatch" "$outdir/verify-mismatch.stdout" "$outdir/verify-mismatch.stderr" 1 \
    verify "$verify_root/checksums.txt" --root "$verify_root"

finish
