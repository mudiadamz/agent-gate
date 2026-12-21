import os
import tempfile
import unittest

from agent_gerbang import Gerbang, KebijakanError
from tests.bantuan import kebijakan


class TestKebijakanRusak(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def tulis(self, isi):
        path = os.path.join(self.tmp.name, "kebijakan.json")
        with open(path, "w", encoding="utf-8") as f:
            f.write(isi)
        return path

    def assertRusak(self, sumber, potongan_pesan):
        with self.assertRaises(KebijakanError) as ctx:
            Gerbang(sumber)
        self.assertIn(potongan_pesan, str(ctx.exception))

    def test_file_tidak_ada(self):
        self.assertRusak(os.path.join(self.tmp.name, "tidak_ada.json"), "tidak ditemukan")

    def test_json_tidak_valid(self):
        self.assertRusak(self.tulis('{"aturan": [,]}'), "JSON")

    def test_bukan_objek(self):
        self.assertRusak(self.tulis("[]"), "objek")

    def test_aturan_hilang(self):
        self.assertRusak({"bawaan": "tolak"}, "aturan")

    def test_aturan_bukan_daftar(self):
        self.assertRusak(kebijakan(aturan={"tool": "x"}), "aturan")

    def test_aksi_tidak_dikenal(self):
        self.assertRusak(kebijakan(aturan=[{"tool": "x", "aksi": "mungkin"}]), "mungkin")

    def test_aturan_tanpa_tool(self):
        self.assertRusak(kebijakan(aturan=[{"aksi": "izinkan"}]), "tool")

    def test_kunci_salah_ketik_ditolak(self):
        # a typo must not silently weaken the policy
        self.assertRusak(kebijakan(aturan=[{"tool": "x", "aski": "tolak"}]), "aski")
        self.assertRusak(kebijakan(bawan="izinkan"), "bawan")

    def test_batas_maks_bukan_angka(self):
        p = kebijakan(aturan=[{"tool": "bayar", "aksi": "izinkan", "batas": {"jumlah": {"maks": "100rb"}}}])
        self.assertRusak(p, "maks")

    def test_jika_lebih_izinkan_tidak_masuk_akal(self):
        p = kebijakan(aturan=[{"tool": "bayar", "aksi": "izinkan",
                               "batas": {"jumlah": {"maks": 1, "jika_lebih": "izinkan"}}}])
        self.assertRusak(p, "jika_lebih")

    def test_bawaan_tidak_dikenal(self):
        self.assertRusak(kebijakan(bawaan="terserah"), "terserah")

    def test_pemutus_sirkuit_tidak_valid(self):
        self.assertRusak(kebijakan(pemutus_sirkuit={"maks_gagal_identik": 0}), "maks_gagal_identik")

    def test_bukan_dict_atau_path(self):
        self.assertRusak(42, "kebijakan")


if __name__ == "__main__":
    unittest.main()
