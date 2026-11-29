"""Explicit real-model Windows CLI smoke; requires the optional pinned runtime/cache.

Generated harmless patterns only. Verifies execution and workflow, never accuracy.
"""

import json

from tests.browser_demo_cli_smoke import check

if __name__ == "__main__":
    print(json.dumps(check(detector="local"), indent=2))
