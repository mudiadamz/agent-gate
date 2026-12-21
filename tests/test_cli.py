import json
import os
import subprocess
import sys
import tempfile
import unittest

from tests.bantuan import kebijakan

AKAR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class TestCli(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.policy = os.path.join(self.tmp.name, "kebijakan.json")
        with open(self.policy, "w", encoding="utf-8") as f:
            json.dump(kebijakan(audit_log="audit.jsonl"), f)

    def jalankan(self, *argumen):
        return subprocess.run(
            [sys.executable, "-m", "agent_gerbang", *argumen],
            cwd=AKAR, capture_output=True, text=True, timeout=30,
        )

    def periksa(self, tool, args=None, policy=None):
        argumen = ["periksa", "--policy", policy or self.policy, "--tool", tool]
        if args is not None:
            argumen += ["--args", args]
        return self.jalankan(*argumen)

    def test_izinkan_keluar_0(self):
        r = self.periksa("baca_file", '{"path": "a"}')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(r.stdout.startswith("IZINKAN"))

    def test_tolak_keluar_1(self):
        r = self.periksa("kirim_email_massal")
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertTrue(r.stdout.startswith("TOLAK"))
        self.assertIn("email massal dilarang", r.stdout)

    def test_minta_persetujuan_keluar_2(self):
        r = self.periksa("bayar", '{"jumlah": 250000}')
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertTrue(r.stdout.startswith("MINTA_PERSETUJUAN"))
        self.assertIn("Rp 250.000", r.stdout)

    def test_keputusan_cli_masuk_audit(self):
        self.periksa("bayar", '{"jumlah": 250000}')
        with open(os.path.join(self.tmp.name, "audit.jsonl"), encoding="utf-8") as f:
            self.assertEqual(json.loads(f.readline())["hasil"], "minta_persetujuan")

    def test_kebijakan_rusak_keluar_3(self):
        rusak = os.path.join(self.tmp.name, "rusak.json")
        with open(rusak, "w", encoding="utf-8") as f:
            f.write("{bukan json")
        r = self.periksa("baca_file", policy=rusak)
        self.assertEqual(r.returncode, 3)
        self.assertEqual(r.stdout, "")
        self.assertIn("kebijakan", r.stderr)

    def test_args_bukan_json_keluar_3(self):
        r = self.periksa("bayar", "{jumlah: 1}")
        self.assertEqual(r.returncode, 3)
        self.assertIn("--args", r.stderr)

    def test_args_bukan_objek_keluar_3(self):
        r = self.periksa("bayar", "[1, 2]")
        self.assertEqual(r.returncode, 3)

    def test_argumen_wajib_hilang_keluar_3(self):
        # argparse would exit 2 here, which means "ask a human"; it must not
        r = self.jalankan("periksa", "--policy", self.policy)
        self.assertEqual(r.returncode, 3)


if __name__ == "__main__":
    unittest.main()
