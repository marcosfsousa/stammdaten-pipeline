"""python -m stammdaten.eval: the eval with the LLM step (#18, D32). On the LLM
side: it builds the Groq client and hands the deterministic harness a proposer,
so every Supplier is proposed, confirmed by a scripted human from its mapping
file, and run on the stored mapping. `python -m stammdaten eval` runs the same
eval with no LLM step. Manual, never part of CI (D16)."""

import argparse
import getpass
import sys
from pathlib import Path

from stammdaten.eval import harness
from stammdaten.llm import GroqLLM, load_key
from stammdaten.propose import propose_mapping


def main(argv: list[str] | None = None, *, env_file: Path = harness.ROOT / ".env", llm_factory=GroqLLM) -> int:
    parser = argparse.ArgumentParser(prog="python -m stammdaten.eval",
                                     description="every Supplier proposed, confirmed and run against its ground truth")
    parser.add_argument("--workdir", type=Path, help="default: out/eval/<timestamp>")
    parser.add_argument("--by", default=getpass.getuser(), help="who started the eval")
    args = parser.parse_args(argv)

    key = load_key(env_file)
    if not key:
        print("No key: set GROQ_API_KEY or fill it in .env", file=sys.stderr)
        return 1

    def propose(store, supplier, headers, rows):
        return propose_mapping(store, llm_factory(store, key), supplier, headers, rows)

    try:
        report = harness.evaluate(harness.SUPPLIERS, args.workdir or harness.default_workdir(), args.by,
                                  propose=propose)
    except harness.EvalRefused as e:
        print(f"Eval refused: {e}", file=sys.stderr)
        return 1
    print(harness.summary(report))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
