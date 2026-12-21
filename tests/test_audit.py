import json
import os
import tempfile
import unittest

from agent_gerbang import TOLAK, Gerbang, dijaga
from tests.bantuan import kebijakan


def baca_baris(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(baris) for baris in f.read().splitlines()]


class TestAudit(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.log = os.path.join(self.tmp.name, "audit.jsonl")

    def test_setiap_keputusan_satu_baris(self):
        g = Gerbang(kebijakan(), audit_log=self.log)
        g.periksa("baca_file", {"path": "a"})
        g.periksa("kirim_email_massal", {})
        g.periksa("bayar", {"jumlah": 250000})
        baris = baca_baris(self.log)
        self.assertEqual(len(baris), 3)
        self.assertEqual([b["hasil"] for b in baris], ["izinkan", "tolak", "minta_persetujuan"])
        for b in baris:
            self.assertEqual(b["jenis"], "keputusan")
            for kunci in ("waktu", "tool", "args", "hasil", "alasan"):
                self.assertIn(kunci, b)
        self.assertEqual(baris[2]["args"], {"jumlah": 250000})
        self.assertIn("Rp 250.000", baris[2]["alasan"])

    def test_hanya_menambah_tidak_menimpa(self):
        with open(self.log, "w", encoding="utf-8") as f:
            f.write('{"lama": true}\n')
        Gerbang(kebijakan(), audit_log=self.log).periksa("baca_file", {})
        Gerbang(kebijakan(), audit_log=self.log).periksa("baca_file", {})
        baris = baca_baris(self.log)
        self.assertEqual(len(baris), 3)
        self.assertEqual(baris[0], {"lama": True})

    def test_args_rahasia_disamarkan(self):
        g = Gerbang(kebijakan(), audit_log=self.log)
        g.periksa("baca_file", {"path": "a", "token": "rahasia-123"})
        with open(self.log, encoding="utf-8") as f:
            teks = f.read()
        self.assertNotIn("rahasia-123", teks)
        self.assertEqual(json.loads(teks)["args"]["token"], "***")

    def test_kegagalan_dan_persetujuan_tercatat(self):
        g = Gerbang(kebijakan(), audit_log=self.log)

        @dijaga(g)
        def panggil_api(url):
            raise TimeoutError("lambat")

        @dijaga(g, persetujuan=lambda tool, args, k: True)
        def hapus_file(path):
            return "ok"

        with self.assertRaises(TimeoutError):
            panggil_api("x")
        hapus_file("a")
        jenis = [b["jenis"] for b in baca_baris(self.log)]
        self.assertEqual(jenis, ["keputusan", "gagal", "keputusan", "persetujuan"])
        gagal = baca_baris(self.log)[1]
        self.assertIn("lambat", gagal["galat"])

    def test_path_audit_relatif_terhadap_file_kebijakan(self):
        path_kebijakan = os.path.join(self.tmp.name, "kebijakan.json")
        with open(path_kebijakan, "w", encoding="utf-8") as f:
            json.dump(kebijakan(audit_log="log/audit.jsonl"), f)
        os.mkdir(os.path.join(self.tmp.name, "log"))
        Gerbang(path_kebijakan).periksa("baca_file", {})
        self.assertEqual(len(baca_baris(os.path.join(self.tmp.name, "log", "audit.jsonl"))), 1)

    def test_audit_gagal_ditulis_maka_tolak(self):
        g = Gerbang(kebijakan(), audit_log=os.path.join(self.tmp.name, "tidak_ada", "audit.jsonl"))
        k = g.periksa("baca_file", {})
        self.assertEqual(k.hasil, TOLAK)
        self.assertIn("audit", k.alasan)


if __name__ == "__main__":
    unittest.main()
