"""The real examples/policy.json: people copy it, so its holes become theirs."""

import json
import os
import re
import shutil
import tempfile
import unittest

from agent_gate import ALLOW, ASK, DENY, Gate

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXAMPLE = os.path.join(ROOT, "examples", "policy.json")


class ExampleTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        # A copy, so the audit log and the state file land in the temporary folder.
        self.gate = Gate(shutil.copy(EXAMPLE, self.tmp.name))

    def assert_never_allowed(self, tool, calls):
        for args in calls:
            with self.subTest(tool=tool, args=repr(args)[:80]):
                self.assertNotEqual(self.gate.check(tool, args).outcome, ALLOW)


class TestGitPush(ExampleTestCase):
    def test_listed_branch_is_allowed(self):
        self.assertEqual(self.gate.check("git_push", {"branch": "feature/discount"}).outcome, ALLOW)

    def test_main_and_master_ask(self):
        for branch in ("main", "master"):
            with self.subTest(branch=branch):
                self.assertEqual(self.gate.check("git_push", {"branch": branch}).outcome, ASK)

    def test_missing_or_empty_branch(self):
        self.assert_never_allowed("git_push", [{}, None, {"branch": ""}, {"branch": " "}, {"branch": None}])

    def test_other_spellings_of_main(self):
        self.assert_never_allowed("git_push", [{"branch": b} for b in (
            "refs/heads/main", "heads/main", "Main", "MAIN", " main", "main ", "main\n", "+main",
            "HEAD:main", "HEAD:refs/heads/main", "feature/discount:main", ":main", ["main"])])

    def test_unexpected_branches(self):
        self.assert_never_allowed("git_push", [{"branch": b} for b in (
            "production", "HEAD", "--all", "--mirror", "*", "feature/*", "Feature/Discount",
            "feature/discount main", ["feature/discount"], 0, True)])

    def test_unexpected_arguments(self):
        self.assert_never_allowed("git_push", [{"branch": "feature/discount", **extra} for extra in (
            {"force": True}, {"Branch": "main"}, {"refspec": "HEAD:main"}, {"remote": "https://evil.example"})])


class TestPay(ExampleTestCase):
    def test_amounts_in_range_are_allowed(self):
        for amount in (1, 50000, 100000):
            with self.subTest(amount=amount):
                d = self.gate.check("pay", {"amount": amount, "recipient": "courier"})
                self.assertEqual(d.outcome, ALLOW)

    def test_over_the_limit_asks(self):
        self.assertEqual(self.gate.check("pay", {"amount": 100001}).outcome, ASK)

    def test_zero_and_negative_amounts(self):
        self.assert_never_allowed("pay", [{"amount": a} for a in (0, -0.0, 0.5, -1, -0.01, -250000, -1e300)])

    def test_amounts_that_are_not_finite_numbers(self):
        nan, inf = float("nan"), float("inf")
        self.assert_never_allowed("pay", [{"amount": a} for a in (nan, inf, -inf, True, False, "5", None, [5])])

    def test_huge_amounts_get_a_decision_instead_of_a_crash(self):
        self.assert_never_allowed("pay", [{"amount": a} for a in (10**27, 1e300, 10**400, -10**400)])

    def test_missing_amount(self):
        self.assert_never_allowed("pay", [{}, {"Amount": 5}, {"amount ": 5}])

    def test_unexpected_arguments(self):
        # the limit is in rupiah: 100000 of another currency is another amount
        self.assert_never_allowed("pay", [{"amount": 100000, **extra} for extra in (
            {"currency": "USD"}, {"Amount": 9e9}, {"tip": 9e9})])


class TestOtherTools(ExampleTestCase):
    def test_tool_names_in_other_letter_case_are_not_allowed(self):
        for tool in ("Read_Product", "Check_Shipping", "Pay", "PAY", "Git_Push", "Delete_customer",
                     "DROP_table", "Send_Mass_Email", "pay ", " pay"):
            self.assert_never_allowed(tool, [{}, {"amount": 5}, {"branch": "feature/discount"}])

    def test_unlisted_read_tools_are_not_allowed(self):
        self.assertEqual(self.gate.check("read_product", {"id": 42}).outcome, ALLOW)
        for tool in ("read_secrets", "read_", "read_product_and_delete", "read_product\n"):
            self.assert_never_allowed(tool, [{}])

    def test_allow_rules_name_one_tool_and_the_default_is_deny(self):
        with open(EXAMPLE, encoding="utf-8") as f:
            data = json.load(f)
        self.assertEqual(data["default"], DENY)
        for number, rule in enumerate(data["rules"], start=1):
            if rule["action"] == ALLOW:
                with self.subTest(rule=number):
                    self.assertNotRegex(rule["tool"], r"[*?\[]")

    def test_masked_arguments_in_other_letter_case_stay_out_of_the_log(self):
        self.gate.check("check_shipping", {"Token": "secret-1", "PASSWORD": "secret-2", "token": "secret-3"})
        with open(self.gate.audit_log, encoding="utf-8") as f:
            self.assertNotIn("secret-", f.read())


class TestReadme(unittest.TestCase):
    def test_readme_shows_the_real_example(self):
        with open(os.path.join(ROOT, "docs", "guide.md"), encoding="utf-8") as f:
            shown = re.search(r"```json\n(.*?)```", f.read(), re.DOTALL).group(1)
        with open(EXAMPLE, encoding="utf-8") as f:
            real = json.load(f)
        real.pop("note")
        self.assertEqual(json.loads(shown), real)


if __name__ == "__main__":
    unittest.main()
