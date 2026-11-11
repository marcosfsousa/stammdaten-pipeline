"""Fixtures shared between test files (D16 amendment of 11.11.2026, #70).

A fixture used by more than one test file lives here and is never imported
from another test file: an imported fixture is a redefinition to Ruff F811,
and the gate on F811 runs with no ignore.
"""

import sqlite3

import pytest

from stammdaten.store import Store

from test_store import Ticker


@pytest.fixture
def store():
    ticker = Ticker()
    return Store(sqlite3.connect(":memory:"), clock=ticker.now, new_batch_id=ticker.batch_id)
