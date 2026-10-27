"""Tags linking validator and normaliser test cases to the kinds of mess
generator B plants (#13, D16). Each tag is written by hand at its case; the
link test checks every kind in `generator_b.MESS` against the tags collected
here. The list of kinds is never imported here, so a wrong entry can't
confirm itself (global rule 1)."""

import pytest

TAGGED: dict[str, list[str]] = {}


def mess(kind: str, *values):
    """A parametrize case tagged with the mess kind it covers."""
    TAGGED.setdefault(kind, []).append(repr(values))
    return pytest.param(*values, id=f"{kind}:{values[0]!r}"[:60])
