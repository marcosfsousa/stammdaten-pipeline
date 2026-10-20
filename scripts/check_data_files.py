"""Block data files from being committed outside the allowed directories (D16).

Usage:
    python scripts/check_data_files.py           # every tracked file (CI)
    python scripts/check_data_files.py --staged  # files in the index (pre-commit hook)

Exits 1 and lists the offending paths if any are blocked.
"""

import subprocess
import sys
from pathlib import PurePosixPath

BLOCKED_EXTENSIONS = {
    ".xlsx", ".xls", ".xlsm", ".xlsb", ".ods", ".csv", ".tsv",
    ".zip", ".gz", ".tar", ".7z", ".xml", ".db", ".sqlite",
}
ALLOWED_DIRS = ("tests/fixtures/", "src/stammdaten/eval/ground_truth/")


def is_blocked(path: str) -> bool:
    posix = path.replace("\\", "/")
    if PurePosixPath(posix).suffix.lower() not in BLOCKED_EXTENSIONS:
        return False
    return not posix.startswith(ALLOWED_DIRS)


def _git_paths(staged: bool) -> list[str]:
    if staged:
        cmd = ["git", "diff", "--cached", "--name-only", "--diff-filter=ACMR", "-z"]
    else:
        cmd = ["git", "ls-files", "-z"]
    out = subprocess.run(cmd, capture_output=True, check=True).stdout
    return [p for p in out.decode("utf-8").split("\0") if p]


def main(argv: list[str]) -> int:
    staged = "--staged" in argv
    blocked = [p for p in _git_paths(staged) if is_blocked(p)]
    if not blocked:
        return 0
    print("Data files are not committed outside tests/fixtures/ and "
          "src/stammdaten/eval/ground_truth/ (D16):", file=sys.stderr)
    for p in blocked:
        print(f"  {p}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
