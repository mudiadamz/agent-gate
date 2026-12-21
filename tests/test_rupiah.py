import unittest

from agent_gerbang import format_rupiah


class TestFormatRupiah(unittest.TestCase):
    def test_contoh(self):
        kasus = {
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
        for nilai, harapan in kasus.items():
            with self.subTest(nilai=nilai):
                self.assertEqual(format_rupiah(nilai), harapan)

    def test_bukan_angka_ditolak(self):
        for nilai in ["1000", None, True, float("nan"), float("inf")]:
            with self.subTest(nilai=nilai):
                with self.assertRaises((TypeError, ValueError)):
                    format_rupiah(nilai)


if __name__ == "__main__":
    unittest.main()
