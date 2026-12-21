import unittest

from agent_gerbang import (
    IZINKAN,
    MINTA_PERSETUJUAN,
    TOLAK,
    Gerbang,
    Keputusan,
)
from tests.bantuan import kebijakan


class TestIzinkan(unittest.TestCase):
    def test_tool_yang_diizinkan(self):
        k = Gerbang(kebijakan()).periksa("baca_file", {"path": "README.md"})
        self.assertIsInstance(k, Keputusan)
        self.assertEqual(k.hasil, IZINKAN)
        self.assertTrue(k.diizinkan)
        self.assertIn("aturan #1", k.alasan)

    def test_args_boleh_kosong(self):
        self.assertEqual(Gerbang(kebijakan()).periksa("baca_jam").hasil, IZINKAN)

    def test_bawaan_izinkan_bisa_diatur(self):
        k = Gerbang(kebijakan(bawaan="izinkan")).periksa("tool_lain", {})
        self.assertEqual(k.hasil, IZINKAN)


class TestTolak(unittest.TestCase):
    def test_tool_yang_ditolak_dengan_alasan_sendiri(self):
        k = Gerbang(kebijakan()).periksa("kirim_email_massal", {"ke": "semua"})
        self.assertEqual(k.hasil, TOLAK)
        self.assertFalse(k.diizinkan)
        self.assertIn("email massal dilarang", k.alasan)

    def test_tool_tanpa_aturan_ditolak_secara_bawaan(self):
        k = Gerbang(kebijakan()).periksa("format_disk", {})
        self.assertEqual(k.hasil, TOLAK)
        self.assertIn("tidak ada aturan", k.alasan)

    def test_bawaan_tanpa_kunci_bawaan_adalah_tolak(self):
        p = kebijakan()
        del p["bawaan"]
        self.assertEqual(Gerbang(p).periksa("format_disk").hasil, TOLAK)

    def test_args_bukan_dict_ditolak(self):
        k = Gerbang(kebijakan()).periksa("baca_file", ["README.md"])
        self.assertEqual(k.hasil, TOLAK)

    def test_paling_ketat_menang(self):
        p = kebijakan(aturan=[
            {"tool": "*", "aksi": "izinkan"},
            {"tool": "rm", "aksi": "tolak"},
        ])
        self.assertEqual(Gerbang(p).periksa("rm").hasil, TOLAK)
        self.assertEqual(Gerbang(p).periksa("ls").hasil, IZINKAN)


class TestBatas(unittest.TestCase):
    def setUp(self):
        self.g = Gerbang(kebijakan())

    def test_di_bawah_batas(self):
        self.assertEqual(self.g.periksa("bayar", {"jumlah": 99999}).hasil, IZINKAN)

    def test_tepat_di_batas_diizinkan(self):
        self.assertEqual(self.g.periksa("bayar", {"jumlah": 100000}).hasil, IZINKAN)

    def test_satu_rupiah_di_atas_batas_minta_persetujuan(self):
        k = self.g.periksa("bayar", {"jumlah": 100001})
        self.assertEqual(k.hasil, MINTA_PERSETUJUAN)
        self.assertIn("Rp 100.001", k.alasan)
        self.assertIn("Rp 100.000", k.alasan)

    def test_pecahan_di_atas_batas(self):
        k = self.g.periksa("bayar", {"jumlah": 100000.5})
        self.assertEqual(k.hasil, MINTA_PERSETUJUAN)

    def test_jika_lebih_tolak(self):
        self.assertEqual(self.g.periksa("transfer", {"jumlah": 5000000}).hasil, IZINKAN)
        k = self.g.periksa("transfer", {"jumlah": 5000001})
        self.assertEqual(k.hasil, TOLAK)
        self.assertIn("Rp 5.000.001", k.alasan)

    def test_argumen_batas_hilang_ditolak(self):
        k = self.g.periksa("bayar", {"tujuan": "toko"})
        self.assertEqual(k.hasil, TOLAK)
        self.assertIn("jumlah", k.alasan)

    def test_argumen_batas_bukan_angka_ditolak(self):
        for nilai in ["250000", None, True, float("nan"), float("inf")]:
            with self.subTest(nilai=nilai):
                self.assertEqual(self.g.periksa("bayar", {"jumlah": nilai}).hasil, TOLAK)


class TestPersetujuan(unittest.TestCase):
    def setUp(self):
        self.g = Gerbang(kebijakan())

    def test_hapus_dan_drop_selalu_minta_persetujuan(self):
        for tool in ["hapus_file", "hapus_pengguna", "drop_tabel"]:
            with self.subTest(tool=tool):
                k = self.g.periksa(tool, {"nama": "x"})
                self.assertEqual(k.hasil, MINTA_PERSETUJUAN)
                self.assertIn("persetujuan", k.alasan)

    def test_push_ke_main_minta_persetujuan(self):
        k = self.g.periksa("git_push", {"branch": "main"})
        self.assertEqual(k.hasil, MINTA_PERSETUJUAN)
        self.assertIn("push ke main", k.alasan)
        self.assertEqual(self.g.periksa("git_push", {"branch": "master"}).hasil, MINTA_PERSETUJUAN)

    def test_push_ke_branch_lain_diizinkan(self):
        self.assertEqual(self.g.periksa("git_push", {"branch": "fitur/login"}).hasil, IZINKAN)

    def test_kode_keluar(self):
        self.assertEqual(Keputusan(IZINKAN, "").kode_keluar, 0)
        self.assertEqual(Keputusan(TOLAK, "").kode_keluar, 1)
        self.assertEqual(Keputusan(MINTA_PERSETUJUAN, "").kode_keluar, 2)


if __name__ == "__main__":
    unittest.main()
