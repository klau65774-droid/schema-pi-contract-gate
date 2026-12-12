"""Keep audit fixtures independent of shared pytest session directories."""

from collections.abc import Iterator
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest


@pytest.fixture
def audit_dir() -> Iterator[Path]:
    with TemporaryDirectory() as scratch:
        yield Path(scratch)
