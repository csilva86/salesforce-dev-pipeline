"""pytest setup for the whole repository.

On Windows, pytest's default temporary folder keeps a `pytest-current` link that Windows may
refuse to delete, which crashes the run after every test has passed. A fixed base folder outside
the repository avoids that link: pytest empties it at the start of each run.
"""

from __future__ import annotations

import tempfile
from pathlib import Path


def pytest_configure(config):
    if not config.option.basetemp:
        config.option.basetemp = str(Path(tempfile.gettempdir()) / "salesforce-dev-pipeline-pytest")
