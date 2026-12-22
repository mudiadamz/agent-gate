import unittest

from agent_gate import (
    ALLOW,
    DENY,
    ApprovalRequired,
    DeniedByGate,
    Gate,
    guarded,
)
from tests.helpers import policy


class TestGuarded(unittest.TestCase):
    def setUp(self):
        self.g = Gate(policy())
        self.called = []

    def test_allowed_tool_runs(self):
        @guarded(self.g)
        def read_file(path):
            return f"content of {path}"

        self.assertEqual(read_file("a.txt"), "content of a.txt")

    def test_denied_tool_does_not_run(self):
        @guarded(self.g)
        def send_mass_email(to):
            self.called.append(to)

        with self.assertRaises(DeniedByGate) as ctx:
            send_mass_email("everyone")
        self.assertEqual(ctx.exception.decision.outcome, DENY)
        self.assertEqual(self.called, [])

    def test_tool_name_can_be_set(self):
        @guarded(self.g, tool="read_db")
        def fetch(q):
            return q

        self.assertEqual(fetch("x"), "x")

    def test_positional_and_default_arguments_are_checked(self):
        @guarded(self.g)
        def pay(recipient, amount=250000):
            self.called.append(amount)

        with self.assertRaises(ApprovalRequired) as ctx:
            pay("shop")  # default 250.000 is still over the limit
        self.assertIn("Rp 250.000", ctx.exception.decision.reason)
        pay("shop", 50000)
        self.assertEqual(self.called, [50000])

    def test_default_arguments_count_for_only_args(self):
        g = Gate(policy(rules=[{"tool": "push", "action": "allow", "only_args": ["branch"]}]))

        @guarded(g)
        def push(branch, force=False):
            self.called.append(branch)

        with self.assertRaises(DeniedByGate) as ctx:
            push("x")
        self.assertIn("'force'", ctx.exception.decision.reason)

    def test_ask_without_approver_does_not_run(self):
        @guarded(self.g)
        def delete_file(path):
            self.called.append(path)

        with self.assertRaises(ApprovalRequired):
            delete_file("data.db")
        self.assertEqual(self.called, [])

    def test_approver_approves(self):
        asked = []

        def approver(tool, args, decision):
            asked.append((tool, args))
            return True

        @guarded(self.g, approver=approver)
        def delete_file(path):
            self.called.append(path)

        delete_file("data.db")
        self.assertEqual(asked, [("delete_file", {"path": "data.db"})])
        self.assertEqual(self.called, ["data.db"])

    def test_approver_refuses(self):
        @guarded(self.g, approver=lambda tool, args, d: False)
        def delete_file(path):
            self.called.append(path)

        with self.assertRaises(ApprovalRequired):
            delete_file("data.db")
        self.assertEqual(self.called, [])


class TestCircuitBreaker(unittest.TestCase):
    def setUp(self):
        self.g = Gate(policy())
        self.attempts = 0

        @guarded(self.g)
        def call_api(url):
            self.attempts += 1
            raise ConnectionError("server down")

        self.call_api = call_api

    def test_stops_after_three_identical_failures(self):
        for _ in range(3):
            with self.assertRaises(ConnectionError):
                self.call_api("https://example.id")
        with self.assertRaises(DeniedByGate) as ctx:
            self.call_api("https://example.id")
        self.assertEqual(self.attempts, 3)  # the 4th call never ran
        self.assertIn("pemutus sirkuit", ctx.exception.decision.reason)
        self.assertIn("3", ctx.exception.decision.reason)

    def test_different_arguments_are_not_tripped(self):
        for _ in range(3):
            with self.assertRaises(ConnectionError):
                self.call_api("https://example.id")
        with self.assertRaises(ConnectionError):
            self.call_api("https://other.id")
        self.assertEqual(self.attempts, 4)

    def test_two_failures_do_not_trip_yet(self):
        for _ in range(2):
            self.g.record_failure("call_api", {"url": "x"}, "error")
        self.assertEqual(self.g.check("call_api", {"url": "x"}).outcome, ALLOW)

    def test_success_resets_count(self):
        for _ in range(2):
            self.g.record_failure("call_api", {"url": "x"}, "error")
        self.g.record_success("call_api", {"url": "x"})
        for _ in range(2):
            self.g.record_failure("call_api", {"url": "x"}, "error")
        self.assertEqual(self.g.check("call_api", {"url": "x"}).outcome, ALLOW)

    def test_manual_reset(self):
        for _ in range(3):
            self.g.record_failure("call_api", {"url": "x"}, "error")
        self.assertEqual(self.g.check("call_api", {"url": "x"}).outcome, DENY)
        self.g.reset_circuit()
        self.assertEqual(self.g.check("call_api", {"url": "x"}).outcome, ALLOW)

    def test_argument_order_does_not_matter(self):
        for _ in range(3):
            self.g.record_failure("call_api", {"url": "x", "method": "GET"}, "error")
        self.assertEqual(self.g.check("call_api", {"method": "GET", "url": "x"}).outcome, DENY)

    def test_threshold_is_configurable(self):
        g = Gate(policy(circuit_breaker={"max_identical_failures": 1}))
        g.record_failure("call_api", {"url": "x"}, "error")
        self.assertEqual(g.check("call_api", {"url": "x"}).outcome, DENY)


if __name__ == "__main__":
    unittest.main()
