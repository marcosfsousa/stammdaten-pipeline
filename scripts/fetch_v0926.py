"""Fetch WAGO's price list V0926 into input/ and check it against the pin (D16, Drift).

Usage:
    python scripts/fetch_v0926.py              # download from WAGO's page
    python scripts/fetch_v0926.py --from PATH  # use a local copy instead

The download link carries a `context` token that changes between list
versions, so the link is looked up on the source page by file name each time.
Exits 1 if V0926 is not on the page or the file does not match the pin.
"""

import hashlib
import re
import shutil
import sys
import urllib.request
from pathlib import Path

PAGE_URL = "https://www.wago.com/de/elektronische-preislisten"
FILE_NAME = "EURO-Preisliste-202620-V0926.xlsx"
# Hashed with Get-FileHash from a copy downloaded by browser on 21.10.2026,
# kept outside the clone (README, setup step 3).
SHA256 = "14804f6afea07136f7160ea2e90aa2ccb078674cce12f707800b93bfb3822caf"

INPUT_DIR = Path(__file__).resolve().parent.parent / "input"
USER_AGENT = "Mozilla/5.0 (stammdaten-pipeline fetch script)"
RECHECK = ("Stop: A's ground truth is typed from the V0926 file with the pinned hash. "
           "Re-check it against the new file before using it (D16 Drift, D18 hand-check).")


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _get(url: str):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    return urllib.request.urlopen(req, timeout=60)


def find_link() -> str | None:
    with _get(PAGE_URL) as resp:
        html = resp.read().decode("utf-8", errors="replace")
    m = re.search(r'/medias/' + re.escape(FILE_NAME) + r'\?context=[A-Za-z0-9+/=_-]+', html)
    return "https://www.wago.com" + m.group(0) if m else None


def download(url: str, dest: Path) -> str | None:
    """Download to dest; return the file name the server sent, if any."""
    with _get(url) as resp, dest.open("wb") as f:
        shutil.copyfileobj(resp, f)
        return resp.headers.get_filename()


def fail(*lines: str) -> int:
    for line in lines:
        print(line, file=sys.stderr)
    return 1


def main(argv: list[str]) -> int:
    target = INPUT_DIR / FILE_NAME
    if target.exists():
        got = sha256_of(target)
        if got == SHA256:
            print(f"{target} already present; SHA-256 matched ({got}).")
            return 0
        # Move it aside so the pinned name in input/ only ever holds a verified file.
        aside = target.with_suffix(".mismatch.xlsx")
        target.replace(aside)
        return fail(f"{target} did not match the pin; moved aside to {aside.name}.",
                    f"  expected {SHA256}", f"  got      {got}", RECHECK)

    INPUT_DIR.mkdir(exist_ok=True)
    part = target.with_suffix(".part.xlsx")

    from_arg = None
    for i, arg in enumerate(argv):
        if arg == "--from":
            from_arg = argv[i + 1] if i + 1 < len(argv) else ""
        elif arg.startswith("--from="):
            from_arg = arg.removeprefix("--from=")

    if from_arg is not None:
        if not from_arg:
            return fail("--from needs a path.")
        source = Path(from_arg)
        if source.name != FILE_NAME:
            return fail(f"File name {source.name!r} is not the pinned {FILE_NAME!r}.", RECHECK)
        shutil.copyfile(source, part)
    else:
        url = find_link()
        if url is None:
            return fail(f"{FILE_NAME} is no longer linked on {PAGE_URL}; "
                        "WAGO has probably published a new list version.", RECHECK)
        try:
            served = download(url, part)
        except BaseException:
            part.unlink(missing_ok=True)
            raise
        if served != FILE_NAME:
            part.unlink()
            return fail(f"Server sent file name {served!r}, not the pinned {FILE_NAME!r}.", RECHECK)

    got = sha256_of(part)
    if got != SHA256:
        part.unlink()
        return fail(f"SHA-256 mismatch for {FILE_NAME}; nothing was placed in input/.",
                    f"  expected {SHA256}", f"  got      {got}", RECHECK)
    part.replace(target)
    print(f"Placed {target}; SHA-256 matched ({got}).")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
