import unittest

from agent_gerbang import (
    IZINKAN,
    TOLAK,
    DitolakGerbang,
    Gerbang,
    PerluPersetujuan,
    dijaga,
)
from tests.bantuan import kebijakan


class TestDijaga(unittest.TestCase):
    def setUp(self):
        self.g = Gerbang(kebijakan())
        self.dipanggil = []

    def test_tool_diizinkan_dijalankan(self):
        @dijaga(self.g)
        def baca_file(path):
            return f"isi {path}"

        self.assertEqual(baca_file("a.txt"), "isi a.txt")

    def test_tool_ditolak_tidak_dijalankan(self):
        @dijaga(self.g)
        def kirim_email_massal(ke):
            self.dipanggil.append(ke)

        with self.assertRaises(DitolakGerbang) as ctx:
            kirim_email_massal("semua")
        self.assertEqual(ctx.exception.keputusan.hasil, TOLAK)
        self.assertEqual(self.dipanggil, [])

    def test_nama_tool_bisa_diatur(self):
        @dijaga(self.g, tool="baca_db")
        def ambil(q):
            return q

        self.assertEqual(ambil("x"), "x")

    def test_argumen_posisi_dan_bawaan_ikut_diperiksa(self):
        @dijaga(self.g)
        def bayar(tujuan, jumlah=250000):
            self.dipanggil.append(jumlah)

        with self.assertRaises(PerluPersetujuan) as ctx:
            bayar("toko")  # default 250.000 is still over the limit
        self.assertIn("Rp 250.000", ctx.exception.keputusan.alasan)
        bayar("toko", 50000)
        self.assertEqual(self.dipanggil, [50000])

    def test_minta_persetujuan_tanpa_penyetuju_tidak_dijalankan(self):
        @dijaga(self.g)
        def hapus_file(path):
            self.dipanggil.append(path)

        with self.assertRaises(PerluPersetujuan):
            hapus_file("data.db")
        self.assertEqual(self.dipanggil, [])

    def test_penyetuju_setuju(self):
        diminta = []

        def penyetuju(tool, args, keputusan):
            diminta.append((tool, args))
            return True

        @dijaga(self.g, persetujuan=penyetuju)
        def hapus_file(path):
            self.dipanggil.append(path)

        hapus_file("data.db")
        self.assertEqual(diminta, [("hapus_file", {"path": "data.db"})])
        self.assertEqual(self.dipanggil, ["data.db"])

    def test_penyetuju_menolak(self):
        @dijaga(self.g, persetujuan=lambda tool, args, k: False)
        def hapus_file(path):
            self.dipanggil.append(path)

        with self.assertRaises(PerluPersetujuan):
            hapus_file("data.db")
        self.assertEqual(self.dipanggil, [])


class TestPemutusSirkuit(unittest.TestCase):
    def setUp(self):
        self.g = Gerbang(kebijakan())
        self.percobaan = 0

        @dijaga(self.g)
        def panggil_api(url):
            self.percobaan += 1
            raise ConnectionError("server mati")

        self.panggil_api = panggil_api

    def test_berhenti_setelah_tiga_kegagalan_identik(self):
        for _ in range(3):
            with self.assertRaises(ConnectionError):
                self.panggil_api("https://contoh.id")
        with self.assertRaises(DitolakGerbang) as ctx:
            self.panggil_api("https://contoh.id")
        self.assertEqual(self.percobaan, 3)  # the 4th call never ran
        self.assertIn("pemutus sirkuit", ctx.exception.keputusan.alasan)
        self.assertIn("3", ctx.exception.keputusan.alasan)

    def test_argumen_berbeda_tidak_ikut_diputus(self):
        for _ in range(3):
            with self.assertRaises(ConnectionError):
                self.panggil_api("https://contoh.id")
        with self.assertRaises(ConnectionError):
            self.panggil_api("https://lain.id")
        self.assertEqual(self.percobaan, 4)

    def test_dua_kegagalan_belum_memutus(self):
        for _ in range(2):
            self.g.catat_gagal("panggil_api", {"url": "x"}, "galat")
        self.assertEqual(self.g.periksa("panggil_api", {"url": "x"}).hasil, IZINKAN)

    def test_sukses_mereset_hitungan(self):
        for _ in range(2):
            self.g.catat_gagal("panggil_api", {"url": "x"}, "galat")
        self.g.catat_sukses("panggil_api", {"url": "x"})
        for _ in range(2):
            self.g.catat_gagal("panggil_api", {"url": "x"}, "galat")
        self.assertEqual(self.g.periksa("panggil_api", {"url": "x"}).hasil, IZINKAN)

    def test_reset_manual(self):
        for _ in range(3):
            self.g.catat_gagal("panggil_api", {"url": "x"}, "galat")
        self.assertEqual(self.g.periksa("panggil_api", {"url": "x"}).hasil, TOLAK)
        self.g.reset_sirkuit()
        self.assertEqual(self.g.periksa("panggil_api", {"url": "x"}).hasil, IZINKAN)

    def test_urutan_argumen_tidak_penting(self):
        for _ in range(3):
            self.g.catat_gagal("panggil_api", {"url": "x", "metode": "GET"}, "galat")
        self.assertEqual(self.g.periksa("panggil_api", {"metode": "GET", "url": "x"}).hasil, TOLAK)

    def test_ambang_bisa_diatur(self):
        g = Gerbang(kebijakan(pemutus_sirkuit={"maks_gagal_identik": 1}))
        g.catat_gagal("panggil_api", {"url": "x"}, "galat")
        self.assertEqual(g.periksa("panggil_api", {"url": "x"}).hasil, TOLAK)


if __name__ == "__main__":
    unittest.main()
