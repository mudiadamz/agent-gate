import os
import tempfile
import unittest

from agent_gate import Gate, PolicyError
from tests.helpers import policy


class TestBrokenPolicy(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def write(self, content):
        path = os.path.join(self.tmp.name, "policy.json")
        with open(path, "w", encoding="utf-8") as f:
            f.write(content)
        return path

    def assertBroken(self, source, message_part):
        with self.assertRaises(PolicyError) as ctx:
            Gate(source)
        self.assertIn(message_part, str(ctx.exception))

    def test_file_missing(self):
        self.assertBroken(os.path.join(self.tmp.name, "missing.json"), "tidak ditemukan")

    def test_invalid_json(self):
        self.assertBroken(self.write('{"rules": [,]}'), "JSON")

    def test_not_an_object(self):
        self.assertBroken(self.write("[]"), "objek")

    def test_rules_missing(self):
        self.assertBroken({"default": "deny"}, "rules")

    def test_rules_not_a_list(self):
        self.assertBroken(policy(rules={"tool": "x"}), "rules")

    def test_unknown_action(self):
        self.assertBroken(policy(rules=[{"tool": "x", "action": "maybe"}]), "maybe")

    def test_rule_without_tool(self):
        self.assertBroken(policy(rules=[{"action": "allow"}]), "tool")

    def test_misspelled_key_is_rejected(self):
        # a typo must not silently weaken the policy
        self.assertBroken(policy(rules=[{"tool": "x", "acton": "deny"}]), "acton")
        self.assertBroken(policy(defualt="allow"), "defualt")

    def test_limit_max_not_a_number(self):
        p = policy(rules=[{"tool": "pay", "action": "allow", "limits": {"amount": {"max": "100k"}}}])
        self.assertBroken(p, "max")

    def test_if_over_allow_makes_no_sense(self):
        p = policy(rules=[{"tool": "pay", "action": "allow",
                           "limits": {"amount": {"max": 1, "if_over": "allow"}}}])
        self.assertBroken(p, "if_over")

    def test_min_must_be_a_number_not_above_max(self):
        for bad in ("0", None, True, float("nan"), 2):
            with self.subTest(min=bad):
                self.assertBroken(policy(rules=[{"tool": "pay", "action": "allow",
                                                 "limits": {"amount": {"min": bad, "max": 1}}}]), "'min'")

    def test_only_args_must_be_a_list_of_names(self):
        for bad in ("branch", None, [1], {"branch": 1}):
            with self.subTest(only_args=bad):
                self.assertBroken(policy(rules=[{"tool": "x", "action": "allow", "only_args": bad}]),
                                  "'only_args'")

    def test_unknown_default(self):
        self.assertBroken(policy(default="whatever"), "whatever")

    def test_invalid_circuit_breaker(self):
        self.assertBroken(policy(circuit_breaker={"max_identical_failures": 0}), "max_identical_failures")

    def test_not_a_dict_or_path(self):
        self.assertBroken(42, "kebijakan")  # Indonesian error text for people


if __name__ == "__main__":
    unittest.main()
