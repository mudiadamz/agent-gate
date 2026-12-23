"""The live demo's endpoint answers with what the example policy decides."""
import importlib.util
import os
import unittest

PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "api", "check.py")
_spec = importlib.util.spec_from_file_location("demo_check", PATH)
api = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(api)


class DemoApi(unittest.TestCase):
    def outcome(self, *call):
        return api.decide(*call)["outcome"]

    def test_the_answers_the_readme_shows(self):
        self.assertEqual(self.outcome("pay", {"amount": 50000, "recipient": "supplier"}), "allow")
        self.assertEqual(self.outcome("pay", {"amount": 250000, "recipient": "supplier"}), "ask")
        self.assertEqual(self.outcome("delete_customers", {}), "ask")
        self.assertEqual(self.outcome("send_mass_email", {}), "deny")

    def test_a_call_that_failed_three_times_is_stopped(self):
        call = ("check_shipping", {"city": "Bandung"})
        self.assertEqual([self.outcome(*call, n) for n in (0, 2, 3, 0)], ["allow", "allow", "deny", "allow"])


if __name__ == "__main__":
    unittest.main()
