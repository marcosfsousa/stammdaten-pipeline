"""Command line: `python -m stammdaten run`. The defaults run Supplier A, WAGO's
V0926, to an Ameise CSV in out/ (#11)."""

import argparse
import getpass
import sys
from pathlib import Path

from stammdaten.mapping import UnconfirmedMapping
from stammdaten.pipeline import ExportInvalid, PinMismatch, load_pin, run
from stammdaten.store import Store

ROOT = Path(__file__).resolve().parents[2]
PACKAGE = Path(__file__).resolve().parent

# What a run refuses: a missing or unreadable file, a file that fails the pin
# or the reader (ValueError, TypeError for a refused cell type, D21), a mapping
# file that isn't confirmed (ValueError) or a stored one that isn't
# (UnconfirmedMapping), and a refused export. The batch is already closed as
# `failed`; anything else is a bug and keeps its traceback.
REFUSALS = (OSError, ValueError, TypeError, UnconfirmedMapping, PinMismatch, ExportInvalid)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m stammdaten")
    commands = parser.add_subparsers(dest="command", required=True)
    r = commands.add_parser("run", help="one Supplier file to an Ameise CSV under one batch ID")
    r.add_argument("--supplier", default="WAGO")
    r.add_argument("--input", type=Path, default=ROOT / "input/EURO-Preisliste-202620-V0926.xlsx")
    r.add_argument("--pin", type=Path, default=PACKAGE / "eval/ground_truth/wago_v0926.source.toml")
    r.add_argument("--mapping", type=Path, default=PACKAGE / "suppliers/wago_v0926.toml")
    r.add_argument("--db", type=Path, default=ROOT / "out/stammdaten.sqlite")
    r.add_argument("--out", type=Path, default=ROOT / "out/wago_v0926_ameise.csv")
    r.add_argument("--currency", default="EUR")
    r.add_argument("--by", default=getpass.getuser(), help="who started the run")
    args = parser.parse_args(argv)

    args.db.parent.mkdir(parents=True, exist_ok=True)
    store = Store.open(args.db)
    try:
        result = run(store, supplier=args.supplier, input_path=args.input, pin=load_pin(args.pin),
                     mapping_file=args.mapping, out_path=args.out, started_by=args.by, currency=args.currency)
    except REFUSALS as e:
        print(f"Run failed ({type(e).__name__}): {e}", file=sys.stderr)
        return 1
    finally:
        store.conn.close()
    print(f"Batch {result.batch_id}: read {result.read}, accepted {result.accepted}, "
          f"rejected {result.rejected}, written {result.written}, "
          f"rejected at export {result.rejected_at_export}")
    print(f"Ameise CSV: {result.out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
