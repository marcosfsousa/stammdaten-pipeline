"""Generator B (#13, D27). The generator is written directly (D16); these check
the acceptance criteria: reproducible from the seed, every kind planted, every
kind linked to a validator test case, nothing of its output committed."""

import hashlib
import subprocess
import tomllib
from pathlib import Path

from stammdaten.eval import generator_b
from stammdaten.eval.generator_b import MESS, generate

import mess_tags
import test_normalise  # noqa: F401  imported for their mess tags
import test_rows  # noqa: F401
import test_validate  # noqa: F401

ROOT = Path(__file__).parents[1]
PIN = tomllib.loads((ROOT / "src/stammdaten/eval/ground_truth/supplier_b.source.toml").read_text(encoding="utf-8"))


def test_the_same_seed_gives_the_same_bytes_and_lists():
    assert generate(7) == generate(7)
    assert generate(7)["workbook"] != generate(8)["workbook"]


def test_the_pinned_seed_gives_the_pinned_file():
    # D24, D27: stored uncompressed, so the hash is the same on any machine.
    assert PIN["file"] == generator_b.file_name(PIN["seed"])
    assert hashlib.sha256(generate(PIN["seed"])["workbook"]).hexdigest() == PIN["sha256"]


def test_every_kind_of_mess_is_planted():
    kinds = generate(PIN["seed"])["mess"]["kinds"]
    assert set(kinds) == set(MESS)
    assert not [k for k, v in kinds.items() if not v["rows"]]


def test_every_row_is_either_in_the_ground_truth_or_an_expected_rejection():
    out = generate(PIN["seed"])
    rows = out["mess"]["rows"]
    rejected = {r["supplier_article_number"] for r in out["rejections"]}
    accepted = {r["supplier_article_number"] for r in out["ground_truth"]}
    assert len(out["rejections"]) + len(out["ground_truth"]) == rows
    assert not rejected & accepted


def test_every_kind_of_mess_has_a_validator_test_case():
    # D16: B's own list against tags written by hand at the test cases.
    assert sorted(set(MESS) - set(mess_tags.TAGGED)) == []


def test_the_output_is_never_committed(tmp_path):
    # D16, #13: the workbook and both ground-truth files land in a gitignored directory.
    names = [generator_b.file_name(PIN["seed"]), "ground_truth.csv", "expected_rejections.csv", "mess.json"]
    paths = [(generator_b.OUT_DIR / n).relative_to(ROOT).as_posix() for n in names]
    ignored = subprocess.run(["git", "check-ignore", *paths], cwd=ROOT, capture_output=True, text=True)
    assert sorted(ignored.stdout.splitlines()) == sorted(paths)
