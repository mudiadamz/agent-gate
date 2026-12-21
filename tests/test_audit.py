import json
import os
import tempfile
import unittest

from agent_gate import DENY, Gate, guarded
from tests.helpers import policy


def read_lines(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f.read().splitlines()]


class TestAudit(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.log = os.path.join(self.tmp.name, "audit.jsonl")

    def test_every_decision_is_one_line(self):
        g = Gate(policy(), audit_log=self.log)
        g.check("read_file", {"path": "a"})
        g.check("send_mass_email", {})
        g.check("pay", {"amount": 250000})
        lines = read_lines(self.log)
        self.assertEqual(len(lines), 3)
        self.assertEqual([line["outcome"] for line in lines], ["allow", "deny", "ask"])
        for line in lines:
            self.assertEqual(line["kind"], "decision")
            for key in ("time", "tool", "args", "outcome", "reason"):
                self.assertIn(key, line)
        self.assertEqual(lines[2]["args"], {"amount": 250000})
        self.assertIn("Rp 250.000", lines[2]["reason"])

    def test_appends_never_overwrites(self):
        with open(self.log, "w", encoding="utf-8") as f:
            f.write('{"old": true}\n')
        Gate(policy(), audit_log=self.log).check("read_file", {})
        Gate(policy(), audit_log=self.log).check("read_file", {})
        lines = read_lines(self.log)
        self.assertEqual(len(lines), 3)
        self.assertEqual(lines[0], {"old": True})

    def test_secret_args_are_masked(self):
        g = Gate(policy(), audit_log=self.log)
        g.check("read_file", {"path": "a", "token": "secret-123"})
        with open(self.log, encoding="utf-8") as f:
            text = f.read()
        self.assertNotIn("secret-123", text)
        self.assertEqual(json.loads(text)["args"]["token"], "***")

    def test_failures_and_approvals_are_logged(self):
        g = Gate(policy(), audit_log=self.log)

        @guarded(g)
        def call_api(url):
            raise TimeoutError("slow")

        @guarded(g, approver=lambda tool, args, d: True)
        def delete_file(path):
            return "ok"

        with self.assertRaises(TimeoutError):
            call_api("x")
        delete_file("a")
        kinds = [line["kind"] for line in read_lines(self.log)]
        self.assertEqual(kinds, ["decision", "failure", "decision", "approval"])
        failure = read_lines(self.log)[1]
        self.assertIn("slow", failure["error"])

    def test_audit_path_is_relative_to_policy_file(self):
        policy_path = os.path.join(self.tmp.name, "policy.json")
        with open(policy_path, "w", encoding="utf-8") as f:
            json.dump(policy(audit_log="log/audit.jsonl"), f)
        os.mkdir(os.path.join(self.tmp.name, "log"))
        Gate(policy_path).check("read_file", {})
        self.assertEqual(len(read_lines(os.path.join(self.tmp.name, "log", "audit.jsonl"))), 1)

    def test_unwritable_audit_log_means_deny(self):
        g = Gate(policy(), audit_log=os.path.join(self.tmp.name, "missing", "audit.jsonl"))
        d = g.check("read_file", {})
        self.assertEqual(d.outcome, DENY)
        self.assertIn("audit", d.reason)


if __name__ == "__main__":
    unittest.main()
