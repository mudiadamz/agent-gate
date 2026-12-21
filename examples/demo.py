"""Demo: an "agent" for an online shop makes tool calls; the gate decides.

Run from the repo root:  python examples/demo.py
The audit log goes to a temporary folder, so the demo leaves no files behind.
"""

import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from agent_gerbang import DiblokirGerbang, Gerbang, dijaga  # noqa: E402

KEBIJAKAN = os.path.join(os.path.dirname(os.path.abspath(__file__)), "kebijakan.json")


def judul(teks):
    print()
    print(f"== {teks}")


def main():
    with tempfile.TemporaryDirectory() as tmp:
        log = os.path.join(tmp, "audit.jsonl")
        gerbang = Gerbang(KEBIJAKAN, audit_log=log)

        judul("1. periksa() langsung")
        panggilan = [
            ("baca_produk", {"id": 42}),
            ("bayar", {"jumlah": 50000, "tujuan": "kurir"}),
            ("bayar", {"jumlah": 100000, "tujuan": "kurir"}),
            ("bayar", {"jumlah": 250000, "tujuan": "supplier"}),
            ("hapus_pelanggan", {"id": 7}),
            ("drop_tabel", {"nama": "pesanan"}),
            ("git_push", {"branch": "fitur/diskon"}),
            ("git_push", {"branch": "main"}),
            ("kirim_email_massal", {"ke": "semua pelanggan"}),
            ("format_disk", {}),
        ]
        for tool, args in panggilan:
            k = gerbang.periksa(tool, args)
            print(f"{tool}({json.dumps(args)}) -> {k}")

        judul("2. @dijaga dengan penyetuju manusia (disimulasikan: menolak di atas Rp 200.000)")

        def penyetuju(tool, args, keputusan):
            setuju = args.get("jumlah", 0) <= 200000
            print(f"   [manusia ditanya] {keputusan.alasan} -> {'SETUJU' if setuju else 'TIDAK'}")
            return setuju

        @dijaga(gerbang, persetujuan=penyetuju)
        def bayar(jumlah, tujuan):
            return f"terbayar ke {tujuan}"

        for jumlah in (75000, 150000, 250000):
            try:
                print(f"bayar({jumlah}) -> {bayar(jumlah, 'supplier')}")
            except DiblokirGerbang as e:
                print(f"bayar({jumlah}) -> DIBLOKIR: {e}")

        judul("3. Pemutus sirkuit: API ongkir mati, agent terus mencoba")
        percobaan = {"n": 0}

        @dijaga(gerbang)
        def cek_ongkir(kota):
            percobaan["n"] += 1
            raise ConnectionError("server ongkir tidak menjawab")

        for ke in range(1, 6):
            try:
                cek_ongkir("Bandung")
            except DiblokirGerbang as e:
                print(f"percobaan {ke}: DIBLOKIR: {e}")
            except ConnectionError as e:
                print(f"percobaan {ke}: gagal: {e}")
        print(f"fungsi benar-benar dijalankan {percobaan['n']} kali dari 5 percobaan")

        judul("4. Audit log (JSONL, hanya ditambah)")
        with open(log, encoding="utf-8") as f:
            baris = [json.loads(b) for b in f]
        jenis = {}
        for b in baris:
            jenis[b["jenis"]] = jenis.get(b["jenis"], 0) + 1
        print("per jenis: " + ", ".join(f"{j}={n}" for j, n in sorted(jenis.items())))
        print("contoh baris: " + json.dumps(baris[3], ensure_ascii=False))
        print(f"Selesai: {len(baris)} baris tercatat di audit log.")


if __name__ == "__main__":
    main()
