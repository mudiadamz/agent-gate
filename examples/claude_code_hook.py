"""Use the gate as a Claude Code PreToolUse hook.

Usage:  python claude_code_hook.py POLICY.json   (the hook input comes on stdin)

ask and deny are answered as JSON on stdout. For allow it prints nothing, so
Claude Code's own permission rules still apply; answering "allow" would skip them.
Any error exits with 2, the only exit code that always blocks the call.
Setup and limits: docs/guide.md, "Pakai sebagai hook Claude Code".
"""

import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main():
    # Imported here, so that a failed import blocks the call too.
    sys.path.insert(0, ROOT)
    from agent_gate import ALLOW, Gate

    call = json.loads(sys.stdin.buffer.read())
    decision = Gate(sys.argv[1]).check(call["tool_name"], call["tool_input"])
    if decision.outcome == ALLOW:
        return
    # json.dumps escapes everything outside ASCII, so the console encoding does not matter.
    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": decision.outcome,  # "ask" or "deny"
            "permissionDecisionReason": f"agent-gate: {decision.reason}",
        }
    }), flush=True)


if __name__ == "__main__":
    try:
        main()
    except BaseException as e:  # an uncaught exception would exit with 1, which lets the call through
        try:
            message = f"agent-gate: hook gagal, tool call diblokir: {type(e).__name__}: {e}"
            print(message.encode("ascii", "backslashreplace").decode("ascii"), file=sys.stderr, flush=True)
        finally:
            os._exit(2)
