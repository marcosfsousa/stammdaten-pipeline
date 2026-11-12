"""Kaiser's fetch script (#60, D24, D33 item 2): two pins, one for the ZIP that
is downloaded and one for the XLSX inside it that the run reads.

No test touches the network. The ZIPs are built in tmp_path from stand-in
bytes, the pins are set to those bytes' hashes, and `download` is replaced by a
local copy. The pin tests at the end hold the real pins against each other."""

import hashlib
import sys
import tomllib
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SOURCE_TOML = ROOT / "src/stammdaten/eval/ground_truth/kaiser_2026-07-01.source.toml"
LITERALS = ROOT / "tests/fixtures/identifier_literals.toml"
sys.path.insert(0, str(ROOT / "scripts"))

import fetch_kaiser  # noqa: E402
from stammdaten.pipeline import Pin, load_pin  # noqa: E402

XLSX = fetch_kaiser.FILE_NAME
PAYLOAD = b"stand-in for Kaiser's workbook"
MAC_JUNK = b"\x00\x05\x16\x07 AppleDouble"


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def make_zip(path: Path, entries: list[tuple[str, bytes]]) -> Path:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in entries:
            z.writestr(name, data)
    return path


@pytest.fixture
def env(tmp_path, monkeypatch):
    """A served ZIP shaped like Kaiser's, its pins, and an empty input/."""
    src = tmp_path / "src"
    src.mkdir()
    served = make_zip(src / fetch_kaiser.ZIP_NAME,
                      [(XLSX, PAYLOAD), (f"__MACOSX/._{XLSX}", MAC_JUNK)])
    input_dir = tmp_path / "input"
    monkeypatch.setattr(fetch_kaiser, "INPUT_DIR", input_dir)
    monkeypatch.setattr(fetch_kaiser, "ZIP_SHA256", sha(served.read_bytes()))
    monkeypatch.setattr(fetch_kaiser, "SHA256", sha(PAYLOAD))
    calls = []

    def fake_download(url, dest):
        calls.append(url)
        dest.write_bytes(env.served.read_bytes())

    monkeypatch.setattr(fetch_kaiser, "download", fake_download)

    class Env:
        pass
    env = Env()
    env.src, env.served, env.input, env.calls = src, served, input_dir, calls
    return env


def input_files(env) -> list[str]:
    return sorted(p.name for p in env.input.iterdir()) if env.input.exists() else []


def repin_zip(env, monkeypatch):
    monkeypatch.setattr(fetch_kaiser, "ZIP_SHA256", sha(env.served.read_bytes()))


# --- download


def test_a_matching_download_places_the_xlsx_and_nothing_else(env):
    assert fetch_kaiser.main([]) == 0
    assert env.calls == [fetch_kaiser.ZIP_URL]
    assert input_files(env) == [XLSX]
    assert (env.input / XLSX).read_bytes() == PAYLOAD


def test_a_zip_that_fails_its_pin_places_nothing(env, monkeypatch):
    monkeypatch.setattr(fetch_kaiser, "ZIP_SHA256", "0" * 64)
    assert fetch_kaiser.main([]) == 1
    assert input_files(env) == []


def test_a_zip_that_fails_its_pin_is_never_opened(env, monkeypatch):
    env.served.write_bytes(b"not a zip at all")
    monkeypatch.setattr(fetch_kaiser, "ZIP_SHA256", "0" * 64)
    assert fetch_kaiser.main([]) == 1  # a BadZipFile would raise instead
    assert input_files(env) == []


def test_an_xlsx_that_fails_its_pin_places_nothing(env, monkeypatch):
    monkeypatch.setattr(fetch_kaiser, "SHA256", "0" * 64)
    assert fetch_kaiser.main([]) == 1
    assert input_files(env) == []


def test_macosx_entries_are_ignored_even_under_the_pinned_name(env, monkeypatch):
    # The AppleDouble entry ends in the pinned name; only the top-level entry counts.
    make_zip(env.served, [(f"__MACOSX/{XLSX}", MAC_JUNK), (XLSX, PAYLOAD),
                          (f"__MACOSX/._{XLSX}", MAC_JUNK)])
    repin_zip(env, monkeypatch)
    assert fetch_kaiser.main([]) == 0
    assert (env.input / XLSX).read_bytes() == PAYLOAD


def test_a_zip_with_only_macosx_entries_is_refused(env, monkeypatch):
    make_zip(env.served, [(f"__MACOSX/{XLSX}", PAYLOAD), (f"__MACOSX/._{XLSX}", MAC_JUNK)])
    repin_zip(env, monkeypatch)
    assert fetch_kaiser.main([]) == 1
    assert input_files(env) == []


@pytest.mark.parametrize("entries", [
    [("Other.xlsx", PAYLOAD)],
    [(f"sub/{XLSX}", PAYLOAD)],
    [(XLSX, PAYLOAD), ("Other.xlsx", PAYLOAD)],
], ids=["other-name", "in-a-folder", "extra-entry"])
def test_anything_but_one_pinned_entry_beside_macosx_is_refused(env, monkeypatch, entries):
    make_zip(env.served, entries)
    repin_zip(env, monkeypatch)
    assert fetch_kaiser.main([]) == 1
    assert input_files(env) == []


def test_the_pinned_entry_twice_is_refused(env, monkeypatch):
    with pytest.warns(UserWarning, match="Duplicate name"):
        make_zip(env.served, [(XLSX, PAYLOAD), (XLSX, PAYLOAD)])
    repin_zip(env, monkeypatch)
    assert fetch_kaiser.main([]) == 1
    assert input_files(env) == []


def test_a_failed_download_leaves_no_part_file(env, monkeypatch):
    def broken(url, dest):
        dest.write_bytes(b"half")
        raise OSError("connection reset")

    monkeypatch.setattr(fetch_kaiser, "download", broken)
    with pytest.raises(OSError):
        fetch_kaiser.main([])
    assert input_files(env) == []


# --- a file already in input/


def test_a_matching_file_already_present_is_kept_without_download(env):
    env.input.mkdir()
    (env.input / XLSX).write_bytes(PAYLOAD)
    assert fetch_kaiser.main([]) == 0
    assert env.calls == []
    assert input_files(env) == [XLSX]


def test_a_mismatching_file_already_present_is_moved_aside(env):
    env.input.mkdir()
    (env.input / XLSX).write_bytes(b"changed")
    assert fetch_kaiser.main([]) == 1
    assert env.calls == []
    aside = XLSX.removesuffix(".xlsx") + ".mismatch.xlsx"
    assert input_files(env) == [aside]
    assert (env.input / aside).read_bytes() == b"changed"


# --- --from


def test_from_a_local_zip_goes_through_both_pins(env):
    assert fetch_kaiser.main(["--from", str(env.served)]) == 0
    assert env.calls == []
    assert input_files(env) == [XLSX]
    assert (env.input / XLSX).read_bytes() == PAYLOAD


def test_from_a_local_zip_that_fails_its_pin_places_nothing(env, monkeypatch):
    monkeypatch.setattr(fetch_kaiser, "ZIP_SHA256", "0" * 64)
    assert fetch_kaiser.main([f"--from={env.served}"]) == 1
    assert input_files(env) == []


def test_from_a_local_xlsx_goes_through_the_xlsx_pin(env):
    local = env.src / XLSX
    local.write_bytes(PAYLOAD)
    assert fetch_kaiser.main(["--from", str(local)]) == 0
    assert env.calls == []
    assert input_files(env) == [XLSX]


def test_from_a_local_xlsx_that_fails_its_pin_places_nothing(env):
    local = env.src / XLSX
    local.write_bytes(b"changed")
    assert fetch_kaiser.main(["--from", str(local)]) == 1
    assert input_files(env) == []


@pytest.mark.parametrize("name", ["Kaiser.xlsx", "Kaiser.zip", XLSX.upper(),
                                  fetch_kaiser.ZIP_NAME.upper()])
def test_from_a_file_with_neither_pinned_name_is_refused(env, name):
    # The pinned ZIP's own bytes, so only the name check can refuse it.
    local = env.src / name
    local.write_bytes(env.served.read_bytes())
    assert fetch_kaiser.main(["--from", str(local)]) == 1
    assert input_files(env) == []


@pytest.mark.parametrize("argv", [["--from"], ["--from="]])
def test_from_without_a_path_is_refused(env, capsys, argv):
    assert fetch_kaiser.main(argv) == 1
    assert "--from needs a path." in capsys.readouterr().err
    assert input_files(env) == []


# --- arguments are checked before anything is done (PR #85 review)


@pytest.mark.parametrize("argv", [["--form", "x.zip"], ["extra"], ["-f"]])
def test_an_unknown_argument_is_refused_before_any_download(env, capsys, argv):
    assert fetch_kaiser.main(argv) == 1
    assert "Unknown argument" in capsys.readouterr().err
    assert env.calls == []
    assert input_files(env) == []


def test_from_twice_is_refused(env, capsys):
    assert fetch_kaiser.main(["--from", str(env.served), f"--from={env.served}"]) == 1
    assert "--from given more than once." in capsys.readouterr().err
    assert input_files(env) == []


def test_from_a_path_that_does_not_exist_is_refused_with_a_message(env, capsys):
    assert fetch_kaiser.main(["--from", str(env.src / fetch_kaiser.ZIP_NAME) + ".gone"]) == 1
    missing = env.src / "gone" / fetch_kaiser.ZIP_NAME
    assert fetch_kaiser.main(["--from", str(missing)]) == 1
    assert f"--from: no file at {missing}." in capsys.readouterr().err
    assert input_files(env) == []


@pytest.mark.parametrize("argv", [["--from"], ["--from", "Kaiser.zip"], ["--form", "x"]])
def test_a_bad_argument_is_refused_even_with_a_matching_file_present(env, argv):
    env.input.mkdir()
    (env.input / XLSX).write_bytes(PAYLOAD)
    assert fetch_kaiser.main(argv) == 1
    assert input_files(env) == [XLSX]


def test_a_matching_file_present_is_kept_and_from_says_it_was_not_used(env, capsys):
    env.input.mkdir()
    (env.input / XLSX).write_bytes(PAYLOAD)
    assert fetch_kaiser.main(["--from", str(env.served)]) == 0
    assert "--from was not used" in capsys.readouterr().out
    assert input_files(env) == [XLSX]


# --- the pins (D24)


def test_the_download_url_is_the_one_in_the_sources_doc():
    sources = (ROOT / "docs/sources.md").read_text(encoding="utf-8")
    assert f"**File:** {fetch_kaiser.ZIP_URL}." in sources
    assert fetch_kaiser.ZIP_URL.rsplit("/", 1)[1] == fetch_kaiser.ZIP_NAME


def test_the_run_and_the_fetch_script_share_one_pin():
    assert load_pin(SOURCE_TOML) == Pin(fetch_kaiser.FILE_NAME, fetch_kaiser.SHA256)


def test_the_pin_equals_the_hash_the_author_typed_for_the_literals():
    literals = tomllib.loads(LITERALS.read_text(encoding="utf-8"))["literal"]
    kaiser = {(lit["file"], lit["sha256"].lower()) for lit in literals if lit["supplier"] == "Kaiser"}
    assert kaiser == {(fetch_kaiser.FILE_NAME, fetch_kaiser.SHA256)}


def test_the_pins_are_lowercase_hex():
    for value in (fetch_kaiser.SHA256, fetch_kaiser.ZIP_SHA256):
        assert len(value) == 64 and value == value.lower()
        int(value, 16)
