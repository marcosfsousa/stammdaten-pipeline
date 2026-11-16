"""The demo walkthrough's commands exist as written (#68).

Every `python …` line in a fenced block of `docs/demo.md` is parsed by the real
command-line parser of the module it names, and nothing runs: `parse_args` is
stopped right after it parses. An unknown module, subcommand or option, or a
missing required option, fails here instead of in front of an audience.

The walkthrough runs on its own store (ruled by the author for #68), so every
command that takes `--db` names the demo store, and every run writes its CSV
under `out/demo/`. A command that left them out would write to the author's
own `out/stammdaten.sqlite` or overwrite a CSV in `out/`. Every command that
takes `--by` names it, or the log records the computer's user name instead of
the presenter's (PR #98 review).
"""

import argparse
import os
import shlex
from pathlib import Path, PurePosixPath

import pytest

import stammdaten.__main__ as cli
import stammdaten.eval.__main__ as eval_cli
import stammdaten.eval.generator_b as generator_b
import stammdaten.propose as propose

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "docs" / "demo.md"
DEMO_DB = "out/demo/stammdaten.sqlite"
MODULES = {
    "stammdaten": cli.main,
    "stammdaten.propose": propose.main,
    "stammdaten.eval": eval_cli.main,
    "stammdaten.eval.generator_b": generator_b.main,
}


def commands(text: str) -> list[tuple[int, str]]:
    """(line number, line) for every line starting with `python ` inside a fenced block."""
    found, fenced = [], False
    for number, line in enumerate(text.splitlines(), start=1):
        if line.lstrip().startswith("```"):
            fenced = not fenced
            continue
        if fenced and line.strip().startswith("python "):
            found.append((number, line.strip()))
    return found


class Parsed(Exception):
    def __init__(self, args):
        self.args_ = args


def parse(line: str) -> tuple[str, argparse.Namespace | None]:
    """Parse one command line with its module's own parser; returns (module or script, args)."""
    words = shlex.split(line)
    if words[1:] == ["-m"]:
        raise AssertionError("no module after -m")
    if words[1] != "-m":
        return words[1], None  # a script: `python scripts/x.py …`
    module, argv = words[2], words[3:]
    if module not in MODULES:
        raise AssertionError(f"no parser known for module {module!r}")
    real = argparse.ArgumentParser.parse_args

    def stop(self, args=None, namespace=None):
        raise Parsed(real(self, args, namespace))

    argparse.ArgumentParser.parse_args = stop
    try:
        MODULES[module](argv)
    except Parsed as p:
        return module, p.args_
    finally:
        argparse.ArgumentParser.parse_args = real
    raise AssertionError("the module's main returned without parsing")  # pragma: no cover


def posix(path) -> PurePosixPath:
    """The path relative to the repo root, as parsers' defaults are absolute under it,
    with `..` resolved, so `out/demo/../x` is not under `out/demo` (PR #98 review)."""
    path = Path(os.path.normpath(path))
    if path.is_absolute() and path.is_relative_to(ROOT):
        path = path.relative_to(ROOT)
    return PurePosixPath(path.as_posix())


def problems(line: str) -> list[str]:
    if line.endswith(("\\", "`", "^")):
        return ["a command continued on the next line can't be checked; write it on one line"]
    if "\\" in line:
        return ["write paths with forward slashes, so the line reads the same in every shell"]
    try:
        module, args = parse(line)
    except SystemExit:
        return ["the parser refused it (unknown command or option, or a required one missing)"]
    except AssertionError as e:
        return [str(e)]
    if args is None:
        return [] if (ROOT / module).is_file() else [f"no script {module}"]
    found = []
    if hasattr(args, "by") and not any(w == "--by" or w.startswith("--by=") for w in shlex.split(line)):
        found.append("--by is left out, so the log would name the computer's user, not the presenter")
    if hasattr(args, "db") and posix(args.db) != PurePosixPath(DEMO_DB):
        found.append(f"--db is {args.db}, not the demo store {DEMO_DB}")
    if getattr(args, "command", None) == "run" and not posix(args.out).is_relative_to("out/demo"):
        found.append(f"run writes {args.out}, outside out/demo/")
    if getattr(args, "command", None) == "report" and args.out is not None \
            and not posix(args.out).is_relative_to("out/demo"):
        found.append(f"report writes {args.out}, outside out/demo/")
    for name in ("pin", "mapping"):
        value = getattr(args, name, None)
        if value is not None and not (ROOT / value).is_file():
            found.append(f"--{name} {value} is not a file in the repo")
    if getattr(args, "input", None) is not None and not posix(args.input).is_relative_to("input"):
        found.append(f"--input {args.input} is not under input/")
    return found


def test_the_walkthrough_has_commands():
    assert len(commands(DEMO.read_text(encoding="utf-8"))) >= 5


def test_every_command_in_the_walkthrough_parses_and_stays_in_the_demo_store():
    report = [f"docs/demo.md:{n}: {line}\n    {p}"
              for n, line in commands(DEMO.read_text(encoding="utf-8")) for p in problems(line)]
    assert not report, "\n".join(report)


# The checker itself, on lines that must pass and lines that must fail.

GOOD = [
    f"python -m stammdaten run --by Marcos --db {DEMO_DB} --out out/demo/wago_v0926_ameise.csv",
    f"python -m stammdaten run --supplier Kaiser --by Marcos --input input/k.xlsx "
    f"--pin src/stammdaten/eval/ground_truth/kaiser_2026-07-01.source.toml --stored-mapping "
    f"--db {DEMO_DB} --out out/demo/kaiser_ameise.csv",
    f"python -m stammdaten.propose --supplier Kaiser --by Marcos --input input/k.xlsx --db {DEMO_DB}",
    f"python -m stammdaten confirm --supplier Kaiser --by Marcos --db {DEMO_DB}",
    f"python -m stammdaten report --supplier B --article 22/2K --db {DEMO_DB}",
    "python -m stammdaten.eval.generator_b",
    "python scripts/fetch_kaiser.py",
]

BAD = {
    "unknown option": f"python -m stammdaten report --supplier B --artikel 22/2K --db {DEMO_DB}",
    "unknown subcommand": f"python -m stammdaten proposals --supplier B --db {DEMO_DB}",
    "required option missing": f"python -m stammdaten confirm --supplier Kaiser --db {DEMO_DB}",
    "unknown module": "python -m stammdaten.demo",
    "default store": "python -m stammdaten confirm --supplier Kaiser --by Marcos",
    "other store": "python -m stammdaten review --supplier B --by Marcos --db out/stammdaten.sqlite",
    "run's default CSV": f"python -m stammdaten run --db {DEMO_DB}",
    "report outside out/demo": f"python -m stammdaten report --supplier B --db {DEMO_DB} --out bericht.md",
    "missing pin": f"python -m stammdaten run --pin src/nope.toml --db {DEMO_DB} --out out/demo/a.csv",
    "input outside input/": f"python -m stammdaten.propose --input out/k.xlsx --db {DEMO_DB}",
    "missing script": "python scripts/fetch_nothing.py",
    "backslash path": f"python -m stammdaten.propose --input input\\k.xlsx --db {DEMO_DB}",
    "continued line": "python -m stammdaten run `",
    "run without --by": f"python -m stammdaten run --db {DEMO_DB} --out out/demo/a.csv",
    "propose without --by": f"python -m stammdaten.propose --supplier Kaiser --input input/k.xlsx --db {DEMO_DB}",
    "run's CSV out of out/demo by ..": f"python -m stammdaten run --by M --db {DEMO_DB} --out out/demo/../a.csv",
    "store out of out/demo by ..": "python -m stammdaten confirm --supplier K --by M --db out/demo/../stammdaten.sqlite",
    "no module after -m": "python -m",
}


@pytest.mark.parametrize("line", GOOD)
def test_the_checker_passes_a_good_line(line):
    assert problems(line) == []


@pytest.mark.parametrize("line", BAD.values(), ids=BAD.keys())
def test_the_checker_refuses_a_bad_line(line):
    assert problems(line)


def test_only_lines_inside_a_fence_count():
    text = ("python -m stammdaten run\n```sh\npython -m stammdaten.eval\n```\n`python -m x` in prose\n"
            "python -m after the fence closed\n")
    assert commands(text) == [(3, "python -m stammdaten.eval")]


def test_parse_leaves_argparse_as_it_was():
    before = argparse.ArgumentParser.parse_args
    parse(f"python -m stammdaten confirm --supplier B --by Marcos --db {DEMO_DB}")
    with pytest.raises(SystemExit):
        parse("python -m stammdaten nope")
    assert argparse.ArgumentParser.parse_args is before

