"""Manage an explicit private bearer-revocation registry, never token arguments.

Create the private parent directory separately, outside the moderation data
directory. POSIX parent/file modes must exclude group/other access; Windows ACL
privacy remains the operator's responsibility. Set AIRLOCK_REVOCATIONS_FILE to
the same registry before launching the API. No store is opened or modified.
"""

from __future__ import annotations

import argparse
import json
import os
import re
from pathlib import Path

from airlock.credentials import initialize, revoke


class SafeParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        # Invalid argv could itself contain an accidentally pasted credential.
        self.exit(2, "Credential command refused: invalid arguments.\n")


def main(argv: list[str] | None = None) -> int:
    parser = SafeParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("action", choices=("init", "revoke"))
    parser.add_argument("--file", type=Path, required=True)
    parser.add_argument(
        "--token-env", help="Existing AIRLOCK_*_TOKEN environment variable; no token value"
    )
    args = parser.parse_args(argv)
    try:
        if args.action == "init":
            if args.token_env is not None:
                raise ValueError("Unexpected credential selector")
            result = initialize(args.file)
        else:
            if not args.token_env or not re.fullmatch(r"AIRLOCK_[A-Z0-9_]+_TOKEN", args.token_env):
                raise ValueError("Invalid credential selector")
            result = revoke(args.file, os.environ.get(args.token_env, ""))
        print(json.dumps(result, sort_keys=True))
        return 0
    except (OSError, ValueError, UnicodeError, RecursionError):
        # Never echo an OS/parser error, token, digest, registry body or private path.
        print(json.dumps({"status": "REFUSED", "reason": "CREDENTIAL_REGISTRY_OPERATION_FAILED"}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
