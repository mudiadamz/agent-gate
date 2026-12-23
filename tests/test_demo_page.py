"""The live demo shows answers.json: what the library decides today, and what the README says."""
import importlib.util
import json
import os
import re
import unittest

DEMO = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "demo")
_spec = importlib.util.spec_from_file_location("demo_answers", os.path.join(DEMO, "answers.py"))
demo = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(demo)


class DemoPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(os.path.join(DEMO, "answers.json"), encoding="utf-8") as fh:
            cls.kept = json.load(fh)
        with open(os.path.join(DEMO, "index.html"), encoding="utf-8") as fh:
            cls.page = fh.read()

    def test_the_kept_answers_are_the_librarys(self):
        self.assertEqual(self.kept, demo.answers(), "run: python demo/answers.py")

    def test_the_answers_the_readme_shows(self):
        said = {key: self.kept[key]["outcome"] for key in ("pay 50000", "pay 250000", "delete", "mass email", "shipping",
                                                           "shipping, failed 3 times")}
        self.assertEqual(said, {"pay 50000": "allow", "pay 250000": "ask", "delete": "ask", "mass email": "deny",
                                "shipping": "allow", "shipping, failed 3 times": "deny"})

    def test_the_page_asks_only_for_answers_that_are_there(self):
        for key in re.findall(r'answer: "([^"]+)"', self.page):
            self.assertIn(key, self.kept)
        low, high, step = (int(re.search(r'id="amount"[^>]*\b%s="(\d+)"' % name, self.page).group(1)) for name in ("min", "max", "step"))
        for amount in range(low, high + 1, step):
            self.assertIn("pay %d" % amount, self.kept)


if __name__ == "__main__":
    unittest.main()
