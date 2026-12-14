"""Command line: `python -m stammdaten run`. The defaults run Supplier A, WAGO's
V0926, to an Ameise CSV in out/ (#11). `python -m stammdaten eval` runs every
Supplier against its ground truth into a fresh store in out/eval/ and exits
non-zero below 100 % identifier exact match (#12, D25). `python -m stammdaten
confirm` is the Mapping Confirmation: a named human reviews a Supplier's logged
Mapping Proposals and confirms its Supplier Mapping, with no LLM call (#16, D30).
`python -m stammdaten review` is Value Review: a named human accepts, edits or
rejects each GTIN the latest run repaired; the next run applies the decisions
(#17, D31). `python -m stammdaten report` is the log report: a run, and one
article's Netto-EK in it, traced back through the log, in German (#67, D37)."""

import argparse
import getpass
import sys
from pathlib import Path

from stammdaten import confirm, report, review
from stammdaten.eval import harness
from stammdaten.pipeline import REFUSALS, load_pin, run
from stammdaten.store import Store

ROOT = Path(__file__).resolve().parents[2]
PACKAGE = Path(__file__).resolve().parent
DEFAULT_DB = ROOT / "out/stammdaten.sqlite"


def main(argv: list[str] | None = None, *, ask=input) -> int:
    parser = argparse.ArgumentParser(prog="python -m stammdaten")
    commands = parser.add_subparsers(dest="command", required=True)
    r = commands.add_parser("run", help="one Supplier file to an Ameise CSV under one batch ID")
    r.add_argument("--supplier", default="WAGO")
    r.add_argument("--input", type=Path, default=ROOT / "input/EURO-Preisliste-202620-V0926.xlsx")
    r.add_argument("--pin", type=Path, default=PACKAGE / "eval/ground_truth/wago_v0926.source.toml")
    mapping = r.add_mutually_exclusive_group()
    mapping.add_argument("--mapping", type=Path, default=PACKAGE / "suppliers/wago_v0926.toml",
                         help="a mapping file a human confirmed")
    mapping.add_argument("--stored-mapping", action="store_true",
                         help="the mapping already confirmed in the store, e.g. by `confirm`")
    r.add_argument("--db", type=Path, default=DEFAULT_DB)
    r.add_argument("--out", type=Path, default=ROOT / "out/wago_v0926_ameise.csv")
    r.add_argument("--currency", default="EUR")
    r.add_argument("--by", default=getpass.getuser(), help="who started the run")
    e = commands.add_parser("eval", help="every Supplier against its ground truth; manual, never in CI")
    e.add_argument("--workdir", type=Path, help="default: out/eval/<timestamp>")
    e.add_argument("--by", default=getpass.getuser(), help="who started the eval")
    c = commands.add_parser("confirm", help="review a Supplier's logged Mapping Proposals and confirm its mapping")
    c.add_argument("--supplier", required=True)
    c.add_argument("--by", required=True, help="the human confirming the mapping (rule 7)")
    c.add_argument("--proposals", help="the proposal batch; default: the Supplier's latest finished one")
    c.add_argument("--db", type=Path, default=DEFAULT_DB)
    v = commands.add_parser("review", help="decide each GTIN the Supplier's latest run repaired")
    v.add_argument("--supplier", required=True)
    v.add_argument("--by", required=True, help="the human deciding (D31)")
    v.add_argument("--db", type=Path, default=DEFAULT_DB)
    g = commands.add_parser("report", help="where a run's values came from, for an owner (German)")
    g.add_argument("--supplier", required=True)
    g.add_argument("--batch", help="the run; default: the Supplier's latest finished one")
    g.add_argument("--article", help="a supplier article number: trace its Netto-EK")
    g.add_argument("--db", type=Path, default=DEFAULT_DB)
    g.add_argument("--out", type=Path, help="write the report to this file (UTF-8) instead of printing it")
    args = parser.parse_args(argv)
    if args.command == "eval":
        return _eval(args)
    if args.command == "confirm":
        return _confirm(args, ask)
    if args.command == "review":
        return _review(args, ask)
    if args.command == "report":
        return _report(args)

    args.db.parent.mkdir(parents=True, exist_ok=True)
    store = Store.open(args.db)
    try:
        result = run(store, supplier=args.supplier, input_path=args.input, pin=load_pin(args.pin),
                     mapping_file=None if args.stored_mapping else args.mapping, out_path=args.out,
                     started_by=args.by, currency=args.currency)
    except REFUSALS as e:
        print(f"Run failed ({type(e).__name__}): {e}", file=sys.stderr)
        return 1
    finally:
        store.conn.close()
    print(f"Batch {result.batch_id}: read {result.read}, accepted {result.accepted}, "
          f"rejected {result.rejected}, held {result.held}, written {result.written}, "
          f"rejected at export {result.rejected_at_export}")
    print(f"Ameise CSV: {result.out_path}")
    if result.held:
        print(f"{result.held} row(s) wait for Value Review and are not in the CSV: "
              f"{review_hint(args.supplier, args.db)}, then run again.")
    return 0


def review_hint(supplier: str, db: Path) -> str:
    """The `review` command for a run's held rows. It names the run's store
    unless that is the default, so followed as printed it decides the rows the
    run held. The path is written with forward slashes, which every shell on
    Windows passes through as they stand, and quoted if it holds a space."""
    command = f"python -m stammdaten review --supplier {supplier} --by <name>"
    if db == DEFAULT_DB:
        return command
    path = db.as_posix()
    return f'{command} --db "{path}"' if any(c.isspace() for c in path) else f"{command} --db {path}"


def _confirm(args, ask) -> int:
    """Everything is asked before anything is written: a batch opens only once
    the human has confirmed, so declining or ending the input stores nothing."""
    if not args.db.exists():
        print(f"Confirmation refused: no store at {args.db}, so no finished proposal batch for {args.supplier}",
              file=sys.stderr)
        return 1
    store = Store.open(args.db)
    try:
        confirm.refuse_if_confirmed(store, args.supplier)
        logged = confirm.logged_proposals(store, args.supplier, args.proposals)
        try:
            result = confirm.interact(logged, args.by, ask, print)
        except (EOFError, KeyboardInterrupt):
            result = None
        if result is None:
            print("Not confirmed; nothing stored.", file=sys.stderr)
            return 1
        batch_id = store.open_batch(args.by)
        try:
            mapping = confirm.confirm(store, args.supplier, args.by, logged, *result)
        except BaseException:
            store.close_batch("failed")
            raise
        store.close_batch("finished")
    except ValueError as e:  # ConfirmationRefused, or a mapping refused after all
        print(f"Confirmation refused: {e}", file=sys.stderr)
        return 1
    finally:
        store.conn.close()
    print(f"Batch {batch_id}: {args.supplier} mapping version {mapping.version} confirmed by "
          f"{mapping.confirmed_by} at {mapping.confirmed_at}")
    return 0


def _review(args, ask) -> int:
    """As `confirm`: a batch opens only once the human has said y, so declining
    or ending the input stores nothing."""
    if not args.db.exists():
        print(f"Review refused: no store at {args.db}, so no finished run for {args.supplier}", file=sys.stderr)
        return 1
    store = Store.open(args.db)
    try:
        review.require_named(args.by)
        pending = review.pending_items(store, args.supplier)
        if not pending.items:
            print(f"Nothing to review: run {pending.batch_id} holds no undecided repaired GTIN for {args.supplier}.")
            return 0
        try:
            decisions = review.interact(pending, args.supplier, args.by, ask, print)
        except (EOFError, KeyboardInterrupt):
            decisions = None
        if decisions is None:
            print("Not recorded; nothing stored.", file=sys.stderr)
            return 1
        batch_id = store.open_batch(args.by)
        try:
            review.record(store, decisions)
        except BaseException:
            store.close_batch("failed")
            raise
        store.close_batch("finished")
    except ValueError as e:  # ReviewRefused, or a decision refused after all
        print(f"Review refused: {e}", file=sys.stderr)
        return 1
    finally:
        store.conn.close()
    print(f"Batch {batch_id}: {len(decisions)} decisions recorded by {args.by}. "
          f"The next run of {args.supplier} applies them.")
    return 0


def _report(args) -> int:
    """Read-only: no batch is opened and no row written (D37)."""
    if not args.db.exists():
        print(f"Report refused: no store at {args.db}", file=sys.stderr)
        return 1
    store = Store.open(args.db)
    try:
        batch = args.batch or report.latest_run(store, args.supplier)
        summary = report.run_summary(store, args.supplier, batch)
        chain = None if args.article is None else report.price_chain(store, args.supplier, batch, args.article)
    except KeyError as e:  # an older event that lacks a key the report reads
        print(f"Report refused (KeyError): a logged event lacks {e}", file=sys.stderr)
        return 1
    except ValueError as e:  # ReportRefused, or a log that contradicts itself (PR #96 review)
        print(f"Report refused ({type(e).__name__}): {e}", file=sys.stderr)
        return 1
    finally:
        store.conn.close()
    text = report.render(summary, chain)
    if args.out is None:
        print(text, end="")
    else:
        args.out.write_bytes(text.encode("utf-8"))  # LF as rendered, on any platform
        print(f"Report written: {args.out}")
    return 0


def _eval(args) -> int:
    try:
        report = harness.evaluate(harness.SUPPLIERS, args.workdir or harness.default_workdir(), args.by)
    except harness.EvalRefused as e:
        print(f"Eval refused: {e}", file=sys.stderr)
        return 1
    print(harness.summary(report))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
