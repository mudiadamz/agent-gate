import unittest

from agent_gate import format_rupiah


class TestFormatRupiah(unittest.TestCase):
    def test_examples(self):
        cases = {
            0: "Rp 0",
            500: "Rp 500",
            1000: "Rp 1.000",
            100000: "Rp 100.000",
            250000: "Rp 250.000",
            1234567: "Rp 1.234.567",
            1500000000: "Rp 1.500.000.000",
            100000.0: "Rp 100.000",
            1500.5: "Rp 1.500,50",
            -5000: "-Rp 5.000",
        }
        for value, expected in cases.items():
            with self.subTest(value=value):
                self.assertEqual(format_rupiah(value), expected)

    def test_huge_numbers(self):
        self.assertEqual(format_rupiah(10**30), "Rp 1" + ".000" * 10)
        self.assertEqual(format_rupiah(10**30 + 1), "Rp 1" + ".000" * 9 + ".001")  # no rounding
        self.assertEqual(format_rupiah(-1e300), "-Rp 1" + ".000" * 100)

    def test_non_numbers_are_rejected(self):
        for value in ["1000", None, True, float("nan"), float("inf")]:
            with self.subTest(value=value):
                with self.assertRaises((TypeError, ValueError)):
                    format_rupiah(value)


if __name__ == "__main__":
    unittest.main()
