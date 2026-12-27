"""examples/claude_code_hook.py, run the way Claude Code runs it: a new process, JSON on stdin."""

import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOK = os.path.join(ROOT, "examples", "claude_code_hook.py")
POLICY = os.path.join(ROOT, "examples", "claude_code_policy.json")


def hook_input(tool, tool_input):
    return json.dumps({
        "session_id": "abc123",
        "transcript_path": "/home/user/.claude/projects/x/transcript.jsonl",
        "cwd": "/home/user/my-project",
        "permission_mode": "default",
        "hook_event_name": "PreToolUse",
        "tool_name": tool,
        "tool_input": tool_input,
        "tool_use_id": "toolu_01ABC123",
    }, ensure_ascii=False).encode("utf-8")


class TestClaudeCodeHook(unittest.TestCase):
    def setUp(self):
        # Not the repo folder: the hook must find agent_gate from its own path.
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def run_hook(self, stdin, *argv):
        env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
        return subprocess.run([sys.executable, HOOK, *argv], input=stdin, env=env,
                              cwd=self.tmp.name, capture_output=True, timeout=30)

    def write_policy(self, text):
        path = os.path.join(self.tmp.name, "policy.json")
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        return path

    def assert_decision(self, result, decision, reason):
        self.assertEqual((result.returncode, result.stderr), (0, b""))
        output = json.loads(result.stdout.decode("ascii"))["hookSpecificOutput"]
        self.assertEqual(output["hookEventName"], "PreToolUse")
        self.assertEqual(output["permissionDecision"], decision)
        self.assertIn(reason, output["permissionDecisionReason"])

    def assert_blocked(self, result, reason):
        self.assertEqual((result.returncode, result.stdout), (2, b""))
        self.assertIn(reason, result.stderr.decode("ascii"))

    def test_allow_is_silent(self):
        for tool, tool_input in (("Read", {"file_path": "/home/user/my-project/a.py"}),
                                 ("Glob", {"pattern": "**/*.py"}), ("Grep", {"pattern": "TODO"})):
            with self.subTest(tool=tool):
                r = self.run_hook(hook_input(tool, tool_input), POLICY)
                self.assertEqual((r.returncode, r.stdout, r.stderr), (0, b"", b""))

    def test_ask(self):
        for tool, tool_input, reason in (
                ("Bash", {"command": "npm test", "description": "Run test suite"}, "perintah shell"),
                ("Edit", {"file_path": "a.py", "old_string": "a", "new_string": "b"}, "mengubah file"),
                ("Write", {"file_path": "a.txt", "content": "caf\u00e9 \U0001f600"}, "menulis file")):
            with self.subTest(tool=tool):
                self.assert_decision(self.run_hook(hook_input(tool, tool_input), POLICY), "ask", reason)

    def test_unlisted_tools_are_denied(self):
        # The last name comes back in the reason: it must survive any console encoding.
        for tool in ("WebFetch", "PowerShell", "mcp__memory__create_entities", "bash", "alat_\u00e9\U0001f600"):
            with self.subTest(tool=ascii(tool)):
                self.assert_decision(self.run_hook(hook_input(tool, {}), POLICY), "deny", tool)

    def test_bad_input_blocks(self):
        for stdin in (b"", b"{not json", b"\xff\xfe\xff", b"[]", b"null", b"{}",
                      b'{"tool_name": "Read"}', b'{"tool_input": {}}'):
            with self.subTest(stdin=stdin):
                self.assert_blocked(self.run_hook(stdin, POLICY), "tool call diblokir")

    def test_missing_policy_blocks(self):
        read = hook_input("Read", {"file_path": "a.py"})
        self.assert_blocked(self.run_hook(read, os.path.join(self.tmp.name, "none.json")), "tidak ditemukan")
        self.assert_blocked(self.run_hook(read), "IndexError")

    def test_bad_policy_blocks(self):
        read = hook_input("Read", {"file_path": "a.py"})
        self.assert_blocked(self.run_hook(read, self.write_policy("{not json")), "bukan JSON")
        self.assert_blocked(self.run_hook(read, self.write_policy('{"rules": [{"tool": "Read", "acton": "allow"}]}')),
                            "kunci tidak dikenal")


if __name__ == "__main__":
    unittest.main()
