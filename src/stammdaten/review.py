"""Value Review in the CLI (#17, D31): a human accepts, edits or rejects each
GTIN a rule repaired in the Supplier's latest finished run. On the
deterministic side: it reads what the run logged and stores decisions the
next run applies; it writes no Article Record and no export."""

from dataclasses import dataclass

from stammdaten.rows import Held
from stammdaten.store import Store
from stammdaten.value_review import Decision, ValueReview, is_padding


class ReviewRefused(ValueError):
    """Nothing to review, or decisions that may not be recorded."""


@dataclass(frozen=True)
class Pending:
    """The rows a run held that still wait for a decision, in the run's order."""

    batch_id: str
    items: tuple[Held, ...]
    # Runs of the Supplier after this one that didn't finish (PR #50 review). A
    # run counts once it logged `normalise`; one refused earlier names no Supplier.
    later_failed: tuple[str, ...] = ()


def pending_items(store: Store, supplier: str) -> Pending:
    """The held rows of the Supplier's latest finished run with no stored
    decision yet. A run is a batch that logged a `normalise` event for the Supplier."""
    events = store.stage_events()
    runs = list(dict.fromkeys(e.batch_id for e in events
                              if e.stage == "normalise" and e.payload["supplier"] == supplier))
    finished = [b for b in runs if store.batch_status(b) == "finished"]
    if not finished:
        raise ReviewRefused(f"no finished run for {supplier}")
    batch = finished[-1]
    later = tuple(b for b in runs[runs.index(batch) + 1:] if store.batch_status(b) != "finished")
    items = []
    for e in events:
        if e.batch_id != batch or e.stage != "value_review_pending" or e.payload["supplier"] != supplier:
            continue
        p = e.payload
        item = Held(p["file"], p["sheet"], p["row"], p["supplier_article_number"], p["header"], p["column"],
                    p["raw"], p["proposed"])
        if store.value_review(supplier, item.supplier_article_number, item.header, item.raw) is None:
            items.append(item)
    return Pending(batch, tuple(items), later)


def record(store: Store, reviews: list[ValueReview]) -> list[ValueReview]:
    """Store every decision, or none: an item already decided, or decided twice
    here, refuses the whole record before the first write."""
    keys = [(r.supplier, r.supplier_article_number, r.column, r.raw) for r in reviews]
    for key in keys:
        if keys.count(key) > 1:
            raise ReviewRefused(f"{key[1]} {key[2]} is decided twice")
        if store.value_review(*key) is not None:
            raise ReviewRefused(f"{key[1]} {key[2]} is already decided")
    with store.atomic():
        return [store.save_value_review(r) for r in reviews]


def require_named(by) -> None:
    if not isinstance(by, str) or not by.strip():
        raise ReviewRefused("a Value Review decision needs a named human")


# --- the prompts: line by line, with `ask` and `say` injected


def interact(pending: Pending, supplier: str, by: str, ask, say) -> list[ValueReview] | None:
    """Ask the human about every pending item, then to record the decisions.
    Returns them, or None if the human doesn't confirm. Writes nothing."""
    require_named(by)
    say(f"{len(pending.items)} repaired GTIN(s) from run {pending.batch_id} wait for Value Review.")
    for batch in pending.later_failed:
        say(f"A later run {batch} of {supplier} did not finish (failed or still open); "
            f"these items are from the latest finished run, {pending.batch_id}.")
    say("A number cell lost the GTIN's leading zeros; the check digit can't confirm the padding, "
        "because leading zeros never change it.")
    say("Answer a to accept the repair, edit <GTIN> for another padding of the same digits, r to reject the row.")
    decisions = []
    for item in pending.items:
        say(f"{item.file} {item.sheet}!{item.column}{item.row}, {item.header}: cell holds the number {item.raw}; "
            f"repaired to {item.proposed}")
        decision, value = _ask_decision(item, ask, say)
        decisions.append(ValueReview(supplier, item.supplier_article_number, item.header, item.raw, item.proposed,
                                     decision, value, by, pending.batch_id))

    say("Decisions to record:")
    for d in decisions:
        say(f"  {d.supplier_article_number}: {d.decision.value}" + (f" {d.value}" if d.value else ""))
    if ask(f"Record {len(decisions)} decisions as {by}? [y/N]: ").strip().lower() != "y":
        return None
    return decisions


def _ask_decision(item: Held, ask, say) -> tuple[Decision, str | None]:
    while True:
        answer = ask(f"{item.supplier_article_number}: ").strip()
        word, _, rest = answer.partition(" ")
        rest = rest.strip()
        if answer == "a":
            return Decision.ACCEPTED, item.proposed
        if answer == "r":
            return Decision.REJECTED, None
        if word == "edit" and rest == item.proposed:
            say("That is the repair itself: answer a to accept it.")
        elif word == "edit" and is_padding(rest, item.raw):
            return Decision.EDITED, rest
        elif word == "edit" and rest:
            say(f"{rest!r} is not a valid GTIN made of {item.raw}'s digits with zeros in front.")
        else:
            say("Answer a, edit <GTIN> or r.")
