import os
import re
import subprocess
import tomllib
from importlib import resources
from pathlib import Path

import pytest

import cyelm

IGNORED_PARTS = {
    ".git",
    ".venv",
    ".qual-evidence",
    ".pytest_cache",
    ".ruff_cache",
    "__pycache__",
    "pytest-of-root",
    "build",
    "dist",
}
MAX_TRACKED_FILE_SIZE = 200 * 1024
HOME_PATH = re.compile(r"/(?:home|Users)/([^/\s]+)/")
TEST_REPOSITORY_INPUTS = {
    Path(".github/workflows/ci.yml"),
    Path("MANIFEST.in"),
    Path("pyproject.toml"),
    Path("scripts/qualify-system.sh"),
    Path("src/cyelm/schemas/spore-1.json"),
}
GUARDED_SDIST_INPUTS = {Path(".github/workflows/ci.yml")}
IMPLICIT_SDIST_INPUTS = {Path("MANIFEST.in"), Path("pyproject.toml")}


def _is_ignored(relative_path):
    return any(part in IGNORED_PARTS or part.endswith(".egg-info") for part in relative_path.parts)


def _filesystem_paths(root):
    return [
        path
        for path in root.rglob("*")
        if not _is_ignored(path.relative_to(root)) and (path.is_file() or path.is_symlink())
    ]


def _tracked_looking_paths(root):
    try:
        result = subprocess.run(
            ["git", "ls-files", "-z"],
            cwd=root,
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
    except (OSError, subprocess.CalledProcessError):
        return sorted(_filesystem_paths(root))

    paths = []
    for raw_path in result.stdout.split(b"\0"):
        if not raw_path:
            continue
        relative_path = Path(os.fsdecode(raw_path))
        path = root / relative_path
        if not _is_ignored(relative_path) and (path.is_file() or path.is_symlink()):
            paths.append(path)
    return sorted(paths)


def _private_marker_patterns():
    marker_file_name = os.environ.get("CYELM_PRIVATE_MARKERS_FILE")
    if not marker_file_name or not Path(marker_file_name).is_file():
        pytest.skip("CYELM_PRIVATE_MARKERS_FILE not set")

    patterns = []
    for line_number, line in enumerate(Path(marker_file_name).read_text(encoding="utf-8").splitlines(), start=1):
        marker = line.strip()
        if not marker:
            continue
        try:
            patterns.append(re.compile(marker, re.IGNORECASE))
        except re.error:
            pytest.fail(f"invalid private marker regex on line {line_number}", pytrace=False)
    return patterns


def test_no_private_markers_in_tracked_material():
    root = Path(__file__).parents[1]
    patterns = _private_marker_patterns()
    findings = set()
    for path in _tracked_looking_paths(root):
        if path.is_symlink():
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        if any(pattern.search(text) for pattern in patterns):
            findings.add(str(path.relative_to(root)))
    assert not findings, "\n".join(sorted(findings))


def test_generic_repository_hygiene():
    root = Path(__file__).parents[1]
    findings = set()
    forbidden_names = {".env", "id_rsa"}
    forbidden_suffixes = {".pyc", ".pem", ".key"}

    for path in _tracked_looking_paths(root):
        relative_path = str(path.relative_to(root))
        if path.is_symlink():
            findings.add(relative_path)
            continue
        if path.name in forbidden_names or path.suffix in forbidden_suffixes:
            findings.add(relative_path)
        if path.stat().st_size > MAX_TRACKED_FILE_SIZE:
            findings.add(relative_path)
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        if any(match.group(1) not in {"user", "example"} for match in HOME_PATH.finditer(text)):
            findings.add(relative_path)

    assert not findings, "\n".join(sorted(findings))


def test_version_metadata_and_packaged_schema_have_single_sources():
    root = Path(__file__).parents[1]
    project = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    assert "version" not in project["project"]
    assert "version" in project["project"]["dynamic"]
    assert project["tool"]["setuptools"]["dynamic"]["version"] == {"attr": "cyelm.__version__"}
    assert cyelm.__version__
    schema = resources.files("cyelm").joinpath("schemas/spore-1.json")
    assert schema.is_file()
    assert not (root / "schemas/spore-1.json").exists()


def test_distribution_manifest_includes_qualification_script():
    root = Path(__file__).parents[1]
    lines = (root / "MANIFEST.in").read_text(encoding="utf-8").splitlines()
    assert "include scripts/*.sh" in lines


def test_repository_inputs_used_by_tests_are_shipped_or_guarded():
    root = Path(__file__).parents[1]
    lines = (root / "MANIFEST.in").read_text(encoding="utf-8").splitlines()
    manifest_inputs = set()
    for path in TEST_REPOSITORY_INPUTS:
        for line in lines:
            directive, *arguments = line.split()
            if directive == "include" and any(path.match(pattern) for pattern in arguments):
                manifest_inputs.add(path)
            elif directive == "recursive-include" and len(arguments) >= 2:
                directory, *patterns = arguments
                if path.is_relative_to(directory) and any(
                    path.relative_to(directory).match(pattern) for pattern in patterns
                ):
                    manifest_inputs.add(path)

    covered_inputs = manifest_inputs | IMPLICIT_SDIST_INPUTS | GUARDED_SDIST_INPUTS
    assert covered_inputs >= TEST_REPOSITORY_INPUTS


def test_ci_tool_pins_timeouts_and_dev_ranges():
    root = Path(__file__).parents[1]
    workflow_path = root / ".github/workflows/ci.yml"
    if not workflow_path.is_file():
        pytest.skip(".github/workflows/ci.yml is not included in source distributions")
    workflow = workflow_path.read_text(encoding="utf-8")
    assert workflow.count("timeout-minutes: 15") == 3
    for pin in ("ruff==0.17.6", "pytest==9.2.0", "build==1.6.1", "twine==7.0.0"):
        assert pin in workflow
    assert "scripts/qualify-system.sh" in workflow

    project = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    assert project["project"]["optional-dependencies"]["dev"] == ["pytest>=9,<10", "ruff>=0.17,<0.18"]
