import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from check_data_files import is_blocked  # noqa: E402

BLOCKED = [
    ".xlsx", ".xls", ".xlsm", ".xlsb", ".ods", ".csv", ".tsv",
    ".zip", ".gz", ".tar", ".7z", ".xml", ".db", ".sqlite",
]


@pytest.mark.parametrize("ext", BLOCKED)
def test_blocked_extension_outside_allowed_dirs(ext):
    assert is_blocked(f"input/prices{ext}")


@pytest.mark.parametrize("path", [
    "PRICES.XLSX",
    "input/prices.csv.gz",
    "docs/Export.Csv",
    "tests\\data.csv",
    "tests/fixtures_old/x.csv",
    "eval/ground_truth/a.csv",
    "src/stammdaten/eval/ground_truth.csv",
])
def test_blocked_edge_cases(path):
    assert is_blocked(path)


@pytest.mark.parametrize("path", [
    "config.json",
    "pyproject.toml",
    "src/stammdaten/reader.py",
    "tests/fixtures/wago.xlsx",
    "tests\\fixtures\\wago.xlsx",
    "src/stammdaten/eval/ground_truth/supplier_a.csv",
    "Makefile",
])
def test_allowed(path):
    assert not is_blocked(path)


def _git(repo, *args):
    return subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
        cwd=repo, capture_output=True, text=True,
    )


@pytest.fixture
def repo(tmp_path):
    _git(tmp_path, "init", "-q")
    shutil.copytree(ROOT / "scripts", tmp_path / "scripts")
    shutil.copytree(ROOT / ".githooks", tmp_path / ".githooks")
    hook = tmp_path / ".githooks" / "pre-commit"
    hook.chmod(hook.stat().st_mode | stat.S_IEXEC)
    _git(tmp_path, "config", "core.hooksPath", ".githooks")
    return tmp_path


def test_hook_rejects_blocked_file(repo):
    (repo / "a.csv").write_text("x\n")
    _git(repo, "add", "a.csv")
    result = _git(repo, "commit", "-m", "add csv")
    assert result.returncode != 0
    assert "a.csv" in result.stderr


def test_hook_allows_fixture_and_json(repo):
    (repo / "tests" / "fixtures").mkdir(parents=True)
    (repo / "tests" / "fixtures" / "a.csv").write_text("x\n")
    (repo / "a.json").write_text("{}\n")
    _git(repo, "add", ".")
    result = _git(repo, "commit", "-m", "add allowed files")
    assert result.returncode == 0, result.stderr
