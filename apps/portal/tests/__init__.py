import sys
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
PORTAL_DIR = TESTS_DIR.parent
for entry in (str(PORTAL_DIR), str(TESTS_DIR)):
    if entry not in sys.path:
        sys.path.insert(0, entry)

import paths

paths.RUNTIMES_ROOT.mkdir(parents=True, exist_ok=True)
