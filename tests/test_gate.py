import itertools
import unittest

from agent_gate import (
    ALLOW,
    ASK,
    DENY,
    Decision,
    Gate,
)
from tests.helpers import policy


class TestAllow(unittest.TestCase):
    def test_allowed_tool(self):
        d = Gate(policy()).check("read_file", {"path": "README.md"})
        self.assertIsInstance(d, Decision)
        self.assertEqual(d.outcome, ALLOW)
        self.assertTrue(d.allowed)
        self.assertIn("aturan #1", d.reason)

    def test_args_may_be_omitted(self):
        self.assertEqual(Gate(policy()).check("read_clock").outcome, ALLOW)

    def test_default_allow_is_configurable(self):
        d = Gate(policy(default="allow")).check("other_tool", {})
        self.assertEqual(d.outcome, ALLOW)


class TestDeny(unittest.TestCase):
    def test_denied_tool_with_own_reason(self):
        d = Gate(policy()).check("send_mass_email", {"to": "everyone"})
        self.assertEqual(d.outcome, DENY)
        self.assertFalse(d.allowed)
        self.assertIn("email massal dilarang", d.reason)

    def test_tool_without_rule_is_denied_by_default(self):
        d = Gate(policy()).check("format_disk", {})
        self.assertEqual(d.outcome, DENY)
        self.assertIn("tidak ada aturan", d.reason)

    def test_reason_when_rules_exist_but_none_matches_the_arguments(self):
        # "no rule for git_push" would be wrong: there is one, for another branch
        g = Gate(policy(rules=[{"tool": "git_push", "action": "allow", "when_args": {"branch": "x"}}]))
        d = g.check("git_push", {"branch": "y"})
        self.assertEqual(d.outcome, DENY)
        self.assertIn("tidak ada aturan yang cocok", d.reason)
        self.assertIn("argumen", d.reason)

    def test_missing_default_key_means_deny(self):
        p = policy()
        del p["default"]
        self.assertEqual(Gate(p).check("format_disk").outcome, DENY)

    def test_args_not_dict_are_denied(self):
        d = Gate(policy()).check("read_file", ["README.md"])
        self.assertEqual(d.outcome, DENY)

    def test_strictest_wins(self):
        p = policy(rules=[
            {"tool": "*", "action": "allow"},
            {"tool": "rm", "action": "deny"},
        ])
        self.assertEqual(Gate(p).check("rm").outcome, DENY)
        self.assertEqual(Gate(p).check("ls").outcome, ALLOW)


class TestLimits(unittest.TestCase):
    def setUp(self):
        self.g = Gate(policy())

    def test_under_limit(self):
        self.assertEqual(self.g.check("pay", {"amount": 99999}).outcome, ALLOW)

    def test_exactly_at_limit_is_allowed(self):
        self.assertEqual(self.g.check("pay", {"amount": 100000}).outcome, ALLOW)

    def test_one_rupiah_over_limit_asks(self):
        d = self.g.check("pay", {"amount": 100001})
        self.assertEqual(d.outcome, ASK)
        self.assertIn("Rp 100.001", d.reason)
        self.assertIn("Rp 100.000", d.reason)

    def test_fraction_over_limit(self):
        d = self.g.check("pay", {"amount": 100000.5})
        self.assertEqual(d.outcome, ASK)

    def test_if_over_deny(self):
        self.assertEqual(self.g.check("transfer", {"amount": 5000000}).outcome, ALLOW)
        d = self.g.check("transfer", {"amount": 5000001})
        self.assertEqual(d.outcome, DENY)
        self.assertIn("Rp 5.000.001", d.reason)

    def test_missing_limit_argument_is_denied(self):
        d = self.g.check("pay", {"recipient": "shop"})
        self.assertEqual(d.outcome, DENY)
        self.assertIn("amount", d.reason)

    def test_non_numeric_limit_argument_is_denied(self):
        for value in ["250000", None, True, float("nan"), float("inf")]:
            with self.subTest(value=value):
                self.assertEqual(self.g.check("pay", {"amount": value}).outcome, DENY)


class TestLowerBound(unittest.TestCase):
    def gate(self, **limit):
        return Gate(policy(rules=[{"tool": "pay", "action": "allow", "limits": {
            "amount": {"min": 1000, "max": 100000, "unit": "rupiah", **limit}}}]))

    def test_exactly_at_min_is_allowed(self):
        self.assertEqual(self.gate().check("pay", {"amount": 1000}).outcome, ALLOW)

    def test_below_min_is_denied_with_a_reason(self):
        d = self.gate().check("pay", {"amount": -5000})
        self.assertEqual(d.outcome, DENY)
        self.assertIn("-Rp 5.000", d.reason)
        self.assertIn("Rp 1.000", d.reason)

    def test_without_min_negative_numbers_are_still_allowed(self):
        # a temperature, say: only the policy knows what is too low
        g = Gate(policy(rules=[{"tool": "heat", "action": "allow", "limits": {"celsius": {"max": 30}}}]))
        self.assertEqual(g.check("heat", {"celsius": -5}).outcome, ALLOW)


class TestOnlyArgs(unittest.TestCase):
    def setUp(self):
        self.g = Gate(policy(rules=[{"tool": "push", "action": "allow", "only_args": ["branch", "tags"]}]))

    def test_listed_arguments_are_allowed_and_not_required(self):
        for args in ({}, {"branch": "x"}, {"branch": "x", "tags": False}):
            with self.subTest(args=args):
                self.assertEqual(self.g.check("push", args).outcome, ALLOW)

    def test_other_argument_is_denied_and_named(self):
        d = self.g.check("push", {"branch": "x", "force": True})
        self.assertEqual(d.outcome, DENY)
        self.assertIn("'force'", d.reason)
        self.assertNotIn("'branch'", d.reason)

    def test_letter_case_matters(self):
        self.assertEqual(self.g.check("push", {"Branch": "x"}).outcome, DENY)

    def test_empty_list_means_no_arguments(self):
        g = Gate(policy(rules=[{"tool": "ping", "action": "allow", "only_args": []}]))
        self.assertEqual(g.check("ping").outcome, ALLOW)
        self.assertEqual(g.check("ping", {"x": 1}).outcome, DENY)


class TestAddingRules(unittest.TestCase):
    """What the README says about adding a rule, tried on every small policy."""

    RULES = [
        {"tool": "pay", "action": "allow"},
        {"tool": "p*", "action": "ask"},
        {"tool": "pay", "action": "deny", "when_args": {"amount": 7}},
        {"tool": "pay", "action": "allow", "limits": {"amount": {"min": 1, "max": 5}}},
        {"tool": "*", "action": "allow", "only_args": ["amount"]},
        {"tool": "other", "action": "allow"},
    ]
    STRICTNESS = {ALLOW: 0, ASK: 1, DENY: 2}

    def outcomes(self, rules, default):
        g = Gate({"default": default, "rules": list(rules)})
        calls = [("pay", {"amount": a}) for a in (-1, 3, 6, 7)] + [("pay", {"x": 1}), ("other", {}), ("none", {})]
        return [g.check(*call) for call in calls]

    def test_a_call_that_matched_a_rule_never_gets_looser(self):
        for size in range(len(self.RULES)):
            for rules in itertools.combinations(self.RULES, size):
                for added, default in itertools.product(self.RULES, (ALLOW, ASK, DENY)):
                    before = self.outcomes(rules, default)
                    after = self.outcomes([*rules, added], default)
                    for b, a in zip(before, after):
                        if "tidak ada aturan" not in b.reason:
                            self.assertGreaterEqual(self.STRICTNESS[a.outcome], self.STRICTNESS[b.outcome])

    def test_a_call_without_a_rule_can_get_looser(self):
        self.assertEqual(self.outcomes([], DENY)[5].outcome, DENY)
        self.assertEqual(self.outcomes([{"tool": "other", "action": "allow"}], DENY)[5].outcome, ALLOW)


class TestApproval(unittest.TestCase):
    def setUp(self):
        self.g = Gate(policy())

    def test_delete_and_drop_always_ask(self):
        for tool in ["delete_file", "delete_user", "drop_table"]:
            with self.subTest(tool=tool):
                d = self.g.check(tool, {"name": "x"})
                self.assertEqual(d.outcome, ASK)
                self.assertIn("persetujuan", d.reason)

    def test_push_to_main_asks(self):
        d = self.g.check("git_push", {"branch": "main"})
        self.assertEqual(d.outcome, ASK)
        self.assertIn("push ke main", d.reason)
        self.assertEqual(self.g.check("git_push", {"branch": "master"}).outcome, ASK)

    def test_push_to_other_branch_is_allowed(self):
        self.assertEqual(self.g.check("git_push", {"branch": "feature/login"}).outcome, ALLOW)

    def test_exit_code(self):
        self.assertEqual(Decision(ALLOW, "").exit_code, 0)
        self.assertEqual(Decision(DENY, "").exit_code, 1)
        self.assertEqual(Decision(ASK, "").exit_code, 2)


if __name__ == "__main__":
    unittest.main()
