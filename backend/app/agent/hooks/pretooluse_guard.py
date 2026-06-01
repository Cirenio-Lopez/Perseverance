#!/usr/bin/env python3
"""Claude Code PreToolUse hook (matcher: Bash).

Belt-and-suspenders guard: blocks `git push` to protected branches even if a
permission rule were ever loosened. Reads the tool call as JSON on stdin and
exits 2 (with a reason on stderr) to deny; exits 0 to allow.
"""

from __future__ import annotations

import json
import re
import sys

PROTECTED = ("main", "master", "develop", "release")


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except Exception:  # noqa: BLE001 - malformed input: don't block
        return 0

    command = ((payload.get("tool_input") or {}).get("command")) or ""
    if not isinstance(command, str) or "git" not in command or "push" not in command:
        return 0

    # Any push that targets (or could fast-forward) a protected branch is denied.
    for part in re.split(r"[\s/]+", command):
        if part in PROTECTED:
            print(
                f"Blocked by Perseverance: pushing to a protected branch "
                f"('{part}') is not allowed. The system handles delivery via "
                f"feature branches; commit and write .perseverance/delivery.json instead.",
                file=sys.stderr,
            )
            return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
