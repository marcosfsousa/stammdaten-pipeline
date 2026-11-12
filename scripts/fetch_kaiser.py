"""Fetch Kaiser's price list into input/ and check it against two pins (#60, D24).

Usage:
    python scripts/fetch_kaiser.py              # download the ZIP from Kaiser
    python scripts/fetch_kaiser.py --from PATH  # use a local copy of the ZIP or the XLSX

The ZIP's SHA-256 pins the download; it is opened only after it matches. The
XLSX inside it is pinned by its own SHA-256, which is the pin the run reads
(src/stammdaten/eval/ground_truth/kaiser_2026-07-01.source.toml). The
`__MACOSX` entries in the ZIP are ignored. Only the XLSX is placed in input/;
the ZIP is not kept. Exits 1 on any mismatch, and then places nothing.
"""

import hashlib
import shutil
import sys
import urllib.request
import zipfile
from pathlib import Path

ZIP_URL = "https://assets.kaiser-elektro.de/misc/PD_Excel_DE-Kaiser-Preisdaten_20260701.zip"
ZIP_NAME = "PD_Excel_DE-Kaiser-Preisdaten_20260701.zip"
# Hashed with sha256sum and certutil from a download on 12.11.2026
# (Last-Modified: Mon, 03 Aug 2026 12:02:56 GMT).
ZIP_SHA256 = "be22354f3d4e882c7f36255c47e5eb10d08ed3d41e3a658a1deda2da2f5e0834"
FILE_NAME = "Excel_DE-Kaiser-Preisdaten_2026-07-01.xlsx"
# The reference copy D35 was set on (README, setup step 3); the same hash the
# author typed into tests/fixtures/identifier_literals.toml.
SHA256 = "719cad9ae3e9b8407c3721ae35215bda99ce774bfb728ac6a647fe422794cf59"

INPUT_DIR = Path(__file__).resolve().parent.parent / "input"
USER_AGENT = "Mozilla/5.0 (stammdaten-pipeline fetch script)"
MACOSX = "__MACOSX/"
RECHECK = ("Stop: D35's rules and Kaiser's ground truth were set on the file with the "
           "pinned hash. Re-check them against the new file before using it (D16 Drift).")


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def download(url: str, dest: Path) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=60) as resp, dest.open("wb") as f:
        shutil.copyfileobj(resp, f)


def fail(*lines: str) -> int:
    for line in lines:
        print(line, file=sys.stderr)
    return 1


def mismatch(what: str, expected: str, got: str) -> int:
    return fail(f"SHA-256 mismatch for {what}; nothing was placed in input/.",
                f"  expected {expected}", f"  got      {got}", RECHECK)


def unpack(zip_path: Path, dest: Path) -> int:
    """Write the one pinned XLSX entry's bytes to dest. Call only on a pinned ZIP."""
    with zipfile.ZipFile(zip_path) as z:
        entries = [i for i in z.infolist() if not i.filename.startswith(MACOSX)]
        names = [i.filename for i in entries]
        if names != [FILE_NAME]:
            return fail(f"Expected only {FILE_NAME!r} beside the __MACOSX entries; "
                        f"the ZIP holds {names!r}.", RECHECK)
        with z.open(entries[0]) as src, dest.open("wb") as f:
            shutil.copyfileobj(src, f)
    return 0


def parse_args(argv: list[str]) -> tuple[Path | None, str | None]:
    """Return (the --from path or None, an error message or None).

    Checked before anything is done, so a bad argument never falls through to a
    download or is passed over because a matching file is already in input/."""
    from_arg = None
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg == "--from" or arg.startswith("--from="):
            if from_arg is not None:
                return None, "--from given more than once."
            if arg == "--from":
                from_arg = argv[i + 1] if i + 1 < len(argv) else ""
                i += 1
            else:
                from_arg = arg.removeprefix("--from=")
        else:
            return None, f"Unknown argument {arg!r}; the only option is --from PATH."
        i += 1
    if from_arg is None:
        return None, None
    if not from_arg:
        return None, "--from needs a path."
    source = Path(from_arg)
    if source.name not in (ZIP_NAME, FILE_NAME):
        return None, (f"File name {source.name!r} is neither the pinned {ZIP_NAME!r} "
                      f"nor the pinned {FILE_NAME!r}.\n{RECHECK}")
    if not source.is_file():
        return None, f"--from: no file at {source}."
    return source, None


def main(argv: list[str]) -> int:
    source, error = parse_args(argv)
    if error:
        return fail(error)

    target = INPUT_DIR / FILE_NAME
    if target.exists():
        got = sha256_of(target)
        if got == SHA256:
            print(f"{target} already present; SHA-256 matched ({got}).")
            if source is not None:
                print(f"--from was not used: {source} was not read.")
            return 0
        # Move it aside so the pinned name in input/ only ever holds a verified file.
        aside = target.with_suffix(".mismatch.xlsx")
        target.replace(aside)
        return fail(f"{target} did not match the pin; moved aside to {aside.name}.",
                    f"  expected {SHA256}", f"  got      {got}", RECHECK)

    INPUT_DIR.mkdir(exist_ok=True)
    part_zip = INPUT_DIR / (ZIP_NAME + ".part")
    part = target.with_suffix(".part.xlsx")
    try:
        if source is not None and source.name == FILE_NAME:
            shutil.copyfile(source, part)
        else:
            if source is not None:
                shutil.copyfile(source, part_zip)
            else:
                download(ZIP_URL, part_zip)
            got = sha256_of(part_zip)
            if got != ZIP_SHA256:
                return mismatch(ZIP_NAME, ZIP_SHA256, got)
            if unpack(part_zip, part):
                return 1

        got = sha256_of(part)
        if got != SHA256:
            return mismatch(FILE_NAME, SHA256, got)
        part.replace(target)
    finally:
        part_zip.unlink(missing_ok=True)
        part.unlink(missing_ok=True)

    print(f"Placed {target}; SHA-256 matched ({got}).")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
