import json
import os
import subprocess
import sys
import tempfile
import unittest

from tests.helpers import policy

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class TestCli(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.policy = os.path.join(self.tmp.name, "policy.json")
        with open(self.policy, "w", encoding="utf-8") as f:
            json.dump(policy(audit_log="audit.jsonl"), f)

    def run_cli(self, *argv):
        return subprocess.run(
            [sys.executable, "-m", "agent_gate", *argv],
            cwd=ROOT, capture_output=True, text=True, timeout=30,
        )

    def check(self, tool, args=None, policy=None):
        argv = ["check", "--policy", policy or self.policy, "--tool", tool]
        if args is not None:
            argv += ["--args", args]
        return self.run_cli(*argv)

    def test_allow_exits_0(self):
        r = self.check("read_file", '{"path": "a"}')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(r.stdout.startswith("ALLOW"))

    def test_deny_exits_1(self):
        r = self.check("send_mass_email")
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertTrue(r.stdout.startswith("DENY"))
        self.assertIn("email massal dilarang", r.stdout)

    def test_ask_exits_2(self):
        r = self.check("pay", '{"amount": 250000}')
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertTrue(r.stdout.startswith("ASK"))
        self.assertIn("Rp 250.000", r.stdout)

    def test_cli_decision_goes_to_audit(self):
        self.check("pay", '{"amount": 250000}')
        with open(os.path.join(self.tmp.name, "audit.jsonl"), encoding="utf-8") as f:
            self.assertEqual(json.loads(f.readline())["outcome"], "ask")

    def test_broken_policy_exits_3(self):
        broken = os.path.join(self.tmp.name, "broken.json")
        with open(broken, "w", encoding="utf-8") as f:
            f.write("{not json")
        r = self.check("read_file", policy=broken)
        self.assertEqual(r.returncode, 3)
        self.assertEqual(r.stdout, "")
        self.assertIn("kebijakan", r.stderr)  # Indonesian error text for people

    def test_args_not_json_exits_3(self):
        r = self.check("pay", "{amount: 1}")
        self.assertEqual(r.returncode, 3)
        self.assertIn("--args", r.stderr)

    def test_args_not_object_exits_3(self):
        r = self.check("pay", "[1, 2]")
        self.assertEqual(r.returncode, 3)

    def test_missing_required_argument_exits_3(self):
        # argparse would exit 2 here, which means "ask a human"; it must not
        r = self.run_cli("check", "--policy", self.policy)
        self.assertEqual(r.returncode, 3)


if __name__ == "__main__":
    unittest.main()
