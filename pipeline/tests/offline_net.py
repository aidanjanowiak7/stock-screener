"""Loaded by `build.py --offline` in tests: serves the fixture world instead of the network.

FIXTURE_DIR and FIXTURE_TODAY (YYYY-MM-DD) come from the environment; FIXTURE_FINAL is the
date of the last run in the test, which fixes the made-up prices and reports.
"""

import os
import sys
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fixtures import World  # noqa: E402

_world = World(os.environ["FIXTURE_DIR"], date.fromisoformat(os.environ["FIXTURE_FINAL"]))
OFFLINE_NET = _world.net(date.fromisoformat(os.environ["FIXTURE_TODAY"]))
